/* ---------- Checking a file someone else redacted ---------- */

// Join word groups that sit under the same box (an address block is several
// lines under one box) so each box is counted once.
function sameDarkBox(a, b) {
  if (!a.darkBox || !b.darkBox) return false;
  const ov = NU.boxOverlap(a.darkBox, b.darkBox);
  return ov > 0.7 * Math.min((a.darkBox[2] - a.darkBox[0]) * (a.darkBox[3] - a.darkBox[1]), (b.darkBox[2] - b.darkBox[0]) * (b.darkBox[3] - b.darkBox[1]));
}

function mergeGroups(groups) {
  const out = [];
  for (const g of groups) {
    const hit = out.find(o => o.cls === g.cls && o.page === g.page && (g.cls === 'covered' && o.darkBox && g.darkBox ? sameDarkBox(o, g) : (g.box[0] < o.box[2] + 6 && g.box[2] > o.box[0] - 6 && g.box[1] < o.box[3] + 4 && g.box[3] > o.box[1] - 4)));
    if (hit) { hit.box = NU.unionBox(hit.box, g.box); hit.text += '\n' + g.text; }
    else out.push(Object.assign({}, g, { box: g.box.slice() }));
  }
  return out;
}

async function checkFile(name, bytes, password) {
  const c = { id: 'c' + (++S.seq), name, bytes, kind: NU.fileKind(name, bytes), state: 'reading', items: [], groups: [], leaks: 0, password };
  try {
    if (c.kind === 'pdf') {
      let doc;
      try { doc = await openPdfJs(bytes, password); }
      catch (e) {
        if (e && e.name === 'PasswordException') { c.state = 'locked'; c.problem = e.code === 2 ? 'That password did not open it.' : 'This PDF is locked. Type its password to check it.'; return c; }
        const r = NU.rescuePdf(bytes);
        if (!r) throw e;
        doc = await openPdfJs(r.bytes);
        c.rescued = r;
      }
      const pages = [];
      for (let i = 0; i < doc.numPages; i++) { pages.push(await readPdfPage(doc, i, true)); if (i % 3 === 2) await nextFrame(); }
      c.pages = pages;
      c.doc = doc;
      const facts = await pdfFacts(doc, pages, bytes, password);
      c.facts = facts;
      c.items = NU.pdfInventoryItems(facts);
      c.groups = mergeGroups(pages.flatMap(p => p.groups.map(g => Object.assign({}, g, { page: p.index }))));
      c.scan = pages.every(p => !p.text.text.trim());
    } else if (c.kind === 'docx') {
      const entries = await NU.unzip(bytes);
      if (!entries.some(e => e.name === 'word/document.xml')) { c.state = 'failed'; c.problem = 'This zip is not a Word document (it has no word/document.xml inside).'; return c; }
      c.items = NU.docxInventory(entries).items;
      c.rescuedZip = !!entries.rescued;
    } else if (c.kind === 'xlsx') {
      const entries = await NU.unzip(bytes);
      if (!entries.some(e => e.name === 'xl/workbook.xml')) { c.state = 'failed'; c.problem = 'This zip is not an Excel workbook (it has no xl/workbook.xml inside).'; return c; }
      c.items = NU.xlsxInventory(entries).items;
      c.rescuedZip = !!entries.rescued;
    } else if (['png', 'jpeg', 'webp', 'gif'].includes(c.kind)) {
      c.items = [];
      c.picture = true;
    } else {
      c.state = 'failed';
      c.problem = NU.UNSUPPORTED[c.kind] || NU.UNSUPPORTED.unknown;
      return c;
    }
    c.leaks = c.groups.length + c.items.filter(i => i.risk === 'high' && !['undercover', 'invisible'].includes(i.id)).length;
    c.state = 'ready';
  } catch (e) {
    c.state = 'failed';
    c.problem = 'It could not be read: ' + plainError(e);
  }
  return c;
}

