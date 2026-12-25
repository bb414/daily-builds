// ---------------------------------------------------------------- working out the job again
S.leftOut = [];
S.together = true;
S.each = null;

function modelFiles() {
  return S.files.map((rec) => ({ name: rec.name, kind: rec.kind === 'pdf' ? 'pdf' : 'image', pages: rec.pages }));
}
function titleText() {
  if (!S.files.length) return '';
  return S.files.length === 1 ? S.files[0].name : S.files[0].name + ' and ' + (S.files.length - 1) + ' more';
}

function recompute() {
  const { pages, decisions } = M.pageList(modelFiles(), S.pageOptions);
  S.allPages = pages;
  S.baseDecisions = decisions;
  const known = new Set(pages.map((p) => p.id));
  S.leftOut = S.leftOut.filter((id) => known.has(id));
  if (S.order) {
    const order = S.order.filter((id) => known.has(id) || /^blank/.test(id));
    pages.forEach((p) => { if (order.indexOf(p.id) < 0 && S.leftOut.indexOf(p.id) < 0) order.push(p.id); });
    S.order = order;
  }
  const order = S.order || pages.map((p) => p.id).filter((id) => S.leftOut.indexOf(id) < 0);
  S.pages = M.applyOrder(pages, order, S.turns);
  S.each = null;
  if (!S.together && S.files.length > 1) {
    // each file on its own: the first one is shown, all of them are saved
    S.each = M.planEach(modelFiles(), S.job, S.settings[S.job], S.pageOptions);
    S.pages = S.each.length ? S.each[0].pages : [];
    S.plan = S.each.length ? S.each[0].plan : null;
    return;
  }
  S.plan = S.pages.some((p) => p.kind !== 'blank') ? M.planJob(S.job, S.pages, S.settings[S.job], { title: titleText() }) : null;
}

let refreshTimer = null;
let refreshSoft = true;
function scheduleRefresh(soft) {
  refreshSoft = refreshSoft && !!soft;
  clearTimeout(refreshTimer);
  refreshTimer = setTimeout(() => { const s = refreshSoft; refreshSoft = true; refresh(s); }, soft ? 140 : 30);
}
let drawToken = { stale: false };
function refresh(soft) {
  recompute();
  drawToken.stale = true;
  drawToken = { stale: false };
  renderHero(drawToken);
  renderPages(soft);
  renderSettings(soft);
  renderProofs(drawToken);
  renderPrinter();
  renderRail();
}

// ---------------------------------------------------------------- the first screen
function article(word) { return (/^[AEIOU]|^[FHLMNRSX]\d|^[aeiou]|^8|^11|^18/.test(word) ? 'an ' : 'a ') + word; }
function resultLine(plan) {
  if (!plan) return 'Choose a PDF or some photos to lay out. Nothing leaves this device.';
  const c = plan.counts;
  if (plan.job === 'booklet') {
    const blanks = plan.decisions.find((d) => d.code === 'blanks');
    let t = 'Print on both sides, flipping on the ' + plan.flip + ' edge, then fold the stack in half and staple it on the fold to make ' + article(plan.finished.replace(/ portrait| landscape/, '')) + ' booklet.';
    if (c.blanks) t += ' ' + blanks.text.replace(/^.*?, so /, '').replace(/^./, (m) => m.toUpperCase());
    if (c.sections > 1) t = 'Print on both sides, flipping on the ' + plan.flip + ' edge, then fold each of the ' + c.sections + ' sections and bind them together.';
    return t;
  }
  if (plan.job === 'handout') {
    const noun = / slides? /.test(plan.headline) ? 'slide' : 'page';
    return c.perSide + ' ' + noun + (c.perSide === 1 ? '' : 's') + ' to a side' + (plan.settings.lines ? ' with ruled lines for notes' : '') +
      (plan.duplex ? ', printed on both sides' : '') + ': ' + M.plural(c.sheets, 'sheet') + ' of paper instead of ' + c.pages + '.';
  }
  if (plan.job === 'poster') {
    return 'Printed on ' + M.plural(c.tiles, 'sheet') + ' of ' + M.PAPER[plan.sheet.paper].label + ' with ' + Math.round(plan.settings.overlap) + ' mm overlaps to glue, plus a key sheet that shows where each one goes.';
  }
  if (plan.settings.numbered) {
    const first = Math.floor(Number(plan.settings.numberFrom) || 0);
    return M.plural(c.cards, 'ticket') + ', ' + plan.finished + ', numbered ' + M.ticketNumber(first, plan.settings) + ' to ' + M.ticketNumber(first + c.cards - 1, plan.settings) +
      (plan.settings.cutStack ? '. Cut the stack once and each pile comes out in number order.' : '.');
  }
  return M.plural(c.cards, 'card') + ' ' + plan.finished + (plan.duplex ? ', with each back lined up behind its front' : '') + ', and marks to cut along.';
}

