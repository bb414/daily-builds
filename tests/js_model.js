// Runs the browser app's own model under Node for tests/test_agreement.py.
//
// The model is the block between /* MODEL START */ and /* MODEL END */ in app/index.html,
// evaluated as it ships. A JSON job arrives on stdin: {"ops": [{"op": "analyse", ...}, ...]}.
// The answer, {"results": [...]}, has one entry per op, in order. Binary outputs are given
// as SHA-256 digests; undefined becomes null so both sides serialise the same way.
'use strict';
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const html = fs.readFileSync(path.join(__dirname, '..', 'app', 'index.html'), 'utf8');
const start = html.indexOf('/* MODEL START */');
const end = html.indexOf('/* MODEL END */');
if (start < 0 || end < 0) throw new Error('app/index.html has no model block');
const mod = { exports: {} };
new Function('module', 'exports', html.slice(start, end))(mod, mod.exports);
const TL = mod.exports;

const sha = b => crypto.createHash('sha256').update(b).digest('hex');
const fromB64 = s => new Uint8Array(Buffer.from(s || '', 'base64'));
const input = o => (o.path ? new Uint8Array(fs.readFileSync(o.path)) : fromB64(o.b64));
const bin = b => (b ? { sha256: sha(b), length: b.length } : null);

function summary(r) {
  return {
    name: r.name, size: r.size, kind: r.kind, label: r.label, mime: r.mime, ext: r.ext, nameExt: r.nameExt,
    decode: r.decode, canStrip: r.canStrip, width: r.width, height: r.height, storedWidth: r.storedWidth,
    storedHeight: r.storedHeight, orientation: r.orientation, hasAlpha: r.hasAlpha, animated: r.animated,
    frames: r.frames, progressive: r.progressive, cmyk: r.cmyk, quality: r.quality, bitDepth: r.bitDepth,
    iccName: r.iccName, location: r.location, hidden: r.hidden, problems: r.problems, notes: r.notes,
    hiddenBytes: r.hiddenBytes, metaBytes: r.metaBytes, otherAppBytes: r.otherAppBytes, xmpExtended: r.xmpExtended,
    thumbMismatch: !!r.thumbMismatch, xmpPresentNoText: !!r.xmpPresentNoText, pngTime: r.pngTime,
    heifRotation: r.heifRotation, trailing: r.trailing, comments: r.comments,
    texts: r.texts.map(t => ({ key: t.key, text: t.text })), exif: r.exif, xmp: r.xmp, iptc: r.iptc,
    contentCredentials: r.contentCredentials, mpf: r.mpf, preview: r.preview || null, previewTurn: r.previewTurn || 0
  };
}

function specFromJson(s) {
  if (!s) return s;
  const out = Object.assign({}, s);
  if (s.thumbnail) out.thumbnail = fromB64(s.thumbnail);
  return out;
}