function verdictLine(c) {
  const covered = c.groups.filter(g => g.cls === 'covered').length;
  const unseen = c.groups.length - covered;
  const minor = c.items.filter(i => i.risk !== 'high').length;
  if (c.picture) return { bad: false, text: 'A picture cannot hide words under its boxes: what you see is what there is.' };
  if (c.kind === 'docx' || c.kind === 'xlsx') {
    if (c.leaks) return { bad: true, text: plural(c.leaks, 'risky thing') + ' in this file ' + (c.leaks === 1 ? 'gives' : 'give') + ' away more than it shows.' };
    return { bad: false, text: minor ? 'Nothing risky hidden in this file; the minor details it carries are listed below.' : 'Nothing hidden in this file.' };
  }
  if (c.scan) return { bad: c.leaks > 0, text: 'This is a scan, so there are no words under its boxes. ' + (c.leaks ? 'But the file carries ' + plural(c.leaks, 'other risk') + '.' : 'Nothing else hidden either.') };
  if (covered) return { bad: true, text: plural(covered, 'black box', 'black boxes') + ' on this file ' + (covered === 1 ? 'hides' : 'hide') + ' words that are still there.' + (unseen ? ' And ' + plural(unseen, 'piece') + ' of text nobody can see.' : '') };
  if (unseen) return { bad: true, text: plural(unseen, 'piece') + ' of text in this file cannot be seen on the page, but anyone can copy it out.' };
  if (c.leaks) return { bad: true, text: 'No words under boxes, but ' + plural(c.leaks, 'risky thing') + ' in the file ' + (c.leaks === 1 ? 'gives' : 'give') + ' more away.' };
  return { bad: false, text: minor ? 'Nothing under the boxes and nothing risky hidden; the minor details it carries are listed below.' : 'Nothing found under the boxes, and nothing hidden in the file.' };
}

async function drawCheckPicture(c, canvas, width) {
  if (!c.doc) return;
  const byPage = {};
  for (const g of c.groups) byPage[g.page] = (byPage[g.page] || 0) + 1;
  const pi = Object.keys(byPage).length ? +Object.entries(byPage).sort((a, b) => b[1] - a[1])[0][0] : 0;
  const page = await c.doc.getPage(pi + 1);
  const v1 = page.getViewport({ scale: 1 });
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const { view, ctx } = await renderToCanvas(page, width / v1.width * dpr, canvas, true);
  ctx.lineWidth = 2.5 * dpr;
  for (const g of c.groups.filter(g => g.page === pi)) {
    const r = toViewRect(view, g.darkBox || g.box);
    ctx.strokeStyle = '#d4173c';
    ctx.strokeRect(r[0] - 4 * dpr, r[1] - 4 * dpr, r[2] - r[0] + 8 * dpr, r[3] - r[1] + 8 * dpr);
  }
  canvas.style.maxWidth = width + 'px';
  return pi;
}