function sheetCaption(plan) {
  if (!plan) return '';
  if (plan.job === 'poster') return 'the finished poster: ' + plan.counts.rows + ' sheets down, ' + plan.counts.cols + ' across, joins in magenta';
  const side = plan.sides[0];
  const back = S.heroFace === 'back' && plan.sides[1] && plan.sides[1].sheet === 1 ? plan.sides[1] : null;
  const shown = back || side;
  const shownNums = shown.items.filter((it) => it.num).map((it) => (it.page < 0 ? 'blank' : it.num));
  return 'sheet 1 of ' + plan.counts.paperSheets + ', ' + (back ? 'back' : 'front') + ' / ' + M.PAPER[plan.sheet.paper].label + ' ' + (plan.sheet.landscape ? 'landscape' : 'portrait') +
    (plan.job === 'booklet' && shownNums.length ? ' / pages ' + shownNums.join(' and ') : '');
}

let heroArrived = false;
async function renderHero(token) {
  const plan = S.plan;
  $('#result').textContent = S.each ? M.plural(S.each.length, 'file') + ', ' + M.plural(S.each.reduce((n, e) => n + e.plan.counts.paperSheets, 0), 'sheet') + ' in all.' : (plan ? plan.headline : 'Nothing to lay out yet.');
  $('#resultLine').textContent = S.each ? 'Each file is laid out on its own with the same settings, and the print files are saved together in a zip. This is the first: ' + S.each[0].name + ', ' + plan.headline.replace(/\.$/, '').toLowerCase().replace(/^(\d)/, '$1') + '.' : resultLine(plan);
  $('#sampleText').textContent = S.sample ? SAMPLE_NOTES[S.job] : (S.files.length ? 'Laid out from ' + titleText() + '.' : 'Nothing could be laid out from that.');
  $('#backToSample').hidden = S.sample;
  $$('#jobs input').forEach((r) => { r.checked = r.value === S.job; });
  const stack = $('#stack');
  const front = $('#heroFront'); const back = $('#heroBack');
  if (!plan) {
    // nothing usable: an empty sheet waiting for pages, not a picture of the last job
    stack.classList.add('single'); stack.classList.remove('is-booklet');
    $('#turnOver').hidden = true;
    setHeroFace('front');
    const cssW = Math.min(($('#bed').clientWidth || 600) - 30, 560);
    stack.style.width = Math.round(cssW) + 'px'; stack.style.aspectRatio = '1.414';
    $('#bedFoot').style.width = Math.round(cssW) + 'px';
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    front.width = Math.round(cssW * dpr); front.height = Math.round((cssW / 1.414) * dpr);
    const ctx = front.getContext('2d');
    ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, front.width, front.height);
    ctx.strokeStyle = '#df0079'; ctx.lineWidth = 2 * dpr; ctx.setLineDash([8 * dpr, 6 * dpr]);
    ctx.strokeRect(24 * dpr, 24 * dpr, front.width - 48 * dpr, front.height - 48 * dpr);
    ctx.fillStyle = '#b00060'; ctx.font = '700 ' + Math.round(20 * dpr) + "px 'Schibsted Grotesk', sans-serif"; ctx.textAlign = 'center';
    ctx.fillText('Drop a PDF or photos on this sheet', front.width / 2, front.height / 2);
    front.setAttribute('aria-label', 'An empty sheet: choose or drop a PDF to lay it out');
    $('#sheetCap').textContent = '';
    return;
  }
  const hasBack = plan.duplex && plan.sides[1] && plan.sides[1].sheet === 1 && plan.sides[1].face === 'back' && plan.job !== 'poster';
  $('#turnOver').hidden = !hasBack;
  if (!hasBack && S.heroFace === 'back') setHeroFace('front');
  const sheets = plan.job === 'poster' ? 1 : plan.counts.paperSheets;
  stack.classList.toggle('is-booklet', plan.job === 'booklet');
  stack.classList.toggle('single', sheets <= 1);
  stack.classList.toggle('pair', sheets === 2);
  // size the stack so a tall sheet still fits on the first screen
  const bedW = $('#bed').clientWidth || 600;
  const maxH = Math.max(300, Math.min(window.innerHeight * 0.68, 590));
  let ratio = plan.sheet.w / plan.sheet.h;
  let cssW;
  if (plan.job === 'poster') ratio = plan.counts.widthMm / plan.counts.heightMm;
  cssW = Math.min(bedW - 30, maxH * ratio);
  stack.style.width = Math.round(cssW) + 'px';
  $('#bedFoot').style.width = Math.round(cssW) + 'px';
  stack.style.aspectRatio = ratio.toFixed(4);
  $('#sheetCap').textContent = sheetCaption(plan);
  if (plan.job === 'poster') {
    stack.classList.add('single');
    await drawPosterAssembled(front, plan, cssW);
  } else {
    await drawSide(front, plan, plan.sides[0], cssW, { token });
    if (hasBack) await drawSide(back, plan, plan.sides[1], cssW, { token });
  }
  front.setAttribute('aria-label', plan.job === 'poster' ? 'The poster on ' + plan.counts.tiles + ' sheets, laid out together' : plan.sides[0].title + ' of the print file');
  back.setAttribute('aria-label', hasBack ? plan.sides[1].title : 'No back');
  if (!heroArrived) {
    heroArrived = true;
    if (!reduceMotion) { $$('#stack .sheet').forEach((s) => s.classList.add('arrive')); $('#foldLine').classList.add('draw'); }
  }
}

