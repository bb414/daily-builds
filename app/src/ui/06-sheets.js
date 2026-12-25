// ---------------------------------------------------------------- The sheets: settings and proofs
const PAPER_CHOICES = () => M.PAPER_ORDER.map((k) => [k, M.PAPER[k].label]);

// Each setting: [key, kind, label, help, choices]. Kinds: seg, select, check, mm, number.
const FORMS = {
  booklet: {
    main: [
      ['paper', 'select', 'Paper in the printer', 'The booklet is half this size once folded.', PAPER_CHOICES],
      ['blanks', 'select', 'Blank pages, if needed, go', 'A booklet needs a multiple of four pages.', () => [['auto', 'where it looks best'], ['before-back', 'before the back cover'], ['end', 'at the very end'], ['after-cover', 'inside the front cover']]],
      ['rtl', 'seg', 'Opens from the', null, () => [[false, 'left'], [true, 'right']]],
    ],
    more: [
      ['section', 'select', 'Sections', 'Thick booklets fold better in sections of a few sheets, stacked and bound along the spine.', () => [[0, 'one fold, all sheets'], [4, '4 sheets each'], [5, '5 sheets each'], [6, '6 sheets each'], [8, '8 sheets each'], [10, '10 sheets each']]],
      ['cover', 'seg', 'The cover sheet', 'Separate saves it as its own file, to print on card.', () => [['same', 'with the rest'], ['separate', 'separate']]],
      ['turn', 'select', 'Landscape pages', null, () => [['auto', 'turn to fill the space'], ['never', 'keep upright, smaller']]],
      ['edge', 'mm', "Printer's blank edge", 'Home printers leave 3 to 5 mm unprinted. Pages are kept clear of it.'],
      ['marks', 'check', 'Fold marks at the top and bottom'],
      ['creep', 'check', 'Allow for paper thickness (for trimmed booklets)'],
      ['thickness', 'mm', 'Paper thickness', 'About 0.1 mm for 80 gsm, 0.12 for 100 gsm.'],
      ['longEdgeOnly', 'check', 'My printer only flips on the long edge'],
    ],
  },
  handout: {
    main: [
      ['perSheet', 'seg', 'Pages to a side', null, () => [[2, '2'], [3, '3'], [4, '4'], [6, '6'], [9, '9']]],
      ['lines', 'check', 'Ruled lines beside each page for notes (up to 4 to a side)'],
      ['sides', 'seg', 'Print on', null, () => [['both', 'both sides'], ['one', 'one side']]],
    ],
    more: [
      ['perSheet', 'select', 'Or another number to a side', null, () => M.HANDOUT_COUNTS.map((n) => [n, n + ' to a side'])],
      ['order', 'seg', 'Order', null, () => [['across', 'across, then down'], ['down', 'down, then across']]],
      ['paper', 'select', 'Paper', null, PAPER_CHOICES],
      ['orientation', 'select', 'Sheet', null, () => [['auto', 'whichever way prints them biggest'], ['portrait', 'portrait'], ['landscape', 'landscape']]],
      ['frame', 'check', 'Thin frame round each page'],
      ['numbers', 'check', 'Page numbers under each page'],
      ['header', 'check', 'File name and side number at the top'],
      ['gap', 'mm', 'Space between pages'],
      ['margin', 'mm', 'Margin round the sheet'],
      ['rtl', 'check', 'Right to left'],
    ],
  },
  poster: {
    main: [
      ['size', 'seg', 'Finished size', null, () => [['A3', 'A3'], ['A2', 'A2'], ['A1', 'A1'], ['A0', 'A0']]],
      ['widthMm', 'number', 'Or a width in millimetres', 'Leave at 0 to use the size above.'],
      ['paper', 'select', 'Paper in the printer', null, PAPER_CHOICES],
      ['page', 'pagepick', 'Which page', null],
    ],
    more: [
      ['overlap', 'mm', 'Overlap to glue', 'Each sheet repeats this much of its neighbour, so the joins line up.'],
      ['edge', 'mm', "Printer's blank edge"],
      ['orientation', 'select', 'Sheets', null, () => [['auto', 'whichever way needs fewer'], ['portrait', 'portrait'], ['landscape', 'landscape']]],
      ['marks', 'check', 'Dashed lines to cut along'],
      ['labels', 'check', 'Sheet labels (A1, A2, B1...) in the overlaps'],
      ['key', 'check', 'A key sheet showing where each sheet goes'],
    ],
  },
  cards: {
    main: [
      ['size', 'select', 'Card size', null, () => [['auto', 'the size of your page (or A6)'], ['page', 'exactly the size of your page']].concat(Object.keys(M.CARD_SIZES).map((k) => [k, M.CARD_SIZES[k].label]))],
      ['backs', 'seg', 'Backs', 'Every second page is the back of the card before it.', () => [['auto', 'guess'], ['none', 'no backs'], ['pairs', 'every second page']]],
      ['mode', 'seg', 'Fill the sheet', null, () => [['auto', 'guess'], ['repeat', 'copies of each'], ['sequence', 'each once, in order']], '!numbered'],
      ['copies', 'number', 'Copies', 'Sheets of each card, or how many of each card in order.'],
      ['numbered', 'check', 'Number each card (raffle and event tickets)'],
      ['numberCount', 'number', 'How many tickets', '0 fills whole sheets (Copies says how many).', null, 'numbered'],
      ['numberFrom', 'number', 'First number', null, null, 'numbered'],
      ['numberAt', 'select', 'Where the number goes', null, () => [['bottom-right', 'bottom right'], ['bottom-left', 'bottom left'], ['top-right', 'top right'], ['top-left', 'top left'], ['both-ends', 'both ends (ticket and stub)']], 'numbered'],
      ['cutStack', 'check', 'Cut-and-stack order: each pile comes out in number order', null, null, 'numbered'],
    ],
    more: [
      ['widthMm', 'number', 'Custom width (mm)', 'Set both to use your own size; 0 to use the size above.'],
      ['heightMm', 'number', 'Custom height (mm)'],
      ['paper', 'select', 'Paper', null, PAPER_CHOICES],
      ['gap', 'mm', 'Gap between cards', '0 shares one cut between neighbours; 2 to 4 mm lets you trim each card.'],
      ['marks', 'check', 'Crop marks'],
      ['edge', 'mm', "Printer's blank edge"],
      ['cutStack', 'check', 'Cut-and-stack order (each pile comes out in order)', null, null, '!numbered'],
      ['numberPrefix', 'text', 'Before the number', 'For example "No. " or "Raffle ".', null, 'numbered'],
      ['numberDigits', 'select', 'Digits', null, () => [[0, 'as it comes (7)'], [2, 'two (07)'], [3, 'three (007)'], [4, 'four (0007)']], 'numbered'],
      ['numberSize', 'number', 'Number size (pt)', null, null, 'numbered'],
      ['numberPanel', 'check', 'White panel behind the number', null, null, 'numbered'],
    ],
  },
};
const PAGE_OPTIONS = [
  ['split', 'select', 'Pages saved as spreads', 'Some programs save two pages side by side as one.', () => [['auto', 'split them if it looks that way'], ['yes', 'always split wide pages'], ['no', 'keep them whole']]],
  ['useTrim', 'check', "Print at the designer's trim size (files with bleed)"],
  ['dropBlank', 'check', 'Leave out blank pages'],
];