function renderChecks() {
  const box = $('#checkResults');
  box.textContent = '';
  for (const c of S.checks) {
    if (c.state === 'reading') { box.append(h('p', { class: 'hint' }, 'Checking ' + c.name + '...')); continue; }
    if (c.state === 'locked') {
      const inp = h('input', { type: 'password', 'aria-label': 'Password for ' + c.name, autocomplete: 'off' });
      box.append(h('div', { class: 'verdict' }, h('div', null, h('h3', null, c.name), h('p', { class: 'file-problem' }, c.problem),
        h('form', { class: 'pw-form', onsubmit: async ev => { ev.preventDefault(); const i = S.checks.indexOf(c); S.checks[i] = await checkFile(c.name, c.bytes, inp.value); renderChecks(); renderStatus(); } }, inp, h('button', { type: 'submit', class: 'small-btn' }, 'Check')))));
      continue;
    }
    if (c.state === 'failed') { box.append(h('div', { class: 'verdict' }, h('div', null, h('h3', null, c.name), h('p', { class: 'file-problem' }, c.problem)))); continue; }
    const v = verdictLine(c);
    const list = h('ul', { class: 'leaks' });
    for (const g of c.groups.slice(0, 12)) {
      list.append(h('li', null, h('b', null, NU.INK_WORDS[g.cls] + ', page ' + (g.page + 1)), h('span', { class: 'lt' }, g.text.replace(/\n/g, ' / '))));
    }
    const smaller = h('ul', { class: 'leaks' });
    for (const it of c.items.filter(i => !['undercover', 'invisible'].includes(i.id) && !(i.id === 'earlier' && c.facts && c.facts.versionEnds))) {
      (it.risk === 'high' ? list : smaller).append(h('li', null, h('b', null, it.label + (it.risk === 'high' ? ' (risky)' : (it.risk === 'medium' ? ' (worth a look)' : ' (minor)'))), it.detail, it.samples && it.samples.length ? h('span', null, ' ', ...it.samples.slice(0, 4).map((s, k) => [k ? ', ' : '', h('span', { class: 'lt' }, String(s).slice(0, 100))])) : null));
    }
    const f = c.facts || {};
    let earlier = null;
    if (f.versions > 1 && f.versionEnds) {
      const first = f.versionEnds[0];
      earlier = h('div', { class: 'earlier' },
        h('b', null, 'The earlier version inside'),
        f.droppedLines && f.droppedLines.length ? h('p', null, 'Lines it has that the version you see does not:') : h('p', null, 'It has the same words as the version you see.'),
        f.droppedLines && f.droppedLines.length ? h('ul', null, ...f.droppedLines.map(l => h('li', null, h('span', { class: 'lt' }, l)))) : null,
        h('button', { type: 'button', class: 'small-btn', onclick: () => { const name = NU.outputName(c.name, 'earlier version 1 of ' + f.versions); download(c.bytes.slice(0, first), name, 'application/pdf'); toast('Saved ' + name + ': the file as it was before it was edited'); } }, 'Save the earlier version'));
    }
    const pic = h('div', { class: 'verdict-pic' });
    const cv = h('canvas', { 'aria-label': 'Page of ' + c.name + ' with the leaking areas outlined in red' });
    if (c.doc) { pic.append(cv); drawCheckPicture(c, cv, 360); }
    const fix = (c.kind === 'pdf' || c.kind === 'docx' || c.kind === 'xlsx') && c.leaks ? h('button', { type: 'button', class: 'dl fix', onclick: () => fixChecked(c) }, 'Redact it properly') : null;
    box.append(h('div', { class: 'verdict' }, h('div', null,
      h('h3', null, c.name),
      h('p', { class: 'vbig' + (v.bad ? ' bad' : '') }, v.text),
      list.children.length ? list : null,
      earlier,
      smaller.children.length ? h('details', { class: 'smaller', open: !v.bad }, h('summary', null, plural(smaller.children.length, 'smaller thing') + ' it carries'), smaller) : null,
      c.rescued ? h('p', { class: 'hint' }, 'This file was cut short or damaged; ' + plural(c.rescued.pages, 'page was', 'pages were') + ' rescued and checked.') : null,
      fix ? h('p', { class: 'hint' }, 'This puts it with your files above, with every leak already marked to take out for real.') : null,
      fix), pic));
  }
}

async function fixChecked(c) {
  if (S.docs.length && S.docs.every(d => d.sample)) S.docs = [];
  const d = newDoc(NU.outputName(c.name, 'fixed').replace(/ fixed(\.[^.]+)$/, '$1'), c.bytes);
  d.password = c.password;
  S.docs.push(d);
  S.cur = S.docs.length - 1; S.page = 0;
  renderShelf();
  await readDoc(d, () => renderShelf());
  await thumbFor(d);
  renderAll();
  showPane('page');
  document.getElementById('saying').scrollIntoView({ behavior: REDUCED() ? 'auto' : 'smooth' });
  toast(c.name + ' is on the desk with its leaks marked');
}

async function addChecks(list) {
  // Copy the list first: the file picker is emptied as soon as this starts.
  const files = Array.from(list || []);
  if (files.length) S.checks = S.checks.filter(c => !c.sample);
  for (const f of files) {
    const bytes = new Uint8Array(await f.arrayBuffer());
    const c = { id: 'c' + (++S.seq), name: f.name, state: 'reading', groups: [], items: [] };
    S.checks.unshift(c);
    renderChecks();
    const done = await checkFile(f.name, bytes);
    S.checks[S.checks.indexOf(c)] = done;
    renderChecks();
    renderStatus();
  }
}

