// The first view: their words, marked up with what the pack does about each of them.

const PRESETS = [
  ['a job or course application', 'Please upload your supporting documents as a single PDF, no larger than 5 MB. Every page should be A4 and numbered.'],
  ['coursework marked anonymously', 'Submit your work as one PDF, no larger than 20 MB. Your candidate number must appear on every page. Do not put your name anywhere in the file.'],
  ['receipts for a claim', 'Send your receipts as one PDF, no larger than 10 MB, with a contents page and page numbers.'],
  ['a bundle for a hearing', 'Please send one PDF with an index and bookmarks, A4, with page numbers at the bottom right.'],
  ['an email attachment', 'Everything in one PDF, no larger than 10 MB.'],
  ['nothing in particular', 'One PDF.'],
];

function showAsk(edit) {                                  // true: edit; false: show; null: leave as it is
  if (edit === null) return;
  $('ask-edit').hidden = !edit; $('asked').hidden = edit;
  if (edit) $('ask-text').focus({ preventScroll: true });
}

// Files came first: the box for their words stays open beside them, without taking the keyboard.
function askStillOpen() {
  if (!$('ask-edit').hidden) return;
  offerAsks(); $('ask-text').value = ''; $('ask-cancel').hidden = true;
  $('ask-edit').hidden = false; $('asked').hidden = true;
}