let formJob = null;
let formKey = '';
function renderSettings(soft) {
  const key = S.job + '|' + S.pages.filter((p) => p.kind !== 'blank').length;
  if (soft && formJob === S.job && formKey === key) { syncSettings(); return; }
  formJob = S.job; formKey = key;
  const form = $('#settings');
  const openMore = !!form.querySelector('details[open]');
  form.textContent = '';
  const spec = FORMS[S.job];
  form.appendChild(recipeControl());
  spec.main.forEach((f) => form.appendChild(control(S.job, f, false)));
  const det = el('details', null, [el('summary', { text: 'More settings' })]);
  if (openMore) det.open = true;
  spec.more.forEach((f) => det.appendChild(control(S.job, f, true)));
  det.appendChild(el('p', { class: 'help', style: 'margin-top:14px;font-weight:700;color:#0f1317', text: 'Reading the pages' }));
  PAGE_OPTIONS.forEach((f) => det.appendChild(control('pages', f, true)));
  det.appendChild(el('button', { type: 'button', class: 'quiet', style: 'margin-top:14px', text: 'Back to the usual settings', onclick: () => {
    S.settings[S.job] = Object.assign({}, M.DEFAULTS[S.job]);
    S.pageOptions = { split: 'auto', useTrim: true, dropBlank: false };
    formJob = null; refresh(false); status('Settings put back to the usual ones.');
  } }));
  form.appendChild(det);
  syncSettings();
}

