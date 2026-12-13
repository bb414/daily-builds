// Run functions of the browser app's model (src/model.js) and print the
// results as JSON, so the Python companion's tests can check that both give
// the same answers.
//
//   node tests/dump_model.js request.json      (or the request on stdin)
//
// A request is a list of calls: [{"fn": "findSpots", "args": [...]}, ...].
// The output is a list with one {"value": ...} or {"error": "..."} per call.
// Arguments can stand for things JSON cannot hold:
//   {"$file": "path"}            the bytes of a file (a Uint8Array)
//   {"$date": "2026-12-13T10:04"} a Date (local time, as new Date(text) reads it)
//   {"$bytes": [1, 2, 3]}        a Uint8Array
// In results, Uint8Arrays become {"$base64": "..."} and Dates ISO strings.
//
// Besides the model's own functions there are three helpers:
//   extract(path, password?)  read a PDF as the app does (pdf.js text items,
//                             form fields and whether each is signed)
//   signFile(input, output, kitPath, role?, when?, settings?)
//                             sign a PDF the way the app does and save it
//   liftInkArray(rgbaList, w, h, opts)  liftInk with the alpha as a list
'use strict';
const fs = require('fs');
const H = require('./helpers.js');
const DL = H.DL;

function revive(v) {
  if (Array.isArray(v)) return v.map(revive);
  if (v && typeof v === 'object') {
    if ('$file' in v) return new Uint8Array(fs.readFileSync(v.$file));
    if ('$date' in v) return new Date(v.$date);
    if ('$bytes' in v) return new Uint8Array(v.$bytes);
    const out = {};
    Object.keys(v).forEach(function (k) { out[k] = revive(v[k]); });
    return out;
  }
  return v;
}

function plain(v) {
  if (v instanceof Uint8Array) return { $base64: Buffer.from(v).toString('base64') };
  if (v instanceof Date) return v.toISOString();
  if (Array.isArray(v)) return v.map(plain);
  if (v && typeof v === 'object') {
    const out = {};
    Object.keys(v).forEach(function (k) { if (v[k] !== undefined) out[k] = plain(v[k]); });
    return out;
  }
  return v;
}

/** Open a PDF with pdf.js, falling back to the model's repair as the app does. */
async function openPdf(bytes, password) {
  const lib = H.getPdfjs();
  try {
    return await lib.getDocument({ data: bytes.slice(), verbosity: 0, password: password }).promise;
  } catch (e) {
    const fixed = e && e.name !== 'PasswordException' ? DL.repairPdf(bytes) : null;
    if (!fixed) throw e;
    return lib.getDocument({ data: fixed.bytes, verbosity: 0, password: password }).promise;
  }
}

/** The app's openDoc and readPage (src/ui.js), without the drawn-line search that needs a canvas. */
async function extract(path, password) {
  const bytes = new Uint8Array(fs.readFileSync(path));
  const doc = await openPdf(bytes, password);
  const signed = DL.signedFieldNames(bytes);
  const pages = [];
  for (let i = 1; i <= doc.numPages; i++) {
    const page = await doc.getPage(i);
    const g = DL.pageGeom(page.view, page.rotate);
    const tc = await page.getTextContent();
    const items = tc.items.filter(it => it.str && it.str.trim()).map(it => {
      const p = DL.userToDisplay(it.transform[4], it.transform[5], g);
      return { str: it.str, x: p[0], base: p[1], size: Math.hypot(it.transform[2], it.transform[3]) || 10, w: it.width };
    });
    const ann = await page.getAnnotations();
    const fields = ann.filter(a => a.fieldType).map(a => ({
      type: a.fieldType, name: a.fieldName, box: DL.userRectToDisplay(a.rect, g), signed: signed.indexOf(a.fieldName) >= 0, checkBox: !!a.checkBox,
      filled: a.fieldType === 'Tx' && typeof a.fieldValue === 'string' && a.fieldValue.trim() !== ''
    }));
    pages.push({ g: g, W: g.W, H: g.H, items: items, fields: fields, lines: [], hasText: items.length > 3 });
  }
  await doc.destroy();
  return pages;
}

/** Sign a PDF as the app does: read it, find the places, guess the role, draw, save. */
async function signFile(input, output, kitPath, role, when, settings) {
  const bytes = new Uint8Array(fs.readFileSync(input));
  const kit = DL.validateKit(JSON.parse(fs.readFileSync(kitPath, 'utf8'))).kit;
  const pages = await extract(input);
  let spots = [];
  pages.forEach(function (p, k) { spots = spots.concat(DL.findSpots(p, k)); });
  const roles = DL.rolesIn(spots);
  const texts = pages.map(p => DL.textLines(p.items).map(l => l.text));
  const chosen = role || DL.guessRole(texts, kit.name, roles);
  const marks = DL.marksForSpots(spots, chosen, kit);
  const name = input.split(/[\\/]/).pop();
  const plan = {
    doc: { name: name, sha256: DL.sha256(bytes), size: bytes.length, pageCount: pages.length },
    geoms: pages.map(p => p.g), marks: marks, kit: kit, when: when ? new Date(when) : new Date(),
    settings: Object.assign({ saveMode: 'append', flattenForms: true, embedRecord: true, recordPage: false }, settings || {})
  };
  const res = await DL.signPdf(H.PDFLib, bytes, plan, H.helpers);
  fs.writeFileSync(output, res.bytes);
  return { role: chosen, record: res.record, saveMode: res.saveMode, notes: res.notes, marks: marks };
}

const EXTRA = {
  extract: extract,
  signFile: signFile,
  liftInkArray: function (rgba, w, h, opts) {
    const res = DL.liftInk(new Uint8Array(rgba), w, h, opts);
    res.alpha = Array.from(res.alpha);
    return res;
  }
};

async function main() {
  const text = process.argv[2] ? fs.readFileSync(process.argv[2], 'utf8') : fs.readFileSync(0, 'utf8');
  const calls = JSON.parse(text);
  const out = [];
  for (const call of calls) {
    try {
      const fn = EXTRA[call.fn] || DL[call.fn];
      if (typeof fn !== 'function') throw new Error('no such function: ' + call.fn);
      out.push({ value: plain(await fn.apply(null, revive(call.args || []))) });
    } catch (e) {
      out.push({ error: String(e && e.message || e) });
    }
  }
  process.stdout.write(JSON.stringify(out));
}

main().catch(function (e) { process.stderr.write(String(e && e.stack || e) + '\n'); process.exit(1); });