const breakable = (s) => esc(s).replace(/_/g, '_<wbr>');
function marked(text, checks) {
  // Rules that sit inside a listed document ("signed reference") are folded into it.
  const items = checks.filter((c) => c.kind === 'item'), list = [];
  for (const c of checks.slice().sort((a, b) => a.from - b.from || b.to - a.to)) {
    const home = c.kind !== 'item' && items.find((i) => c.from < i.to && c.to > i.from);
    if (home) { if (c.kind === 'yours') home.also = c; continue; }
    if (list.length && c.from < list[list.length - 1].to) continue;
    list.push(c);
  }
  let html = '', at = 0;
  list.forEach((c, i) => {
    let before = text.slice(at, c.from);
    const bullet = (/(?:^|\n)[ \t]*((?:[-*\u2022\u00b7\u2013]|\(?[\da-z]{1,2}[.):])[ \t]+)$/i.exec(before) || [])[1] || '';   // so a dash is never left alone on its line
    if (bullet) before = before.slice(0, -bullet.length);
    html += esc(before);
    const tail = (/^[.,;:)?!"'\u201d\u2019]+/.exec(text.slice(c.to)) || [''])[0];
    const gloss = c.also && c.state === 'met' ? `${c.short}, for you to check` : c.short;
    html += `<button type="button" class="req ${c.also && c.state === 'met' ? 'you' : c.state}" style="--i:${i}" data-go="${c.view}"${c.kind === 'item' ? ` data-item="${c.from}"` : ''} title="${esc(c.says)}"><span>${esc(bullet)}<span class="w">${breakable(text.slice(c.from, c.to))}</span>${esc(tail)}</span><span class="g">${ICON[c.also && c.state === 'met' ? 'you' : c.state]}<span class="sr">${STATE[c.state]}</span>${esc(gloss)}</span></button>`;
    at = c.to + tail.length;
  });
  html += esc(text.slice(at));
  return html.replace(/\n{2,}/g, '<br><br>').replace(/\n/g, '<br>');
}

function paintAsk() {
  const { job } = app, has = job && job.ask.trim();
  if (!job) return;
  const checks = app.result ? app.checks : Plan.checks(job, { files: [], dpi: 0, nameHits: null, missing: [], found: null }).map((c) => ({ ...c, state: 'wait', short: c.kind === 'item' && job.sections.some((s) => s.item !== null && s.pages.length) ? 'one moment' : 'waiting' }));
  const html = has ? `${app.result ? marked(job.ask, checks) : markedWaiting(job.ask, checks)}${app.sample ? '' : ' <button type="button" class="word reword" data-do="edit-ask">Change the wording</button>'}` : '';
  // Same words as before: change only the answers underneath, so the highlighter does not run again.
  const probe = document.createElement('div'), words = (el) => [...el.querySelectorAll('.w')].map((w) => w.textContent).join('|');
  probe.innerHTML = html;
  const now = [...$('asked').querySelectorAll('.req')], next = [...probe.querySelectorAll('.req')];
  if (now.length === next.length && words($('asked')) === words(probe) && Boolean($('asked').querySelector('.reword')) === !app.sample) {
    next.forEach((n, i) => { now[i].className = n.className; now[i].title = n.title; now[i].dataset.go = n.dataset.go; now[i].lastElementChild.innerHTML = n.lastElementChild.innerHTML; });
  } else { $('asked').innerHTML = html; settleSoon(); }
  tuck();
  paintVerdict();
}
const markedWaiting = (text, checks) => marked(text, checks).replace(/<svg class="i"[\s\S]*?<\/svg>|undefined/g, '');

// A long answer under a short phrase would push the next words along, so it is let out underneath
// them, as far as there is room before the next answer.
function tuck() {
  const reqs = [...$('asked').querySelectorAll('.req')];
  for (const r of reqs) r.style.marginRight = '';
  reqs.forEach((r, i) => {
    const spare = r.lastElementChild.offsetWidth - r.firstElementChild.offsetWidth;
    if (spare < 4) return;
    const next = reqs[i + 1], a = r.getBoundingClientRect(), b = next ? next.getBoundingClientRect() : null, gap = b && Math.abs(b.top - a.top) < 4 ? b.left - a.right - 12 : spare;
    if (gap > 0) r.style.marginRight = `${-Math.min(spare, gap)}px`;
  });
  // Letting one out can bring the next one up beside it, so any two answers that now touch are put back.
  for (let pass = 0; pass < 4; pass++) {
    const at = reqs.map((r) => r.lastElementChild.getBoundingClientRect()), edge = $('asked').getBoundingClientRect().right + 1, close = reqs.filter((r, i) => r.style.marginRight && (at[i].right > edge || (reqs[i + 1] && Math.abs(at[i].top - at[i + 1].top) < 8 && at[i].right > at[i + 1].left - 6)));
    if (!close.length) break;
    for (const r of close) r.style.marginRight = '';
  }
}

let settling = 0;
function settleSoon() { document.body.classList.remove('settled'); clearTimeout(settling); settling = setTimeout(() => document.body.classList.add('settled'), 1600); }

function tally() {
  const c = app.checks || [];
  return { met: c.filter((x) => x.state === 'met').length, broken: c.filter((x) => x.state === 'broken'), you: c.filter((x) => x.state === 'you'), all: c.length };
}

function paintVerdict() {
  const box = $('verdict'), { job } = app;
  $('strung').hidden = !app.result && !app.sample;
  if (!app.result) {
    const n = app.opening;
    redraw(box, n ? `<p class="call">Reading ${Core.plural(n, 'file')}</p>` : app.working ? '<p class="call">Putting it together</p>' : `<p class="empty">${job && job.ask.trim() ? 'Choose files, and your one PDF comes out here.' : 'It comes out here, checked against what they asked.'}</p>`);
    return;
  }
  const t = tally(), f = app.result.files, one = f.length === 1, total = f.reduce((n, x) => n + x.bytes, 0), pages = f.reduce((n, x) => n + x.pages, 0);
  const went = recs().filter((r) => !r.problem), was = went.reduce((n, r) => n + r.size, 0), bad = recs().filter((r) => r.problem);
  const call = t.broken.length ? `${t.broken.length === 1 ? 'One thing' : `${t.broken.length} things`} to fix: ${esc(t.broken[0].says)}` : t.you.length ? `Ready, once you have checked ${t.you.length === 1 ? 'one thing' : `${t.you.length} things`} only you can.` : t.all ? 'Ready. Everything highlighted is met.' : 'Ready.';
  const how = one ? `<strong>${esc(f[0].name)}</strong> is ${Core.plural(pages, 'page')} and ${Core.size(total)}. ${Core.plural(went.length, 'file')} went in at ${Core.size(was)}.${app.sample || !t.all ? '' : ' If they said anything that is not highlighted, check that yourself.'}` : `<strong>${f.length} PDFs</strong>, ${Core.plural(pages, 'page')} and ${Core.size(total)} between them.`;
  redraw(box, `<div class="words"><p class="call ${t.broken.length ? 'is-broken' : ''}">${call}</p><p class="how">${how}</p>${todo(t)}${bad.length ? `<p class="how"><b>${bad.length === 1 ? `${esc(bad[0].name)} is not in it.` : `${bad.length} files are not in it.`}</b> <button type="button" class="word" data-do="see-bad">${bad.length === 1 && /password/.test(bad[0].code) ? 'Type its password' : 'See why'}</button></p>` : ''}</div><button type="button" class="${app.sample ? 'slip' : 'go'} big" data-do="save">${one ? 'Save the PDF' : 'Save them all'}</button>`);
}

// Under the verdict: the quickest way to put the first thing right.
function todo(t) {
  if (app.sample || !t.broken.length) return '';
  const lost = app.order.filter(unplaced).length, first = t.broken[0], gap = t.broken.some((c) => c.kind === 'item' && c.short === 'missing');
  if (lost && gap) return `<p class="how"><b>${lost === 1 ? 'One file is' : `${lost} files are`} set aside</b>, because nothing in ${lost === 1 ? 'it' : 'them'} says what ${lost === 1 ? 'it is' : 'they are'}. <button type="button" class="word" data-do="say-what">Say what ${lost === 1 ? 'it is' : 'each one is'}</button></p>`;
  return first.view && first.view !== 'ask' ? `<p class="how"><button type="button" class="word" data-go="${first.view}"${first.kind === 'item' ? ` data-item="${first.from}"` : ''}>${first.view === 'give' ? 'Fill it in' : 'Show me where'}</button></p>` : '';
}
const homesOf = (id) => (app.job ? app.job.sections.filter((s) => s.pages.some((p) => p.file === id)) : []);
const loosePages = (id) => app.job.aside.filter((p) => p.file === id && (p.why === 'spare' || p.why === 'hand')).sort((x, y) => x.index - y.index);
const unplaced = (id) => !fileOf(id).problem && !homesOf(id).length && loosePages(id).some((p) => p.why === 'spare');

// What a file is, as a choice: a scan called scan0043 can be named without leaving this view.
function whatIs(id, home) {
  const { job } = app, listed = job.sections.filter((s) => s.item !== null);
  if (app.sample || !listed.length || home.length > 1 || (!home.length && !loosePages(id).length)) return '';
  const at = home[0], own = at && at.item === null ? [at] : [], lost = unplaced(id);
  return `<select id="is-${id}" class="${lost ? 'ask-me' : ''}" data-what="${id}" aria-label="What ${esc(fileOf(id).name)} is">${at ? '' : `<option value="" selected>${lost ? 'What is this?' : 'Left out'}</option>`}${[...listed, ...own].map((s) => `<option value="${s.id}" ${s === at ? 'selected' : ''}>${esc(s.title)}${s.pages.length || job.items[s.item].optional ? '' : ' (missing)'}</option>`).join('')}${at ? '<option value="aside">Leave it out</option>' : ''}</select>`;
}
function sayWhat(id, to) {
  const home = homesOf(id)[0], pages = home ? home.pages.filter((p) => p.file === id) : loosePages(id), s = section(to), name = fileOf(id).name;
  if (to && pages.length) moveTo(pages, to, -1, s ? `${name} goes in as ${s.title}.` : `${name} is left out.`);
}

// The finished pack, strung together.
function paintStrip() {
  const strip = $('strip');
  if (!app.result || !app.finals) { strip.innerHTML = ''; drawString(); return; }
  const lay = app.finals.flatMap((f) => f.report.layout), sizes = app.finals.flatMap((f) => f.report.sizes), n0 = app.job.marks.numbers.start;
  if (strip.dataset.key === String(app.made)) return;
  strip.dataset.key = app.made;
  let last = null;
  const html = `${lay.slice(0, 60).map((p, i) => {
    const s = p.section ? section(p.section) : null, head = p.section !== last && s ? s.title : p.kind === 'contents' && !i ? 'Contents' : '';
    last = p.section;
    return `<figure class="leaf" style="--i:${i}"><div class="sheet${sizes[i][0] > sizes[i][1] ? ' flat' : ''}" style="aspect-ratio:${sizes[i].join(' / ')}" data-final="${i}"></div><figcaption><b>${n0 + i}</b> ${esc(head)}</figcaption></figure>`;
  }).join('')}${lay.length > 60 ? `<p class="and-more">and ${lay.length - 60} more</p>` : ''}`;
  // Same pages in the same places: swap the pictures as they are drawn instead of starting again.
  const probe = document.createElement('div');
  probe.innerHTML = html;
  const shape = (el) => [...el.querySelectorAll('[data-final]')].map((x) => x.className + parseFloat(x.style.aspectRatio).toFixed(1)).join() + el.textContent;
  if (shape(strip) !== shape(probe)) strip.innerHTML = html;
  fillStrip();
}

// Pages are drawn as they come into sight, one at a time, so a long pack does not hold things up.
let stripQueue = Promise.resolve();
const stripWatch = 'IntersectionObserver' in window ? new IntersectionObserver((list) => { for (const e of list) if (e.isIntersecting) { stripWatch.unobserve(e.target); drawLeaf(e.target, app.turn); } }, { root: $('strip'), rootMargin: '0px 700px' }) : null;
function fillStrip() {
  drawString();
  for (const box of $('strip').querySelectorAll('[data-final]')) if (stripWatch) { stripWatch.unobserve(box); stripWatch.observe(box); } else drawLeaf(box, app.turn);
}
function drawLeaf(box, turn) {
  stripQueue = stripQueue.then(async () => {
    if (turn !== app.turn || !app.finals || !box.isConnected) return;
    const n = Number(box.dataset.final), [f, i] = whichFinal(n), c = await drawPage(await finalPdf(f), i + 1, { width: stripWidth(app.finals[f].report.sizes[i]) });
    if (turn !== app.turn) return;
    c.setAttribute('role', 'img'); c.setAttribute('aria-label', `Page ${n + app.job.marks.numbers.start}`);
    box.replaceChildren(c);
  }).catch(() => {});
}
const stripWidth = ([w, h]) => (w > h ? Math.round(190 * w / h) : Math.round(236 * w / h));

// The string: a treasury tag, threaded by somebody in a hurry.
function drawString() {
  const svg = $('string'), strip = $('strip'), leaves = [...strip.querySelectorAll('.leaf')];
  if (!leaves.length) { svg.innerHTML = ''; return; }
  const W = strip.scrollWidth, H = strip.offsetHeight;
  svg.setAttribute('viewBox', `0 0 ${W} ${H + 70}`); svg.style.width = `${W}px`; svg.style.height = `${H + 70}px`;
  svg.style.transform = `translateX(${-strip.scrollLeft}px)`;
  const holes = leaves.map((l) => { const s = l.querySelector('.sheet'); return [l.offsetLeft + 17, l.offsetTop + s.offsetTop + 17]; });
  const wob = [9, 15, 6, 18, 11, 7, 16, 10];
  const [fx, fy] = holes[0], sx = Math.max(17, fx - 46), sy = fy - 34;      // it starts just off the first page's corner
  let d = `M ${sx} ${sy} C ${sx + 16} ${sy - 10}, ${fx - 4} ${sy + 4}, ${fx} ${fy}`;
  for (let i = 1; i < holes.length; i++) {
    const [x0, y0] = holes[i - 1], [x1, y1] = holes[i], sag = wob[i % wob.length];
    d += ` C ${x0 + (x1 - x0) * 0.3} ${y0 - sag - 4}, ${x0 + (x1 - x0) * 0.62} ${y1 - sag * 1.7}, ${x1} ${y1}`;
  }
  const [lx, ly] = holes[holes.length - 1], end = [lx + 74, ly - 44];
  d += ` C ${lx + 22} ${ly + 12}, ${lx + 58} ${ly + 2}, ${end[0]} ${end[1]}`;
  const bar = (x, y, a) => `<g transform="translate(${x} ${y}) rotate(${a})"><rect x="-4" y="-17" width="8" height="35" rx="3.4" fill="#8d9a99"/><rect x="-2.6" y="-15" width="2.2" height="31" rx="1" fill="#dfe7e6"/><path d="M-5.5-2.5h11v5.8h-11z" fill="#6c7978"/></g>`;
  svg.innerHTML = `<path d="${d}" fill="none" stroke="rgba(20,48,43,.2)" stroke-width="4" transform="translate(2 4)" stroke-linecap="round"/><path d="${d}" fill="none" stroke="#14694a" stroke-width="3.8" stroke-linecap="round"/><path d="${d}" fill="none" stroke="#3f9a73" stroke-width="1.2" stroke-dasharray="3 4" stroke-linecap="round"/>${bar(sx, sy, 62)}${bar(end[0], end[1], -38)}`;
}

// The files that went in, with everything that was decided about each.
function paintFiles() {
  const rows = app.order.map((id) => {
    const { rec } = app.files.get(id), home = app.job ? app.job.sections.filter((s) => s.pages.some((p) => p.file === id)) : [], said = (app.job ? app.job.said : []).filter((s) => s.file === id && !(s.kind === 'spare' && home.length && /does not match/.test(s.says)));
    const what = rec.problem ? '' : `${Plan.KINDS[rec.kind] || { jpeg: 'photo', png: 'picture', image: 'picture', docx: 'Word document', heic: 'photo' }[rec.kind] || 'file'}, ${Core.plural(rec.pages.length, 'page')}, ${Core.size(rec.size)}`;
    const notes = [...said.map((s) => short(s, rec)), ...rec.notes.map(esc)];
    const locked = rec.code === 'password' || rec.code === 'wrong-password';
    return `<li class="file ${rec.problem ? 'is-bad' : ''}"><div class="f-name"><strong>${esc(rec.name)}</strong><span>${what}</span></div><div class="f-said">${rec.problem ? `<p class="bad">${esc(rec.problem)}</p>` : `<p>${home.length ? `Goes in as <b>${home.map((s) => esc(s.title)).join(', ')}</b>.` : 'Set aside.'}${home.length && app.job.items.length && !said.some((s) => s.kind === 'spare') && lonely(id, home) ? ' It was the only file left and this was the only gap, so check it belongs there.' : ''}</p>`}${locked ? `<form class="unlock" data-unlock="${id}"><label for="pw-${id}">Password</label><input id="pw-${id}" type="password" autocomplete="off"><button class="slip">Unlock</button></form>` : ''}${notes.map((n) => `<p>${n}</p>`).join('')}</div><button type="button" class="word f-out" data-remove="${id}" aria-label="Remove ${esc(rec.name)}">Remove</button></li>`;
  });
  if (app.opening) rows.push(`<li class="file reading"><div class="f-name"><strong>Reading ${Core.plural(app.opening, 'file')}</strong></div></li>`);
  redraw($('files'), rows.join('') || '<li class="file none"><p>Nothing yet. PDFs, photos, scans, Word documents and text files all go in, and a zip opens up into whatever is inside it.</p></li>');
  if (recs().some((r) => r.problem) && window.innerWidth > 720) $('went-in').open = true;
  $('went-in').hidden = !rows.length; $('awkward').hidden = !app.sample;
  paintBrought();
}

// The second thing that goes in: each file, and where its pages went, on one line.
function paintBrought() {
  const lines = app.order.map((id) => {
    const { rec } = app.files.get(id), home = app.job ? app.job.sections.filter((s) => s.pages.some((p) => p.file === id)) : [];
    return `<li class="${rec.problem ? 'bad' : ''}"><b title="${esc(rec.name)}">${esc(rec.name)}</b><span>${rec.problem ? `<button type="button" class="word" data-do="see-bad">${/password/.test(rec.code) ? 'needs its password' : 'not in it: see why'}</button>` : whatIs(id, home) || (home.length ? esc(home.length > 2 ? `${home.length} documents` : home.map((s) => s.title).join(', ')) : 'set aside')}</span></li>`;
  });
  if (app.opening) lines.push(`<li><b>Reading ${Core.plural(app.opening, 'file')}</b><span></span></li>`);
  const none = !lines.length;
  redraw($('brought'), `${none ? '' : `<ul>${lines.join('')}</ul>`}<div class="bring ${none ? 'is-empty' : ''}"><button type="button" class="${none && app.job && app.job.ask.trim() ? 'go' : 'slip'}" id="brought-go" data-do="pick">${none ? 'Choose files' : app.sample ? 'Choose your own files' : 'Add more files'}</button><p>${none ? `${TOUCH ? '' : 'or drop them anywhere on this page. '}PDFs, photos, scans, Word documents, or a zip.` : TOUCH ? '' : 'or drop them anywhere'}</p></div>`);
}
const TOUCH = window.matchMedia('(pointer: coarse)').matches;
const short = (s, rec) => esc(s.says.replace(`Page ${s.index + 1} of ${rec.name}`, `Page ${s.index + 1}`).replace(` of ${rec.name}`, '').replace(`${rec.name} `, 'It '));
function lonely(id, home) {
  const s = home[0], rec = fileOf(id);
  return home.length === 1 && s.item !== null && Ask.score(app.job.items[s.item].label, rec) < 3 && !app.hand;
}