// ---- recipes: built-in starting points and settings kept on this device
S.recipe = {};
function ownRecipes() {
  const list = store.get('recipes');
  return Array.isArray(list) ? list.map((r) => M.cleanOwnRecipe(r)).filter(Boolean) : [];
}
function recipeControl() {
  const job = S.job;
  const id = 'set-recipe';
  const sel = el('select', { id, 'aria-describedby': id + '-help' });
  sel.appendChild(el('option', { value: '', text: 'the settings below' }));
  const built = el('optgroup', { label: 'Recipes' });
  M.recipesFor(job).forEach((r) => built.appendChild(el('option', { value: 'r:' + r.id, text: r.name })));
  sel.appendChild(built);
  const own = ownRecipes().map((r, i) => ({ r, i })).filter((x) => x.r.job === job);
  if (own.length) {
    const mine = el('optgroup', { label: 'Kept on this device' });
    own.forEach(({ r, i }) => mine.appendChild(el('option', { value: 'o:' + i, text: r.name })));
    sel.appendChild(mine);
  }
  sel.value = S.recipe[job] || '';
  if (sel.value !== (S.recipe[job] || '')) sel.value = '';
  sel.addEventListener('change', () => {
    const v = sel.value;
    S.recipe[job] = v;
    if (v.startsWith('r:')) {
      const r = M.applyRecipe(v.slice(2));
      S.settings[job] = r.settings;
      status('Recipe: ' + r.name + '. Change anything below to suit.');
    } else if (v.startsWith('o:')) {
      const r = ownRecipes()[Number(v.slice(2))];
      if (r) { S.settings[job] = Object.assign({}, r.settings); status('Your recipe "' + r.name + '" is in use.'); }
    }
    formJob = null; S.made = null;
    refresh(false);
  });
  const keepName = el('input', { type: 'text', id: 'keep-name', maxlength: '60', placeholder: 'for example: Match programme', style: 'flex:1;min-width:0;border:1.5px solid #0f1317;padding:8px 10px;min-height:42px;font-size:15px' });
  const keepRow = el('div', { class: 'keep-row', hidden: true, style: 'display:flex;gap:6px;flex-wrap:wrap' }, [el('label', { class: 'lbl', for: 'keep-name', text: 'Name for these settings', style: 'flex-basis:100%' }), keepName, el('button', { type: 'button', class: 'quiet', text: 'Keep', onclick: () => {
    const name = keepName.value.replace(/\s+/g, ' ').trim();
    if (!name) { keepName.focus(); return; }
    const list = (store.get('recipes') || []).filter((r) => !(r && r.name === name && r.job === job));
    list.push({ name, job, settings: S.settings[job] });
    if (store.set('recipes', list.slice(-30))) {
      S.recipe[job] = 'o:' + (ownRecipes().length - 1);
      status('Kept as "' + name + '". It is in the recipe list on this device.');
    } else status('This browser will not keep settings here (it may be private browsing, or inside a frame). Save the job instead.', true);
    formJob = null; refresh(true);
  } })]);
  keepName.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); keepRow.querySelector('button').click(); } });
  const isOwn = (S.recipe[job] || '').startsWith('o:');
  const tools = el('div', { class: 'recipe-tools' }, [
    el('button', { type: 'button', class: 'link', text: 'Keep these settings as a recipe', onclick: () => { keepRow.hidden = false; keepName.focus(); } }),
    isOwn ? el('button', { type: 'button', class: 'link', text: 'Forget this recipe', onclick: () => {
      const target = ownRecipes()[Number(S.recipe[job].slice(2))];
      store.set('recipes', (store.get('recipes') || []).filter((r) => !(r && target && r.name === target.name && r.job === target.job)));
      S.recipe[job] = ''; formJob = null; refresh(true); status('Recipe forgotten.');
    } }) : null,
  ]);
  return el('div', { class: 'field recipe' }, [
    el('label', { class: 'lbl', for: id, text: 'Start from' }), sel,
    el('span', { class: 'help', id: id + '-help', text: 'Recipes set everything below for a common job; you can still change any of it.' }),
    tools, keepRow,
  ]);
}

