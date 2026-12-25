// ------------------------------------------------------------------ checks that apply to every job
const JOBS = ['booklet', 'handout', 'poster', 'cards'];
const JOB_NAMES = { booklet: 'Booklet', handout: 'Handouts', poster: 'Poster', cards: 'Cards' };
const DEFAULTS = { booklet: BOOKLET_DEFAULTS, handout: HANDOUT_DEFAULTS, poster: POSTER_DEFAULTS, cards: CARD_DEFAULTS };

function textChecks(pages, plan) {
  const warnings = [];
  let worstBody = null; let worstSmall = null;
  const bodies = {};
  const seen = {};
  plan.sides.forEach((side) => side.items.forEach((it) => {
    if (it.page < 0 || it.key || seen[it.page]) return;
    seen[it.page] = true;
    const f = pages[it.page].facts || {};
    if (f.body > 0) {
      // the usual main text size counts, not one odd page such as a cover
      const e = bodies[f.body] || (bodies[f.body] = { count: 0, printed: Infinity, size: f.body, page: 0, scale: 0 });
      e.count += 1;
      const printed = f.body * it.scale;
      if (printed < e.printed || (printed === e.printed && it.page + 1 < e.page)) { e.printed = printed; e.page = it.page + 1; e.scale = it.scale; }
    }
    if (f.smallest > 0) {
      const printed = f.smallest * it.scale;
      if (!worstSmall || printed < worstSmall.printed) worstSmall = { printed, size: f.smallest, page: it.page + 1, scale: it.scale };
    }
  }));
  Object.keys(bodies).forEach((k) => {
    const e = bodies[k];
    if (!worstBody || e.count > worstBody.count || (e.count === worstBody.count && e.size < worstBody.size)) worstBody = e;
  });
  const fixHint = plan.job === 'handout'
    ? ' Fewer pages to a side, or A3 paper, would make it bigger.'
    : (plan.job === 'booklet' ? ' A3 paper makes an A4 booklet with the text at full size.' : '');
  if (worstBody) {
    const p = round(worstBody.printed, 1);
    if (worstBody.printed < 6) {
      warnings.push({ level: 'fix', code: 'text-tiny', pages: [worstBody.page], text: 'The main text (' + round(worstBody.size, 1) + ' pt on page ' + worstBody.page + ') prints at about ' + p + ' pt, too small to read comfortably.' + fixHint });
    } else if (worstBody.printed < 8) {
      warnings.push({ level: 'look', code: 'text-small', pages: [worstBody.page], text: 'The main text (' + round(worstBody.size, 1) + ' pt on page ' + worstBody.page + ') prints at about ' + p + ' pt: readable, but small.' + fixHint });
    } else if (plan.job !== 'poster') {
      warnings.push({ level: 'note', code: 'text-ok', pages: [worstBody.page], text: 'The main text (' + round(worstBody.size, 1) + ' pt) prints at about ' + p + ' pt, a comfortable size to read.' });
    }
  }
  if (worstSmall && worstSmall.printed < 4.5 && (!worstBody || worstSmall.size < worstBody.size - 0.5)) {
    warnings.push({ level: 'look', code: 'text-footnote', pages: [worstSmall.page], text: 'The smallest text (' + round(worstSmall.size, 1) + ' pt on page ' + worstSmall.page + ', such as footnotes or small print) prints at about ' + round(worstSmall.printed, 1) + ' pt and may be hard to read.' });
  }
  return warnings;
}

function blankChecks(pages, plan) {
  if (plan.job === 'poster') return [];
  const blank = [];
  pages.forEach((p, i) => { if (p.kind !== 'blank' && p.facts && p.facts.blank) blank.push(i + 1); });
  if (!blank.length) return [];
  return [{ level: 'look', code: 'blank-page', pages: blank, text: (blank.length === 1 ? 'Page ' + blank[0] + ' looks blank.' : 'Pages ' + listNums(blank) + ' look blank.') +
    ' If that is on purpose, leave ' + (blank.length === 1 ? 'it' : 'them') + '; if not, take ' + (blank.length === 1 ? 'it' : 'them') + ' out in the page strip.' }];
}