const OPS = {
  analyse: o => summary(TL.analyseFile(input(o), o.name)),
  strip: o => {
    const b = input(o);
    const rec = TL.analyseFile(b, o.name);
    const r = TL.stripBytes(b, rec, o.policy);
    const v = r.bytes ? TL.verifyOutput(r.bytes, o.name, o.policy) : null;
    return { out: bin(r.bytes), notes: r.notes, verify: v && { ok: v.ok, left: v.left.map(h => h.key), width: v.width, height: v.height, kind: v.kind, orientation: v.orientation } };
  },
  keptSpec: o => {
    const b = input(o);
    const spec = TL.keptExifSpec(b, TL.analyseFile(b, o.name), o.policy, o.rotateNote);
    return { spec, tiff: spec ? bin(TL.buildTiff(spec)) : null };
  },
  batch: o => TL.batchSummary(o.files.map(f => TL.analyseFile(input(f), f.name))),
  planNames: o => TL.planNames(o.items, o.pattern, o.opts),
  planSize: o => { const p = TL.resolvePreset(o.preset, o.custom); return { preset: p, plan: TL.planSize(o.w, o.h, p, o.focus) }; },
  chooseFormat: o => TL.chooseFormat(o.rec, TL.resolvePreset(o.preset, o.custom), o.facts, o.support),
  settingsFrom: o => TL.settingsFromJson(o.text),
  settingsTo: o => TL.settingsToJson(o.settings),
  zip: o => bin(TL.makeZip(o.entries.map(e => ({ name: e.name, bytes: fromB64(e.b64) })), o.stamp)),
  csv: o => TL.toCsv(o.rows),
  reportRows: o => TL.reportRows(o.results),
  classify: o => TL.classifyPixels(fromB64(o.b64), o.w, o.h),
  bestCrop: o => TL.bestCropFocus(Array.from(fromB64(o.b64)), o.w, o.h, o.ratio),
  aspectId: o => TL.aspectId(o.ratio),
  shareBudget: o => TL.shareBudget(o.items, o.total),
  formatFits: o => TL.formatFits(o.kind, TL.resolvePreset(o.preset, o.custom)),
  dhash: o => TL.dhash(o.gray),
  hamming: o => TL.hamming(o.a, o.b),
  sharpness: o => TL.sharpness(o.gray, o.w, o.h),
  lookAlikes: o => { const g = TL.lookAlikeGroups(o.items, o.bits); return { groups: g, best: g.map(x => TL.sharpestOf(x, o.items)) }; },
  splitParts: o => TL.splitParts(o.sizes, o.limit),
  fit: async o => {
    const calls = [];
    const encode = async (q, s) => { calls.push([q, s]); return { size: Math.round(1e6 * q * q * s * s) + 1000 }; };
    const r = await TL.fitToBytes(encode, o.opts);
    return { size: r.result ? r.result.size : null, quality: r.quality, scale: r.scale, tries: r.tries, fits: r.fits, calls };
  },
  humanBytes: o => o.values.map(TL.humanBytes),
  dates: o => o.values.map(v => [TL.plainDate(v), TL.isoDate(v)]),
  safeName: o => o.values.map(TL.safeName),
  utf8: o => TL.utf8(fromB64(o.b64)),
  sniff: o => TL.sniff(input(o), o.name),
  haversine: o => o.pairs.map(p => TL.haversine(p[0], p[1])),
  buildTiff: o => bin(TL.buildTiff(specFromJson(o.spec))),
  recipes: o => TL.sampleRecipes().map(r => ({
    recipe: r,
    tiff: r.exif ? bin(TL.buildTiff(TL.exifSpecFromFields(Object.assign({}, r.exif, o.thumb ? { thumbnail: fromB64(o.thumb) } : {})))) : null,
    xmp: r.xmp ? TL.buildXmp(r.xmp) : null
  })),
  assembleJpeg: o => bin(TL.assembleJpeg(input(o), Object.assign({}, o.opts, { exif: specFromJson(o.opts.exif), trailing: o.opts.trailing ? fromB64(o.opts.trailing) : null }))),
  assemblePng: o => bin(TL.assemblePng(input(o), Object.assign({}, o.opts, { exif: specFromJson(o.opts.exif) }))),
  assembleWebp: o => bin(TL.assembleWebp(input(o), Object.assign({}, o.opts, { exif: specFromJson(o.opts.exif) }))),
  finishSample: o => bin(TL.finishSample(o.recipe, input(o), o.thumb ? fromB64(o.thumb) : null)),
  fakeMp4: o => bin(TL.fakeMp4(o.n, o.seed)),
  minimalPdf: () => bin(TL.minimalPdf()),
  mulberry: o => { const r = TL.mulberry32(o.seed); return Array.from({ length: o.count }, () => r()); }
};

function replacer(key, value) {
  if (value === undefined) return null;
  if (value instanceof Uint8Array) return { hex: Buffer.from(value).toString('hex') };
  return value;
}

async function main() {
  const job = JSON.parse(fs.readFileSync(0, 'utf8'));
  const results = [];
  for (const op of job.ops) {
    if (!OPS[op.op]) throw new Error('Unknown op: ' + op.op);
    results.push(await OPS[op.op](op));
  }
  process.stdout.write(JSON.stringify({ results }, replacer));
}

main().catch(e => { process.stderr.write(String(e && e.stack || e) + '\n'); process.exit(1); });
