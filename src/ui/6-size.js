// The fourth view: what the file weighs, what makes it heavy, and what squeezing did to the pages.

const cmp = { pic: -1, split: 50, zoom: 2.6, x: 0.5, y: 0.34, busy: 0 };

function paintSize() {
  const { job } = app, box = $('size-body');
  if (!job) return;
  if (!app.result) { $('size-says').textContent = 'Once there are files in the pack, this shows what they weigh and what can be done about it.'; box.innerHTML = ''; return; }
  const { size } = job, files = app.finals, total = files.reduce((n, f) => n + f.report.bytes, 0), plain = files.reduce((n, f) => n + f.report.plain, 0);
  const pics = files.flatMap((f, k) => { const off = files.slice(0, k).reduce((n, x) => n + x.report.pages, 0); return f.report.pictures.map((p) => ({ ...p, page: p.page + off })); });
  const heavy = pics.filter((p) => p.before > 5000), lim = size.limit, over = lim && files.some((f) => f.report.bytes > lim);
  $('size-says').innerHTML = over ? `${size.mode === 'leave' ? 'With the pictures left alone this comes to' : size.keep.length ? 'With those documents kept sharp this comes to' : size.mode === 'small' ? 'This comes to' : 'Even at its smallest this comes to'} ${Core.size(Math.max(...files.map((f) => f.report.bytes)))}, over the ${Core.size(lim)} limit. ${size.mode !== 'limit' || size.keep.length ? 'Let it squeeze more, leave' : 'Leave'} a page out, or split it into parts under <button type="button" class="word" data-go="give">Hand in</button>.`
    : plain - total > 2000 ? `Squeezed from ${Core.size(plain)}${lim ? `, only as far as the ${Core.size(lim)} limit needs` : ''}.` : lim ? `It fits under ${Core.size(lim)} as it is, so not one picture has been touched.` : 'No limit to meet, so every picture is exactly as you gave it.';
  const sum = (k) => job.sections.filter((s) => s.pages.length).map((s) => ({ s, v: files.reduce((n, f) => n + ((f.report.sections[s.id] || {})[k] || 0), 0) }));
  const before = sum('before'), after = sum('after'), top = Math.max(plain, lim || 0, 1);
  const bar = (list, all, label) => { const used = list.reduce((n, x) => n + x.v, 0); return `<div class="bar-row"><span class="b-name">${label}</span><div class="bar"><div class="fill" style="width:${100 * all / top}%">${list.filter((x) => x.v > all * 0.004).map((x) => `<i data-c="${job.sections.indexOf(x.s) % 6}" style="flex:${x.v}" title="${esc(x.s.title)}: ${Core.size(Math.round(x.v))}">${x.v / top > 0.13 ? `<em>${esc(x.s.title)}</em>` : ''}</i>`).join('')}${all - used > all * 0.004 ? `<i class="rest" style="flex:${all - used}" title="Words, fonts and structure: ${Core.size(Math.round(all - used))}"></i>` : ''}</div></div><b class="b-size">${Core.size(all)}</b></div>`; };
  const radio = (v, label, help) => `<label class="choice"><input type="radio" name="mode" value="${v}" ${size.mode === v ? 'checked' : ''}><span><b>${label}</b><small>${help}</small></span></label>`;
  const unit = lim && lim < 1e6 ? 'KB' : 'MB';
  redraw(box, `
    <div class="scale" style="--lim:${lim ? 100 * Math.min(1, lim / top) : 0}%">${bar(before, plain, 'As given')}${bar(after, total, 'Finished')}${lim && files.length === 1 ? `<div class="limit"><span>limit ${Core.size(lim)}</span></div>` : ''}</div>
    <div class="bench">
      <div class="compare" id="compare" ${heavy.length ? 'data-own' : ''}>${heavy.length ? '' : '<p class="quiet">There are no scans or photos in this pack, so there is nothing to squeeze. Typed pages weigh next to nothing.</p>'}</div>
      <form class="settings" id="size-form" onsubmit="return false">
        <div class="set"><div class="pair"><label for="s-limit">Keep each file under</label><span class="with-unit"><input id="s-limit" name="limit" type="text" inputmode="decimal" value="${lim ? Core.round(lim / (unit === 'KB' ? 1e3 : 1e6), 2) : ''}" placeholder="no limit"><select name="unit" aria-label="Unit"><option ${unit === 'MB' ? 'selected' : ''}>MB</option><option ${unit === 'KB' ? 'selected' : ''}>KB</option></select></span></div></div>
        <fieldset class="set"><legend>How hard to squeeze</legend>${radio('limit', 'Only as much as the limit needs', 'Spends every spare byte on keeping pages sharp.')}${radio('small', 'As small as still reads well', 'About 125 dots per inch. Good for email.')}${radio('leave', 'Leave the pictures alone', 'Even if that means going over.')}</fieldset>
        <div class="set"><label class="switch"><input type="checkbox" name="mono" ${size.mono ? 'checked' : ''}><i></i><span><b>Crisp black and white for plain text scans</b><small>Like a fax, only sharp. Photos and colour pages are left alone.</small></span></label><label class="switch"><input type="checkbox" name="grey" ${size.grey ? 'checked' : ''}><i></i><span><b>No colour</b><small>Every scan and photo in greys.</small></span></label></div>
        ${heavy.length > 1 ? `<fieldset class="set"><legend>Keep these as sharp as possible</legend>${before.filter((x) => x.v).map(({ s }) => `<label class="tick"><input type="checkbox" name="keep" value="${s.id}" ${size.keep.includes(s.id) ? 'checked' : ''}><span>${esc(s.title)}</span></label>`).join('')}</fieldset>` : ''}
      </form>
    </div>`);
  if (heavy.length) { const worst = heavy.map((p) => [p, pics.indexOf(p)]).sort((a, b) => (b[0].level - a[0].level) || (b[0].before - a[0].before)); if (!heavy.includes(pics[cmp.pic])) cmp.pic = worst[0][1]; paintCompare(pics, heavy); }
}