function setHeroFace(face) {
  S.heroFace = face;
  $('#turner').classList.toggle('over', face === 'back');
  $('#turnOver').setAttribute('aria-pressed', face === 'back' ? 'true' : 'false');
  $('#turnOver').textContent = face === 'back' ? 'Turn it back to the front' : 'Turn the sheet over';
  $('#sheetCap').textContent = sheetCaption(S.plan);
}

// ---------------------------------------------------------------- samples and your own files
function samplesData() {
  if (!samplesData.cache) samplesData.cache = JSON.parse($('#samples').textContent);
  return samplesData.cache;
}

async function loadSample(job) {
  const cfg = samplesData().start[job];
  status('');
  let rec = S.sampleCache[job];
  if (!rec) {
    rec = await readAny(cfg.name, b64decode(cfg.data));
    rec.isSample = true;
    S.sampleCache[job] = rec;
    queueFacts(rec);
  }
  S.sample = true;
  S.job = job;
  S.files = [rec];
  S.rejected = [];
  S.order = null; S.turns = {}; S.leftOut = [];
  S.settings[job] = Object.assign({}, M.DEFAULTS[job], SAMPLE_SETTINGS[job] || {});
  refresh(false);
}

async function setJob(job) {
  if (M.JOBS.indexOf(job) < 0) return;
  if (S.sample) { await loadSample(job); return; }
  S.job = job;
  refresh(false);
}