// Make the plan for a job and add the checks that apply to every job.
function planJob(job, pages, settings, meta) {
  if (!pages || !pages.length) return null;
  let plan;
  if (job === 'handout') plan = handoutPlan(pages, settings, meta);
  else if (job === 'poster') plan = posterPlan(pages, settings);
  else if (job === 'cards') plan = cardsPlan(pages, settings);
  else plan = bookletPlan(pages, settings);
  plan.warnings = plan.warnings.concat(textChecks(pages, plan), blankChecks(pages, plan));
  const order = { fix: 0, look: 1, note: 2 };
  plan.warnings.sort((a, b) => order[a.level] - order[b.level]);
  plan.counts.paperSheets = new Set(plan.sides.map((s) => s.sheet)).size;
  return plan;
}

// Each file laid out on its own with the same settings (a module's slide decks, a pile of flyers).
function planEach(files, job, settings, pageOptions) {
  const { pages } = pageList(files, pageOptions || {});
  const out = [];
  (files || []).forEach((file, f) => {
    const own = pages.filter((p) => p.file === f);
    if (!own.length) return;
    const plan = planJob(job, own, settings, { title: file.name });
    if (plan) out.push({ file: f, name: file.name, pages: own, plan });
  });
  return out;
}

// Sides in the order they are printed, for the main file or for the parts saved separately.
function outputParts(plan, opts) {
  opts = opts || {};
  const all = plan.sides.map((s, i) => i);
  const parts = [];
  const hasCover = plan.sides.some((s) => s.part === 'cover');
  const groups = hasCover
    ? [{ key: 'cover', label: 'cover', sides: all.filter((i) => plan.sides[i].part === 'cover') }, { key: 'inside', label: 'inside pages', sides: all.filter((i) => plan.sides[i].part !== 'cover') }]
    : [{ key: 'all', label: '', sides: all }];
  groups.forEach((g) => {
    if (opts.manual && plan.duplex) {
      const fronts = g.sides.filter((i) => plan.sides[i].face === 'front');
      let backs = g.sides.filter((i) => plan.sides[i].face === 'back');
      // a front with no back still needs an empty back so the stack stays in step
      const backBySheet = {};
      backs.forEach((i) => { backBySheet[plan.sides[i].sheet] = i; });
      backs = fronts.map((i) => (backBySheet[plan.sides[i].sheet] !== undefined ? backBySheet[plan.sides[i].sheet] : -1));
      if (opts.reverseBacks) backs = backs.slice().reverse();
      parts.push({ key: g.key + '-fronts', label: (g.label ? g.label + ', ' : '') + 'fronts first', sides: fronts, turnBacks: false });
      parts.push({ key: g.key + '-backs', label: (g.label ? g.label + ', ' : '') + 'then the backs', sides: backs, turnBacks: !!opts.turnBacks });
    } else {
      parts.push({ key: g.key, label: g.label, sides: g.sides, turnBacks: false });
    }
  });
  return parts;
}

function manualSteps(plan, opts) {
  opts = opts || {};
  return [
    'Print at actual size (100%): the "fronts" file first, on one side.',
    'Take the printed stack as it comes out, keep it in order, and put it back in the paper tray to print on the other side.' +
      ' The test sheet shows which way up and which way round it goes for your printer.',
    'Print the "backs" file.' + (opts.reverseBacks ? ' Its sheets are in reverse order to suit a printer that stacks pages face up.' : ''),
  ];
}