function paintCompare(pics, heavy) {
  const p = pics[cmp.pic];
  if (!p) return;
  const n0 = app.job.marks.numbers.start, word = p.fax ? 'black and white' : Shrink.word(p.dpi);
  redraw($('compare'), `<div class="c-pick" role="group" aria-label="Which page to compare">${heavy.map((q) => `<button type="button" class="word ${q === p ? 'on' : ''}" data-cmp="${pics.indexOf(q)}" aria-pressed="${q === p}">Page ${q.page + n0}</button>`).join('')}</div>
    <div class="lens" id="lens" tabindex="0" role="slider" aria-label="Slide between the page as given and the page as finished" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${cmp.split}" style="--split:${cmp.split}%"><div class="side was" id="lens-was" data-own></div><div class="side now" id="lens-now" data-own></div><span class="tag t-was">as given, ${Core.size(p.before)}</span><span class="tag t-now">finished, ${Core.size(p.after)}</span><i class="edge"></i></div>
    <p class="quiet">${p.after === p.before ? `This page is untouched at ${p.dpi} dots per inch.` : p.was - p.dpi < 3 ? `Still ${p.dpi} dots per inch${p.fax ? ', in black and white' : ', only stored more tightly'}.` : `${p.was} dots per inch became ${p.dpi}, which is ${word} in print.`}${p.faded ? ' It had no more than a faint tint, so it is stored in greys.' : ''} Drag the line to compare. <button type="button" class="word" data-do="lens-move">Look at another part</button></p>`);
  drawLens(p);
}