function settingValue(scope, key) { return scope === 'pages' ? S.pageOptions[key] : S.settings[scope][key]; }
function setSetting(scope, key, value) {
  if (scope === 'pages') S.pageOptions[key] = value; else S.settings[scope][key] = value;
  if (key === 'numbered') formJob = null;
  if (scope !== 'pages' && S.recipe[S.job]) { S.recipe[S.job] = ''; const r = $('#set-recipe'); if (r) r.value = ''; }
  S.made = null;
  scheduleRefresh(false);
}

function control(scope, f, more) {
  const [key, kind, label, help, choicesFn, when] = f;
  // fields that only matter once another is ticked stay out of the way until then
  if (when && (when[0] === '!' ? settingValue(scope, when.slice(1)) : !settingValue(scope, when))) return el('div', { hidden: true });
  const id = 'set-' + scope + '-' + key + (more ? '-more' : '');
  const wrap = el('div', { class: 'field', 'data-key': key, 'data-scope': scope });
  const value = settingValue(scope, key);
  const helpEl = help ? el('span', { class: 'help', id: id + '-help', text: help }) : null;
  if (kind === 'check') {
    const input = el('input', { type: 'checkbox', id, 'data-k': key, 'data-scope': scope });
    input.checked = !!value;
    input.addEventListener('change', () => setSetting(scope, key, input.checked));
    const lab = el('label', { class: 'check', for: id }, [input, el('span', { text: label })]);
    return help ? el('div', { class: 'field', 'data-scope': scope }, [lab, helpEl]) : lab;
  }
  if (kind === 'seg') {
    const choices = choicesFn();
    // long choices stack, so none of them wraps on its own
    const long = choices.length > 2 && choices.reduce((n, c) => n + String(c[1]).length, 0) > 24;
    const group = el('div', { class: 'seg' + (long ? ' upright' : ''), role: 'radiogroup', 'aria-labelledby': id + '-l' });
    choices.forEach(([v, text]) => {
      const input = el('input', { type: 'radio', name: id, value: String(v), 'data-k': key });
      input.checked = String(value) === String(v);
      input.addEventListener('change', () => { if (input.checked) setSetting(scope, key, typeof v === 'number' ? Number(v) : (typeof v === 'boolean' ? v : v)); });
      group.appendChild(el('label', null, [input, text]));
    });
    wrap.appendChild(el('span', { class: 'lbl', id: id + '-l', text: label }));
    wrap.appendChild(group);
    if (helpEl) wrap.appendChild(helpEl);
    return wrap;
  }
  if (kind === 'select' || kind === 'pagepick') {
    let choices = kind === 'pagepick'
      ? S.pages.map((p, i) => [i, 'page ' + (i + 1) + (p.kind === 'blank' ? ' (blank)' : '')]).filter((c, i) => S.pages[i].kind !== 'blank')
      : choicesFn();
    if (kind === 'pagepick' && choices.length < 2) return el('div', { hidden: true });
    const sel = el('select', { id, 'data-k': key, 'aria-describedby': help ? id + '-help' : null });
    choices.forEach(([v, text]) => {
      const o = el('option', { value: String(v), text });
      if (String(value) === String(v)) o.selected = true;
      sel.appendChild(o);
    });
    sel.addEventListener('change', () => {
      const raw = sel.value;
      const v = choices.find((c) => String(c[0]) === raw)[0];
      setSetting(scope, key, v);
    });
    wrap.appendChild(el('label', { class: 'lbl', for: id, text: label }));
    wrap.appendChild(sel);
    if (helpEl) wrap.appendChild(helpEl);
    return wrap;
  }
  if (kind === 'text') {
    const input = el('input', { type: 'text', id, 'data-k': key, maxlength: '24', autocomplete: 'off', 'aria-describedby': help ? id + '-help' : null, style: 'width:100%;border:1.5px solid #0f1317;padding:8px 10px;min-height:42px;font-size:15px' });
    input.value = String(value);
    input.addEventListener('change', () => setSetting(scope, key, input.value));
    wrap.appendChild(el('label', { class: 'lbl', for: id, text: label }));
    wrap.appendChild(input);
    if (helpEl) wrap.appendChild(helpEl);
    return wrap;
  }
  // numbers and millimetres
  const input = el('input', { type: 'number', id, 'data-k': key, min: '0', step: kind === 'mm' ? (key === 'thickness' ? '0.01' : '0.5') : '1', inputmode: 'decimal', 'aria-describedby': help ? id + '-help' : null });
  input.value = String(value);
  input.addEventListener('change', () => {
    let v = Number(input.value);
    if (!isFinite(v) || v < 0) v = M.DEFAULTS[scope] ? M.DEFAULTS[scope][key] : 0;
    if (key === 'copies') v = Math.max(1, Math.min(500, Math.round(v)));
    if (key === 'numberCount') v = Math.min(5000, Math.round(v));
    if (key === 'numberFrom') v = Math.min(9999999, Math.round(v));
    if (key === 'numberSize') v = Math.max(5, Math.min(40, v || 11));
    if (key === 'widthMm' || key === 'heightMm') v = Math.min(5000, v);
    if (kind === 'mm') v = Math.min(key === 'overlap' ? 60 : 40, v);
    input.value = String(v);
    setSetting(scope, key, v);
  });
  wrap.appendChild(el('label', { class: 'lbl', for: id, text: label + (kind === 'mm' ? ' (mm)' : '') }));
  wrap.appendChild(input);
  if (helpEl) wrap.appendChild(helpEl);
  return wrap;
}

