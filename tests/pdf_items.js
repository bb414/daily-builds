// Reads the text pieces off every page of a PDF with the same pdf.js the page uses, and prints them as JSON.
// Used to make tests/fixtures/*.items.json, so the reflow can be tested (in Node and Python) without a browser.
// Run: node tests/pdf_items.js samples/two-column-article.pdf > tests/fixtures/two-column-article.items.json
// pdf.js prints its own warnings with console.log; send them to stderr so stdout is only the JSON
console.log = console.warn = console.info = (...a) => process.stderr.write(a.join(' ') + '\n');
const zlib = require('zlib'), fs = require('fs'), vm = require('vm');
async function main() {
  const code = zlib.gunzipSync(fs.readFileSync(require('path').join(__dirname, '..', 'vendor', 'pdfjs', 'pdf.min.js.gz'))).toString();
  const worker = zlib.gunzipSync(fs.readFileSync(require('path').join(__dirname, '..', 'vendor', 'pdfjs', 'pdf.worker.min.js.gz'))).toString();
  globalThis.window = undefined;
  vm.runInThisContext(worker);
  const m = { exports: {} };
  const fn = new Function('module', 'exports', 'require', code);
  fn(m, m.exports, require);
  const pdfjsLib = m.exports;
  const data = new Uint8Array(fs.readFileSync(process.argv[2]));
  const doc = await pdfjsLib.getDocument({ data, isEvalSupported: false, disableFontFace: true, verbosity: 0 }).promise;
  const pages = [];
  for (let i = 1; i <= doc.numPages; i++) {
    const p = await doc.getPage(i);
    const vp = p.getViewport({ scale: 1 });
    const ops = await p.getOperatorList();
    const tc = await p.getTextContent();
    let pictures = 0;
    for (const f of ops.fnArray) if (f === pdfjsLib.OPS.paintImageXObject || f === pdfjsLib.OPS.paintInlineImageXObject || f === pdfjsLib.OPS.paintJpegXObject) pictures++;
    // text turned on its side is left out, as the page does
    const items = tc.items.filter((it) => 'str' in it && Math.abs(it.transform[1]) <= Math.abs(it.transform[0]) * 0.2).map((it) => {
      let name = '';
      try { const f = p.commonObjs.get(it.fontName); name = (f && f.name) || ''; } catch (e) {}
      return { str: it.str, x: it.transform[4], y: it.transform[5], w: it.width, size: Math.hypot(it.transform[2], it.transform[3]) || it.height, bold: /bold|black|heavy|semibold|demi/i.test(name), italic: /italic|oblique/i.test(name), font: name };
    });
    pages.push({ width: vp.width, height: vp.height, items, pictures });
  }
  const meta = await doc.getMetadata();
  process.stdout.write(JSON.stringify({ pages, info: { title: meta.info.Title, author: meta.info.Author, lang: meta.info.Language } }));
}
main().catch((e) => { console.error(e); process.exit(1); });