/* --- The opening figure: the sample, with black boxes you can lift --- */
const LEDE = { open: new Set([1]), sealed: null, showing: 'boxes', touched: false };

async function drawLede(c) {
  const canvas = $('#xrayCanvas');
  const tags = $('#xrayTags');
  const lids = $('#xrayLids');
  if (!c || c.state !== 'ready' || !c.doc) { tags.textContent = ''; lids.textContent = ''; $('#ledeFact').textContent = ''; return; }
  const isSealed = LEDE.showing === 'sealed' && LEDE.sealed;
  const page = await (isSealed ? LEDE.sealed.doc : c.doc).getPage(1);
  const v1 = page.getViewport({ scale: 1 });
  const sheet = $('#xraySheet');
  const W = Math.max(280, Math.min(1080, sheet.clientWidth || 900));
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const scale = W / v1.width;
  const full = document.createElement('canvas');
  const { view } = await renderToCanvas(page, scale * dpr, full, true);
  const groups = c.groups.filter(g => g.page === 0 && g.cls === 'covered');
  let bottom = 0;
  for (const g of groups) bottom = Math.max(bottom, toViewRect(view, g.box)[3]);
  const cropH = Math.min(full.height, Math.max(bottom + (window.innerWidth <= 760 ? 60 : 210) * scale * dpr, full.height * 0.3));
  canvas.width = full.width; canvas.height = Math.round(cropH);
  canvas.getContext('2d').drawImage(full, 0, 0);
  canvas.style.width = W + 'px';
  full.width = full.height = 0;
  tags.textContent = '';
  // The words under the boxes, drawn where they sit in the file. A sealed
  // copy has none, so nothing is drawn there.
  if (!isSealed) {
    const meas = document.createElement('canvas').getContext('2d');
    for (const g of c.pages[0].groups.filter(g => g.cls === 'covered')) {
      const r = toViewRect(view, g.box).map(x => x / dpr);
      const hgt = r[3] - r[1];
      const size = hgt / 1.16;
      meas.font = size + 'px Helvetica, Arial, sans-serif';
      const natural = meas.measureText(g.text).width || 1;
      const sx = Math.max(0.5, Math.min(1.6, (r[2] - r[0]) / natural));
      tags.append(h('span', { class: 'glow', style: 'left:' + r[0] + 'px;top:' + (r[1] + hgt * 0.06) + 'px;font-size:' + size + 'px;transform:scaleX(' + sx + ')' }, g.text));
    }
  }
  // One lid for each black box: press it and it swings open.
  if (lids.children.length !== groups.length) {
    lids.textContent = '';
    groups.forEach((g, i) => lids.append(h('button', { type: 'button', class: 'lid', onclick: ev => { ev.stopPropagation(); toggleLid(i); } }, h('span', { 'aria-hidden': 'true' }))));
  }
  groups.forEach((g, i) => {
    const r = toViewRect(view, g.darkBox || g.box).map(x => x / dpr);
    const el = lids.children[i];
    el.style.left = (r[0] - 1) + 'px'; el.style.top = (r[1] - 1) + 'px';
    el.style.width = (r[2] - r[0] + 2) + 'px'; el.style.height = (r[3] - r[1] + 2) + 'px';
  });
  LEDE.groups = groups;
  // On a narrow screen the sheet is wider than its window: start on the bank details.
  const win = $('#xrayScroll');
  if (!LEDE.placed && win.scrollWidth > win.clientWidth + 4) {
    const right = Math.max(...[...lids.children].map(el => el.offsetLeft + el.offsetWidth));
    win.scrollLeft = right - win.clientWidth + 22;
  }
  LEDE.placed = true;
  showLids();
}