// keep the controls showing what the plan actually used (for example after "auto")
function syncSettings() {
  $$('#settings [data-k]').forEach((input) => {
    const field = input.closest('[data-scope]');
    const scope = field ? field.dataset.scope : S.job;
    const v = settingValue(scope === 'pages' ? 'pages' : S.job, input.dataset.k);
    if (input.type === 'checkbox') input.checked = !!v;
    else if (input.type === 'radio') input.checked = String(v) === input.value;
    else if (document.activeElement !== input) input.value = String(v);
  });
}

// ---------------------------------------------------------------- proofs of every sheet
let proofObserver = null;
function renderProofs(token) {
  const plan = S.plan;
  const list = $('#proofList');
  const nest = $('#nest');
  nest.textContent = '';
  list.textContent = '';
  if (!plan) { $('#proofCount').textContent = ''; return; }
  const d = nestDiagram(plan, nest.clientWidth);
  if (d) nest.appendChild(d);
  const bySheet = [];
  plan.sides.forEach((side, i) => {
    const key = side.sheet;
    let g = bySheet.find((x) => x.sheet === key);
    if (!g) { g = { sheet: key, sides: [] }; bySheet.push(g); }
    g.sides.push(i);
  });
  $('#proofCount').textContent = M.plural(bySheet.length, 'sheet') + ', ' + M.plural(plan.sides.length, 'printed side') + (plan.sides.some((sd) => sd.items.some((it) => it.ticket !== undefined)) ? '; circles show ticket numbers' : '');
  $('#sheetsSub').textContent = plan.job === 'poster'
    ? 'The key sheet first, then every sheet of the poster as it comes out of the printer.'
    : 'Every sheet as it comes out of the printer' + (plan.duplex ? ', front and back.' : '.');
  // every proof is drawn in turn, the ones in view first, so the page is complete even unscrolled
  if (proofObserver) proofObserver.disconnect();
  const queue = [];
  let running = false;
  const pump = async () => {
    if (running) return;
    running = true;
    while (queue.length && !token.stale) {
      const job = queue.shift();
      await job();
      await pause(0);
    }
    running = false;
  };
  proofObserver = 'IntersectionObserver' in window ? new IntersectionObserver((entries) => {
    entries.forEach((en) => {
      if (!en.isIntersecting) return;
      const k = queue.indexOf(en.target._job);
      if (k > 0) { queue.splice(k, 1); queue.unshift(en.target._job); }
      proofObserver.unobserve(en.target);
    });
  }) : null;
  bySheet.forEach((g, gi) => {
    const sides = g.sides.map((i) => plan.sides[i]);
    const pair = el('button', { type: 'button', class: 'pair' + (sides.length === 1 ? ' one' : ''), 'aria-label': 'Open ' + (sides[0].title.replace(/, front$/, '')) + ' larger' });
    const canvases = sides.map(() => el('canvas', { 'aria-hidden': 'true', class: 'stale' }));
    canvases.forEach((c) => pair.appendChild(c));
    pair.addEventListener('click', () => openViewer(g.sides[0], pair));
    const cap = el('div', { class: 'cap' }, [
      el('span', { text: sides[0].part === 'key' ? 'key sheet' : (sides[0].part === 'tile' ? 'sheet ' + sides[0].items[0].tile : 'sheet ' + g.sheet) }),
      el('span', { text: sides.length > 1 ? 'front / back' : (plan.duplex ? 'front only' : '') + (sides[0].part === 'cover' ? ' cover' : '') }),
    ]);
    const li = el('li', { class: 'proof' + (!reduceMotion ? ' enter' : ''), style: '--i:' + Math.min(gi, 20) }, [pair, cap]);
    list.appendChild(li);
    const width = () => Math.max(120, (pair.clientWidth || 300) / sides.length - (sides.length > 1 ? 4 : 0));
    const job = async () => {
      for (let k = 0; k < sides.length; k += 1) {
        const ok = await drawSide(canvases[k], plan, sides[k], width(), { nums: $('#showNums').checked, token });
        if (ok) canvases[k].classList.remove('stale');
      }
    };
    li._job = job;
    queue.push(job);
    if (proofObserver) proofObserver.observe(li);
  });
  pump();
}

