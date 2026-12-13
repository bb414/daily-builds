// Shared helpers for the Node tests: load the model, the inlined libraries
// and the samples, and make small PNG pictures without a browser.
'use strict';
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');

const ROOT = path.join(__dirname, '..');
const DL = require(path.join(ROOT, 'src', 'model.js'));
const PDFLib = require(path.join(ROOT, 'vendor', 'pdf-lib.min.js'));

let pdfjs = null;
function getPdfjs() {
  if (!pdfjs) {
    pdfjs = require(path.join(ROOT, 'vendor', 'pdf.min.js'));
    pdfjs.GlobalWorkerOptions.workerSrc = path.join(ROOT, 'vendor', 'pdf.worker.min.js');
  }
  return pdfjs;
}

function sample(name) {
  return new Uint8Array(fs.readFileSync(path.join(ROOT, 'samples', name)));
}

/** A solid-colour RGBA PNG, w by h. */
function png(w, h, rgba) {
  rgba = rgba || [30, 47, 158, 255];
  const raw = Buffer.alloc((w * 4 + 1) * h);
  for (let y = 0; y < h; y++) {
    raw[y * (w * 4 + 1)] = 0;
    for (let x = 0; x < w; x++) raw.set(rgba, y * (w * 4 + 1) + 1 + x * 4);
  }
  const chunk = (type, data) => {
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
    const td = Buffer.concat([Buffer.from(type), data]);
    const crc = Buffer.alloc(4); crc.writeUInt32BE(DL.crc32(new Uint8Array(td)));
    return Buffer.concat([len, td, crc]);
  };
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr[8] = 8; ihdr[9] = 6;
  return new Uint8Array(Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', ihdr),
    chunk('IDAT', zlib.deflateSync(raw)), chunk('IEND', Buffer.alloc(0))]));
}

const helpers = { imageFor: async () => png(60, 20) };

/** Read a PDF the way the app does: geometry, text items, form fields. */
async function readPdf(bytes, password) {
  const lib = getPdfjs();
  const doc = await lib.getDocument({ data: bytes.slice(), verbosity: 0, password: password }).promise;
  const pages = [];
  for (let i = 1; i <= doc.numPages; i++) {
    const page = await doc.getPage(i);
    const g = DL.pageGeom(page.view, page.rotate);
    const tc = await page.getTextContent();
    const items = tc.items.filter(it => it.str).map(it => {
      const p = DL.userToDisplay(it.transform[4], it.transform[5], g);
      return { str: it.str, x: p[0], base: p[1], size: Math.hypot(it.transform[2], it.transform[3]), w: it.width };
    });
    const ann = await page.getAnnotations();
    const fields = ann.filter(a => a.fieldType).map(a => ({ type: a.fieldType, name: a.fieldName, box: DL.userRectToDisplay(a.rect, g), checkBox: !!a.checkBox }));
    pages.push({ g, items, fields, W: g.W, H: g.H, lines: [] });
  }
  await doc.destroy();
  return pages;
}

module.exports = { ROOT, DL, PDFLib, getPdfjs, sample, png, helpers, readPdf };