function showLids() {
  const c = S.ledeCheck, lids = [...$('#xrayLids').children], n = lids.length;
  const isSealed = LEDE.showing === 'sealed' && LEDE.sealed;
  lids.forEach((el, i) => {
    const up = LEDE.open.has(i);
    el.classList.toggle('up', up);
    el.setAttribute('aria-expanded', String(up));
    el.setAttribute('aria-label', 'Black box ' + (i + 1) + ' of ' + n + (up ? (isSealed ? ', lifted: nothing underneath' : ', lifted: ' + LEDE.groups[i].text.replace(/\n/g, ', ')) : ', press to lift it'));
  });
  $('#xray').classList.toggle('sealed', !!isSealed);
  const all = $('#liftAll'), demo = $('#sealDemo');
  all.disabled = !n;
  all.textContent = LEDE.open.size === n ? 'Put them back' : 'Lift them all';
  demo.disabled = !n || LEDE.working;
  demo.textContent = LEDE.working ? 'Sealing...' : (isSealed ? 'Back to the black boxes' : 'Now seal it properly');
  const fact = $('#ledeFact');
  fact.textContent = '';
  if (isSealed) {
    fact.append(h('span', { class: 'big clear' }, LEDE.sealed.left ? 'Not quite.' : 'Nothing underneath.'), ' The same statement, sealed here just now, then read back and searched for ' + plural(LEDE.sealed.checked, 'detail') + (LEDE.sealed.left ? ': ' + LEDE.sealed.left + ' found again.' : ': none found. Lift any box and look.'));
    return;
  }
  const dropped = (c.facts && c.facts.droppedWords) || [];
  fact.append(h('span', { class: 'big' }, plural(n, 'black box', 'black boxes')), ', and the words are still under every one.');
  if (dropped.length) fact.append(' An earlier version saved inside the file still says \u201c' + dropped.slice(0, 4).join(' ') + '\u201d.');
}

function toggleLid(i) {
  if (LEDE.open.has(i)) LEDE.open.delete(i); else LEDE.open.add(i);
  showLids();
}

// Seal the sample for real, the same way your own files are sealed, taking
// out only what its boxes were meant to hide.
async function sealLede() {
  if (LEDE.working) return;
  if (LEDE.showing === 'sealed') { LEDE.showing = 'boxes'; LEDE.open = new Set([1]); await drawLede(S.ledeCheck); return; }
  if (!LEDE.sealed) {
    LEDE.working = true;
    showLids();
    try {
      const c = S.ledeCheck;
      const d = newDoc(c.name, c.bytes);
      await readDoc(d);
      // Look for the same details wherever else they appear (this statement
      // repeats the name and account number on page 2), and leave the rest.
      const under = [...new Set(d.finds.filter(f => f.kind === 'covered').map(f => f.text))];
      const yours = S.rules;
      S.rules = Object.assign({}, yours, { words: under });
      try { computeFinds(d); } finally { S.rules = yours; }
      for (const f of d.finds) if (f.kind !== 'covered' && f.kind !== 'word' && !under.includes(f.text)) d.off.add(f.key);
      const res = await sealPdf(d);
      const chk = await proveFile(d, res);
      LEDE.sealed = { doc: await openPdfJs(res.bytes), checked: chk.proof.checked, left: chk.proof.left.length };
    } catch (e) { toast('The sample could not be sealed: ' + plainError(e)); }
    LEDE.working = false;
    if (!LEDE.sealed) { showLids(); return; }
  }
  LEDE.showing = 'sealed';
  LEDE.open = new Set();
  await drawLede(S.ledeCheck);
}

function wireLede() {
  $('#liftAll').addEventListener('click', () => {
    const n = $('#xrayLids').children.length;
    LEDE.open = LEDE.open.size === n ? new Set() : new Set(Array.from({ length: n }, (_, i) => i));
    showLids();
  });
  $('#sealDemo').addEventListener('click', sealLede);
  // The boxes are as small as they are on the page, so a press close to one counts.
  $('#xraySheet').addEventListener('click', ev => {
    let best = -1, near = 34;
    [...$('#xrayLids').children].forEach((el, i) => {
      const b = $('#xraySheet').getBoundingClientRect();
      const x = ev.clientX - b.left, y = ev.clientY - b.top;
      const dx = Math.max(el.offsetLeft - x, 0, x - el.offsetLeft - el.offsetWidth), dy = Math.max(el.offsetTop - y, 0, y - el.offsetTop - el.offsetHeight);
      if (Math.hypot(dx, dy) < near) { near = Math.hypot(dx, dy); best = i; }
    });
    if (best >= 0) toggleLid(best);
  });
}
