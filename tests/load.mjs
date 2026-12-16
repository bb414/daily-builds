// Pulls the model out of the built app, so the tests run what people run.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

export const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const html = readFileSync(join(ROOT, 'app', 'index.html'), 'utf8');
const source = html.slice(html.indexOf('/* MODEL START */'), html.indexOf('/* MODEL END */'));
const module = { exports: {} };
new Function('module', source)(module);
export const Q = module.exports;
export const font = w => Q.readFont(new Uint8Array(readFileSync(join(ROOT, 'vendor', 'fonts', `Jost-${w}.ttf`))));
export const fonts = { 500: font(500), 700: font(700) };
export const sample = name => new Uint8Array(readFileSync(join(ROOT, 'samples', name)));
// A plain print from the grid alone, with no canvas needed.
export function plainPrint(code, quiet, scale) {
  const q = quiet == null ? 4 : quiet;
  const s = scale || 6;
  const n = code.size + 2 * q;
  const px = new Uint8Array(n * n * s * s).fill(255);
  for (let y = 0; y < code.size; y++) for (let x = 0; x < code.size; x++) if (code.grid[y][x]) {
    for (let j = 0; j < s; j++) px.fill(0, ((y + q) * s + j) * n * s + (x + q) * s, ((y + q) * s + j) * n * s + (x + q + 1) * s);
  }
  return { w: n * s, h: n * s, px, modules: n };
}
export const text = (code, opts) => Q.readPicture(plainPrint(code, 4, opts || 5)).codes.map(c => c.text);