async function addFiles(list) {
  const files = Array.from(list || []);
  if (!files.length) return;
  const jobFiles = files.filter((f) => /\.json$/i.test(f.name));
  const docs = files.filter((f) => !/\.json$/i.test(f.name));
  for (const f of jobFiles) await openJobFile(f);
  if (!docs.length) return;
  if (S.sample) {
    S.files = []; S.rejected = []; S.order = null; S.turns = {}; S.leftOut = []; S.sample = false;
    if (!S.pendingJob) S.settings[S.job] = Object.assign({}, M.DEFAULTS[S.job]);
  }
  let added = 0;
  for (let i = 0; i < docs.length; i += 1) {
    const f = docs[i];
    status('Reading ' + f.name + (docs.length > 1 ? ' (' + (i + 1) + ' of ' + docs.length + ')' : '') + '...');
    await nextFrame();
    let bytes;
    try { bytes = new Uint8Array(await f.arrayBuffer()); } catch (e) { S.rejected.push({ name: f.name, size: f.size, why: 'This file could not be read from your device.' }); continue; }
    let rec;
    try { rec = await readAny(f.name, bytes); } catch (e) { rec = { rejected: true, name: f.name, size: bytes.length, why: 'Something in this file stopped it being read (' + (e && e.message ? e.message : 'unknown problem') + ').' }; }
    if (rec.rejected) { S.rejected.push(rec); continue; }
    S.files.push(rec);
    queueFacts(rec);
    added += 1;
  }
  // a job file opened first: use its page order once the same files are here
  const pj = S.pendingJob;
  if (pj && pj.files.length === S.files.length && pj.files.every((f, i) => f.name === S.files[i].name && f.pages === S.files[i].pages.length)) {
    S.order = pj.order; S.turns = pj.turns || {}; S.leftOut = pj.leftOut || [];
    S.pendingJob = null;
  }
  const pages = S.files.reduce((n, r) => n + r.pages.length, 0);
  status(added ? 'Laid out ' + M.plural(pages, 'page') + ' from ' + titleText() + '.' : 'None of those files could be used: see why under The pages.', !added);
  if (!S.files.length) { S.plan = null; }
  refresh(false);
  if (!added) $('#pages').scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth' });
}

async function loadAwkward(name) {
  const item = samplesData().awkward.find((a) => a.name === name);
  if (!item) return;
  S.files = []; S.rejected = []; S.order = null; S.turns = {}; S.leftOut = []; S.sample = false;
  S.settings[S.job] = Object.assign({}, M.DEFAULTS[S.job]);
  const bytes = b64decode(item.data);
  const rec = await readAny(item.name, bytes);
  if (rec.rejected) S.rejected.push(rec); else { S.files.push(rec); queueFacts(rec); }
  status(rec.rejected ? item.name + ' could not be used: the reason is under The pages.' : 'Laid out ' + item.name + '. What it found is under The pages.', !!rec.rejected);
  refresh(false);
}

// ---------------------------------------------------------------- the inky thumbprint
function drawThumbprint() {
  const g = $('#thumbLines');
  if (!g) return;
  let seed = 7;
  const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
  for (let i = 0; i < 13; i += 1) {
    const rx = 5 + i * 3.9; const ry = rx * 1.22;
    const start = rnd() * Math.PI * 2;
    const span = Math.PI * (1.35 + rnd() * 0.6);
    let d = '';
    for (let s = 0; s <= 40; s += 1) {
      const a = start + (span * s) / 40;
      const wob = 1 + 0.05 * Math.sin(a * 3 + i) + (rnd() - 0.5) * 0.03;
      const x = 60 + Math.cos(a) * rx * wob; const y = 74 + Math.sin(a) * ry * wob - i * 0.6;
      d += (s ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1);
    }
    g.appendChild(svgEl('path', { d }));
  }
}