// A two-sheet test that shows which edge the printer flips on and which way to feed paper back in.
function testSheetPlan(paper, landscape, flip, longEdgeOnly) {
  if (!PAPER[paper]) paper = 'A4';
  const { w: W, h: H } = sheetSize(paper, !!landscape);
  const sides = [];
  const arrow = (cx, top, c) => [
    line(cx, top, cx, top - 70, { w: 3, c }), line(cx, top, cx - 18, top - 22, { w: 3, c }), line(cx, top, cx + 18, top - 22, { w: 3, c }),
  ];
  for (let sheet = 1; sheet <= 2; sheet += 1) {
    ['front', 'back'].forEach((face) => {
      const marks = [];
      const c = face === 'front' ? 'k' : 'm';
      marks.push(text(W / 2, H / 2 + 10, 72, sheet + ' ' + face.toUpperCase(), { a: 'center', c, b: true }));
      marks.push(text(W / 2, H / 2 - 30, 12, face === 'front' ? 'The arrows point to the top of the sheet.' : 'If these arrows point the same way as the front, the flip setting is right.', { a: 'center', c: 'g' }));
      arrow(W / 2, H - 40, c).forEach((m) => marks.push(m));
      marks.push(text(W / 2, H - 130, 11, 'this edge is the top', { a: 'center', c: 'g' }));
      marks.push(text(40, 40, 9, 'Fold here test sheet, ' + PAPER[paper || 'A4'].label + (landscape ? ' landscape' : ' portrait') + (flip ? ', flip on the ' + flip + ' edge' : ''), { c: 'g' }));
      marks.push(rect(20, 20, W - 40, H - 40, { c: 'g', w: 0.5 }));
      let side = { sheet, section: 1, face, part: 'test', items: [], marks, title: 'Test sheet ' + sheet + ', ' + face };
      if (face === 'back' && longEdgeOnly) side = halfTurnSide(side, W, H);
      sides.push(side);
    });
  }
  return { job: 'test', settings: {}, sheet: { w: round(W, 2), h: round(H, 2), paper: paper || 'A4', landscape: !!landscape }, flip, duplex: true, sides, decisions: [], warnings: [], steps: [], counts: { sheets: 2 }, headline: 'Test sheet' };
}

// ------------------------------------------------------------------ saving and reopening a job
function jobFile(job, settingsByJob, pages, files, extra) {
  return {
    app: 'Fold here', kind: 'print job', version: 1, job,
    settings: settingsByJob,
    files: (files || []).map((f) => ({ name: f.name, pages: f.pages ? f.pages.length : 0, bytes: f.bytes || 0 })),
    order: pages ? pages.map((p) => p.id) : null,
    turns: (extra && extra.turns) || {},
    pageOptions: (extra && extra.pageOptions) || {},
    printing: (extra && extra.printing) || {},
  };
}

function readJobFile(obj) {
  const problems = [];
  if (!obj || typeof obj !== 'object') return { ok: false, problems: ['This is not a Fold here job file.'] };
  if (obj.app !== 'Fold here' || obj.kind !== 'print job') return { ok: false, problems: ['This file was not saved by Fold here.'] };
  if (obj.version > 1) problems.push('This job was saved by a newer version; anything it does not know is left at the usual setting.');
  const job = JOBS.indexOf(obj.job) >= 0 ? obj.job : 'booklet';
  if (job !== obj.job) problems.push('The job type "' + obj.job + '" is unknown, so it opens as a booklet.');
  const settings = {};
  JOBS.forEach((j) => {
    const given = (obj.settings && obj.settings[j]) || {};
    const clean = {};
    Object.keys(DEFAULTS[j]).forEach((k) => {
      if (given[k] === undefined) return;
      if (k === 'numberAt' && NUMBER_PLACES.indexOf(given[k]) < 0) problems.push('The number position "' + given[k] + '" was not understood, so numbers go at the bottom right.');
      else if (k === 'paper' && !PAPER[given[k]]) problems.push('The paper size "' + given[k] + '" is not one Fold here knows, so ' + JOB_NAMES[j].toLowerCase() + ' use A4.');
      else if (typeof given[k] === typeof DEFAULTS[j][k]) clean[k] = given[k];
      else problems.push('The setting "' + k + '" for ' + JOB_NAMES[j].toLowerCase() + ' was not understood and is left as usual.');
    });
    settings[j] = Object.assign({}, DEFAULTS[j], clean);
  });
  return { ok: true, job, settings, files: obj.files || [], order: Array.isArray(obj.order) ? obj.order : null, turns: obj.turns || {}, pageOptions: obj.pageOptions || {}, printing: obj.printing || {}, problems };
}

// A sensible file name for the result: "programme-booklet-A4.pdf".
function outputName(base, plan, suffix) {
  const stem = String(base || 'pages').replace(/\.[a-z0-9]{1,5}$/i, '').replace(/[^A-Za-z0-9 ._-]+/g, ' ').trim().replace(/\s+/g, '-').slice(0, 60) || 'pages';
  const what = { booklet: 'booklet', handout: plan && plan.counts ? plan.counts.perSide + '-up' : 'handout', poster: 'poster', cards: 'cards', test: 'test-sheet' }[plan ? plan.job : 'booklet'];
  return stem + '-' + what + '-' + (plan ? plan.sheet.paper : 'A4') + (suffix ? '-' + suffix : '') + '.pdf';
}
