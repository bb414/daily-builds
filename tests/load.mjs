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
export const text = (code, opts) => Q.readPicture(Q.plainPrint(code, 4, opts || 5)).codes.map(c => c.text);
