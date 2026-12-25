// Read sample files into the shape the app reads them (page boxes, turns and facts).
const fs = require('fs');
const path = require('path');
const { context, ROOT } = require('./load-model');

async function readPdf(rel, facts) {
  const { M, PDFLib, bytes } = context();
  const data = bytes(fs.readFileSync(path.join(ROOT, rel)));
  const doc = await PDFLib.PDFDocument.load(data, { ignoreEncryption: true, updateMetadata: false });
  const box = (b) => (b ? [b.x, b.y, b.x + b.width, b.y + b.height] : null);
  const pages = doc.getPages().map((p, i) => {
    const node = p.node;
    const has = (k) => !!node.get(PDFLib.PDFName.of(k));
    return {
      media: box(p.getMediaBox()), crop: has('CropBox') ? box(p.getCropBox()) : null,
      trim: has('TrimBox') ? box(p.getTrimBox()) : null, rotate: p.getRotation().angle,
      facts: (facts && (facts[i] || facts.all)) || {},
    };
  });
  return { file: { name: path.basename(rel), kind: 'pdf', pages }, doc, M, PDFLib };
}

module.exports = { readPdf, ROOT };