// ---------------------------------------------------------------- the larger view
let viewerSide = 0;
let viewerReturn = null;
function openViewer(sideIndex, from) {
  viewerSide = sideIndex;
  viewerReturn = from;
  const v = $('#viewer');
  v.hidden = false;
  const inner = $('#viewerIn');
  if (from && !reduceMotion) {
    const r = from.getBoundingClientRect();
    inner.style.setProperty('--ox', (r.left + r.width / 2) + 'px');
    inner.style.setProperty('--oy', (r.top + r.height / 2) + 'px');
    inner.classList.remove('opening'); void inner.offsetWidth; inner.classList.add('opening');
  }
  drawViewer();
  $('#viewerClose').focus();
}
function drawViewer() {
  const plan = S.plan;
  if (!plan) return closeViewer();
  viewerSide = Math.max(0, Math.min(plan.sides.length - 1, viewerSide));
  const side = plan.sides[viewerSide];
  $('#viewerTitle').textContent = side.title + (side.part === 'cover' ? ' (cover)' : '');
  const other = plan.sides.findIndex((s, i) => i !== viewerSide && s.sheet === side.sheet && s.part === side.part);
  $('#viewerFace').hidden = other < 0;
  $('#viewerFace').textContent = side.face === 'front' ? 'Show the back' : 'Show the front';
  const c = $('#viewerCanvas');
  const w = Math.min(1060, $('#viewerIn').clientWidth - 40);
  drawSide(c, plan, side, w, { nums: $('#showNums').checked });
  c.setAttribute('aria-label', side.title + ' of the print file');
}
function stepViewer(dir) {
  const plan = S.plan;
  const side = plan.sides[viewerSide];
  // move sheet by sheet, keeping to the same face where there is one
  let i = viewerSide + dir;
  while (i >= 0 && i < plan.sides.length && plan.sides[i].sheet === side.sheet) i += dir;
  if (i < 0 || i >= plan.sides.length) return;
  const same = plan.sides.findIndex((s) => s.sheet === plan.sides[i].sheet && s.face === side.face);
  viewerSide = same >= 0 ? same : i;
  drawViewer();
}
function closeViewer() {
  $('#viewer').hidden = true;
  if (viewerReturn) viewerReturn.focus();
}
