// --- Marks and motion. The highlighter goes across the chosen row, a biro ring goes round
// the one thing a careful person would circle, and shift blocks drop out of their cells into
// the hour grid. Everything here is skipped when the reader asks for less motion, and every
// animation can be cut short by the next click.

const SVGNS = 'http://www.w3.org/2000/svg';
let running = [];
function stopAll() { running.forEach(function (a) { try { a.cancel(); } catch (e) { /* already done */ } }); running = []; }
function anim(el, frames, opts) {
  if (reduced() || !el.animate) return null;
  const a = el.animate(frames, opts);
  running.push(a);
  return a;
}

// A seeded wobble so the marks look drawn by hand but stay the same each time.
function wobble(seed) { let s = seed; return function () { s = (s * 9301 + 49297) % 233280; return s / 233280 - 0.5; }; }

function drawMarks(src, r, animate) {
  const svg = $('#marks'), under = $('#marks-under');
  if (!svg || !under) return;
  svg.innerHTML = ''; under.innerHTML = '';
  if (!src || !r || !(r.layout === 'grid-people' || r.layout === 'grid-dates')) return;
  const wrap = $('.paper-wrap');
  const row = $('#grid tbody tr.sel');
  if (!row) return;
  const box = wrap.getBoundingClientRect();
  const paper = $('#paper');
  const scrollX = paper ? paper.scrollLeft : 0;
  const cells = row.querySelectorAll('th, td');
  const first = cells[0].getBoundingClientRect(), last = cells[cells.length - 1].getBoundingClientRect();
  const x0 = Math.max(first.left, box.left) - box.left + 4, x1 = Math.min(last.right, box.right) - box.left + 7;
  const y0 = first.top - box.top + 7, y1 = first.bottom - box.top - 6;
  const rnd = wobble(app.selected.length * 31 + 7);
  // the highlighter: a fat stroke, a touch uneven top and bottom, a ragged end past the last cell
  const pts = [];
  const steps = 9;
  for (let i = 0; i <= steps; i++) pts.push([x0 + (x1 - x0) * i / steps, y0 + rnd() * 2.2]);
  const end = [[x1 + 2, y0 + 4], [x1 - 2, (y0 + y1) / 2], [x1 + 3, y1 - 3]];
  const bottom = [];
  for (let i = steps; i >= 0; i--) bottom.push([x0 + (x1 - x0) * i / steps + rnd() * 2, y1 + rnd() * 2.4]);
  const d = 'M' + pts.concat(end, bottom).map(function (p) { return p[0].toFixed(1) + ' ' + p[1].toFixed(1); }).join(' L') + ' Z';
  const g = document.createElementNS(SVGNS, 'g');
  g.setAttribute('class', 'hl');
  const p = document.createElementNS(SVGNS, 'path');
  p.setAttribute('d', d);
  g.appendChild(p);
  under.appendChild(g);
  if (animate) anim(g, [{ clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0 0 0)' }], { duration: 460, easing: 'cubic-bezier(0.2, 0.8, 0.2, 1)' });
  // the biro ring round a short rest, if this person has one
  const rest = app.built.findings.filter(function (f) { return f.type === 'short-rest' && f.calendar === app.selected; })[0];
  if (!rest) return;
  const btns = rest.ids.map(function (id) { return $('#grid button[data-ids~="' + id + '"]'); }).filter(Boolean);
  if (btns.length < 2) return;
  const a = btns[0].getBoundingClientRect(), b = btns[btns.length - 1].getBoundingClientRect();
  const cx = (a.left + b.right) / 2 - box.left, cy = (a.top + b.bottom) / 2 - box.top;
  const rx = (b.right - a.left) / 2 + 12, ry = (b.bottom - a.top) / 2 + 13;
  const r2 = wobble(17);
  let ring = '';
  const turns = 1.14;
  for (let i = 0; i <= 44; i++) {
    const t = -Math.PI * 0.6 + i / 44 * Math.PI * 2 * turns;
    const grow = 1 + i / 44 * 0.08;
    const x = cx + Math.cos(t) * rx * grow + r2() * 2.5, y = cy + Math.sin(t) * ry * grow * 0.96 + r2() * 2;
    ring += (i ? ' L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1);
  }
  const rg = document.createElementNS(SVGNS, 'g');
  rg.setAttribute('class', 'ring');
  rg.setAttribute('transform', 'rotate(-3 ' + cx.toFixed(1) + ' ' + cy.toFixed(1) + ')');
  const rp = document.createElementNS(SVGNS, 'path');
  rp.setAttribute('d', ring);
  rg.appendChild(rp);
  svg.appendChild(rg);
  if (animate && !reduced() && rp.getTotalLength) {
    const len = rp.getTotalLength();
    rp.style.strokeDasharray = len; rp.style.strokeDashoffset = 0;
    anim(rp, [{ strokeDashoffset: len }, { strokeDashoffset: 0 }], { duration: 520, delay: 260, easing: 'cubic-bezier(0.3, 0.7, 0.3, 1)', fill: 'backwards' });
  }
}

// Shift blocks come down out of the cell they were read from.
function dropBlocks(blocks) {
  if (reduced()) return;
  stopAll();
  blocks.forEach(function (b, i) {
    const id = b.getAttribute('data-id');
    const cell = id ? $('#grid button[data-ids~="' + id + '"]') : null;
    let dy = -26;
    if (cell) { const c = cell.getBoundingClientRect(), r = b.getBoundingClientRect(); dy = Math.max(-260, c.top - r.top); }
    anim(b, [{ transform: 'translateY(' + dy + 'px)', opacity: 0.15 }, { transform: 'none', opacity: 1 }],
      { duration: 280, delay: i * 35, easing: 'cubic-bezier(0.2, 0.8, 0.2, 1)', fill: 'backwards' });
  });
}

// The one moment of delight: pencil turns to ink once the calendar is saved.
function inkBlocks() {
  const name = app.selected;
  const blocks = $$('#lifted .block, #lifted .chip');
  if (!app.inked[name]) return;
  blocks.forEach(function (b, i) {
    if (reduced()) { b.classList.add('inked'); return; }
    setTimeout(function () { b.classList.add('inked'); }, i * 45);
  });
}

// A view arrives from the side its tab is on.
function enterView(panel, dir) {
  const kids = Array.prototype.slice.call(panel.children).slice(0, 4);
  kids.forEach(function (k, i) { anim(k, [{ opacity: 0, transform: 'translateX(' + (dir * 14) + 'px)' }, { opacity: 1, transform: 'none' }], { duration: 220, delay: i * 30, easing: 'cubic-bezier(0.2, 0.8, 0.2, 1)', fill: 'backwards' }); });
}

// Rows of a list come in one after another, only the first time a list is drawn.
const staggered = new WeakSet();
function stagger(rows) {
  if (!rows.length) return;
  const parent = rows[0].parentNode && rows[0].parentNode.parentNode;
  if (!parent || staggered.has(parent)) return;
  staggered.add(parent);
  rows.slice(0, 14).forEach(function (r, i) { anim(r, [{ opacity: 0, transform: 'translateX(-8px)' }, { opacity: 1, transform: 'none' }], { duration: 200, delay: i * 28, easing: 'cubic-bezier(0.2, 0.8, 0.2, 1)', fill: 'backwards' }); });
}