async function drawLens(p) {
  const turn = ++cmp.busy, lens = $('lens'), [f, i] = whichFinal(p.page), lay = app.finals[f].report.layout[i], src = fileOf(lay.file);
  if (!src) return;
  const W = lens.clientWidth, H = lens.clientHeight, size = app.finals[f].report.sizes[i], key = `${app.made}/${p.page}`;
  if (cmp.key !== key) {
    const px = Math.min(2600, size[0] * cmp.zoom * 1.5);
    const now = await drawPage(await finalPdf(f), i + 1, { width: px, density: 1 });
    if (turn !== cmp.busy) return;
    const opens = i === 0 || app.finals[f].report.layout[i - 1].section !== lay.section || app.finals[f].report.layout[i - 1].kind === 'title', need = bands();
    if (opens && app.job.marks.labels.on) need.top = 34;
    const scale = Plan.placePage(src.pages[lay.index], lay.turn, app.job.marks, need, lay.crop);
    const facts = src.pages[lay.index], w = lay.turn % 180 ? facts.h : facts.w, k = scale.place ? scale.place.scale : 1, unit = now.width / size[0];
    const was = await drawPage(await app.files.get(lay.file).pdf, lay.index + 1, { width: w * k * unit, density: 1, turn: lay.turn, crop: lay.crop });
    if (turn !== cmp.busy) return;
    if (cmp.spot !== p.page) { cmp.spot = p.page; [cmp.x, cmp.y] = busiest(now, W, H); }
    Object.assign(cmp, { key, now, was, off: scale.place ? [scale.place.x * unit, now.height - scale.place.y * unit - was.height] : [0, 0] });
  }
  const { now, was, off } = cmp, left = Math.min(0, Math.max(W - now.width, W / 2 - now.width * cmp.x)), up = Math.min(0, Math.max(H - now.height, H / 2 - now.height * cmp.y));
  now.style.transform = `translate(${left}px,${up}px)`; was.style.transform = `translate(${left + off[0]}px,${up + off[1]}px)`;
  $('lens-now').replaceChildren(now); $('lens-was').replaceChildren(was);
}
// Open the comparison where there is something to compare: the spot with the most going on.
const SPOTS_TO_SEE = [[0.5, 0.34], [0.25, 0.14], [0.75, 0.14], [0.5, 0.6], [0.75, 0.8], [0.25, 0.8]];
function busiest(c, W, H) {
  const s = document.createElement('canvas'), k = 160 / c.width;
  s.width = 160; s.height = Math.max(1, Math.round(c.height * k));
  const g = s.getContext('2d', { willReadFrequently: true });
  g.drawImage(c, 0, 0, s.width, s.height);
  const w = Math.max(8, Math.round(Math.min(c.width, W) * k)), h = Math.max(8, Math.round(Math.min(c.height, H) * k));
  const life = ([x, y]) => { const { data } = g.getImageData(Math.max(0, Math.min(s.width - w, Math.round(s.width * x - w / 2))), Math.max(0, Math.min(s.height - h, Math.round(s.height * y - h / 2))), w, h); let n = 0; for (let i = 4; i < data.length; i += 4) n += Math.abs(data[i + 1] - data[i - 3]); return n; };
  return SPOTS_TO_SEE.slice().sort((a, b) => life(b) - life(a))[0];
}
function bands() {
  const m = app.job.marks, need = { top: 0, bottom: 0 };
  if (m.numbers.on) need[m.numbers.pos.startsWith('top') ? 'top' : 'bottom'] = 34;
  if (m.header.on && m.header.text.trim()) need[m.header.pos.startsWith('top') ? 'top' : 'bottom'] = 34;
  return need;
}
function setSplit(v) { cmp.split = Math.max(0, Math.min(100, v)); const l = $('lens'); l.style.setProperty('--split', `${cmp.split}%`); l.setAttribute('aria-valuenow', Math.round(cmp.split)); }

function sizeChanged(el) {
  const { name } = el;
  change('', (job) => {
    const s = job.size, form = $('size-form');
    if (name === 'mode') s.mode = el.value;
    else if (name === 'mono' || name === 'grey') s[name] = el.checked;
    else if (name === 'keep') s.keep = [...form.querySelectorAll('[name=keep]:checked')].map((x) => x.value);
    else { const v = parseFloat(form.elements.limit.value.replace(',', '.')); s.limit = v > 0 ? Math.round(v * (form.elements.unit.value === 'KB' ? 1e3 : 1e6)) : 0; }
  }, { quiet: true });
}
