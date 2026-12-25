// ---------------------------------------------------------------- To the printer
const STEP_ART = {
  scale: '<svg viewBox="0 0 64 44"><rect class="fillp" x="12" y="6" width="26" height="34"/><rect x="18" y="12" width="40" height="28" style="stroke-dasharray:2 2"/><path d="M8 10l6-4 0 8"/></svg>',
  paper: '<svg viewBox="0 0 64 44"><path class="fillp" d="M8 12h40v26H8z"/><path d="M14 6h40v26"/></svg>',
  duplex: '<svg viewBox="0 0 64 44"><rect class="fillp" x="6" y="8" width="24" height="30"/><rect class="fillp" x="36" y="8" width="24" height="30"/><path class="mg" d="M18 4c8-4 22-4 30 0"/><path d="M45 2l3 2-3 3"/></svg>',
  fold: '<svg viewBox="0 0 64 44"><path class="fillp" d="M6 8l26 8v24L6 32z"/><path class="fillp" d="M58 8l-26 8v24l26-8z"/><path class="mg" d="M32 4v38"/></svg>',
  staple: '<svg viewBox="0 0 64 44"><path class="fillp" d="M14 4h36v36H14z"/><path class="mg" d="M14 4v36"/><path d="M10 13h8M10 31h8" style="stroke-width:2.6"/></svg>',
  cut: '<svg viewBox="0 0 64 44"><path class="fillp" d="M6 6h52v32H6z"/><path class="mg" d="M32 2v40M2 22h60"/></svg>',
  tape: '<svg viewBox="0 0 64 44"><path class="fillp" d="M4 8h32v30H4z"/><path class="fillp" d="M28 6h32v30H28z"/><path class="mg" d="M28 6v30"/></svg>',
  punch: '<svg viewBox="0 0 64 44"><path class="fillp" d="M16 4h32v36H16z"/><circle cx="22" cy="10" r="2.5"/></svg>',
  stack: '<svg viewBox="0 0 64 44"><path class="fillp" d="M10 14h36v26H10z"/><path d="M14 10h36v26M18 6h36v26"/></svg>',
};
function artFor(text) {
  const t = text.toLowerCase();
  if (/actual size|100%/.test(t)) return STEP_ART.scale;
  if (/^paper/.test(t)) return STEP_ART.paper;
  if (/both sides|one side|fronts|backs/.test(t)) return STEP_ART.duplex;
  if (/staple|bind|clip|sew/.test(t)) return STEP_ART.staple;
  if (/fold/.test(t)) return STEP_ART.fold;
  if (/cut|trim/.test(t)) return STEP_ART.cut;
  if (/tape|lay the sheets|key sheet/.test(t)) return STEP_ART.tape;
  if (/hole|corner/.test(t)) return STEP_ART.punch;
  return STEP_ART.stack;
}

function baseName() { return S.files.length ? S.files[0].name : 'pages'; }

function renderPrinter() {
  const plan = S.plan;
  $('#make').disabled = !plan;
  if (!plan) { $('#outName').textContent = ''; $('#outWhat').textContent = 'Nothing to print yet'; $('#steps').textContent = ''; $('#dialogCard').textContent = ''; return; }
  const manual = S.printing.manual && plan.duplex;
  $('#manualOpts').hidden = !S.printing.manual;
  $('#manual').checked = S.printing.manual;
  $('#manual').closest('label').hidden = !plan.duplex;
  $('#reverseBacks').checked = S.printing.reverseBacks;
  $('#turnBacks').checked = S.printing.turnBacks;
  const parts = M.outputParts(plan, { manual, reverseBacks: S.printing.reverseBacks, turnBacks: S.printing.turnBacks });
  $('#outName').textContent = S.each ? S.each.map((e) => M.outputName(e.name, e.plan)).join('\n')
    : (parts.length > 1 ? parts.map((p) => M.outputName(baseName(), plan, p.key === 'all' ? '' : p.key)).join('\n') : M.outputName(baseName(), plan));
  const sheets = S.each ? S.each.reduce((n, e) => n + e.plan.counts.paperSheets, 0) : plan.counts.paperSheets;
  $('#outWhat').textContent = (S.each ? M.plural(S.each.length, 'print file') + ' in a zip: ' : '') + M.plural(sheets, 'sheet') + ' of ' + M.PAPER[plan.sheet.paper].label + ', ' + (plan.duplex ? (manual ? 'both sides, in two goes' : 'both sides') : 'one side');
  if (!S.made) { $('#made').textContent = ''; $('#stamp').classList.remove('on'); }
  // what to choose in the print dialog
  const card = $('#dialogCard');
  card.textContent = '';
  card.appendChild(el('h3', { text: 'In the print dialog' }));
  const rows = [
    ['Scale', 'Actual size (100%)', 'Not "Fit to page" or "Shrink oversized pages", which would shrink the layout and ' + ({ booklet: 'move the folds.', handout: 'make the pages smaller still.', poster: 'stop the joins meeting.', cards: 'move the cut marks.' }[plan.job] || 'move everything.')],
    ['Paper', M.PAPER[plan.sheet.paper].label, null],
    ['Orientation', plan.sheet.landscape ? 'Landscape, or Auto' : 'Portrait, or Auto', null],
    ['Two-sided', plan.duplex ? (manual ? 'Off: print the fronts, then the backs' : 'On, flip on the ' + plan.flip + ' edge') : 'Off (one side)', plan.duplex && !manual ? (plan.flip === 'short' ? 'Sometimes called "Flip on short edge" or "Short-edge binding".' : 'Sometimes called "Flip on long edge" or "Long-edge binding".') : null],
    ['Pages', 'All', null],
  ];
  const table = el('table', null, [el('tbody', null, rows.map(([k, v, note]) => el('tr', null, [el('th', { scope: 'row', text: k }), el('td', null, [v, note ? el('small', { text: note }) : null])])))]);
  card.appendChild(table);
  const tips = el('details', null, [
    el('summary', { text: 'Where to find these' }),
    el('dl', null, [
      el('dt', { text: 'Chrome or Edge (Windows, Mac or a Chromebook)' }), el('dd', { text: 'Open the file, press Print, then More settings: Scale "Default" is 100%; "Print on both sides" and "Flip on short edge" or "Flip on long edge" are just below it.' }),
      el('dt', { text: 'Adobe Acrobat Reader' }), el('dd', { text: 'Page Sizing: choose "Actual size". Tick "Print on both sides of paper" and pick the edge to flip on.' }),
      el('dt', { text: 'Preview on a Mac' }), el('dd', { text: 'Choose "Scale: 100%" (not "Scale to fit"), and set Two-Sided to "Short-Edge binding" or "Long-Edge binding" in the Layout section.' }),
      el('dt', { text: "Windows printer's own settings" }), el('dd', { text: 'Under Printer properties or Preferences, look for "2-sided" or "Duplex" and choose the short or long edge to match.' }),
    ]),
  ]);
  card.appendChild(tips);
  // after it comes out
  const steps = $('#steps');
  steps.textContent = '';
  const list = (manual ? M.manualSteps(plan, S.printing) : []).concat(plan.steps.filter((t) => !(manual && (/both sides/.test(t) || /actual size/.test(t)))));
  // the flip test only matters for two-sided printing, and the long-edge setting only exists for booklets
  $('.test').hidden = !plan.duplex;
  $('#testHelp').textContent = 'Print this two-sheet test on both sides first. If the arrows on the back point the same way as the front, the setting is right; if not, choose the other edge in the print dialog' +
    (plan.job === 'booklet' ? ', or tick "My printer only flips on the long edge" under More settings.' : '.');
  list.forEach((t) => steps.appendChild(el('li', null, [el('span', { html: artFor(t), 'aria-hidden': 'true' }), el('span', { text: t })])));
}

async function sourcesFor(plan, onStep, pages) {
  const list = pages || S.pages;
  const used = {};
  plan.sides.forEach((s) => s.items.forEach((it) => { if (it.page >= 0) { const p = list[it.page]; (used[p.file] = used[p.file] || new Set()).add(p.index); } }));
  for (const f of Object.keys(used).map(Number)) {
    const rec = S.files[f];
    if (rec.kind === 'raster') await rasterPages(rec, Array.from(used[f]), onStep);
  }
  return S.files.map((rec) => {
    if (rec.kind === 'pdf') return { kind: 'pdf', doc: rec.doc };
    if (rec.kind === 'raster') return { kind: 'raster', images: rec.rasterImages || {} };
    return { kind: 'image', bytes: rec.bytes, type: rec.type };
  });
}

async function makePrintFile() {
  const plan = S.plan;
  if (!plan) return;
  const btn = $('#make');
  btn.disabled = true;
  const made = $('#made');
  made.textContent = 'Laying out ' + M.plural(plan.sides.length, 'printed side') + '...';
  try {
    const PDFLib = await lib('pdflib');
    await nextFrame();
    const jobs = S.each ? S.each.map((e) => ({ plan: e.plan, pages: e.pages, name: e.name })) : [{ plan, pages: S.pages, name: baseName() }];
    const outputs = [];
    let sidesDone = 0;
    const sidesAll = jobs.reduce((n, j) => n + j.plan.sides.length, 0);
    for (const job of jobs) {
      const sources = await sourcesFor(job.plan, () => { made.textContent = 'Taking pictures of the locked pages...'; }, job.pages);
      const manual = S.printing.manual && job.plan.duplex;
      const parts = M.outputParts(job.plan, { manual, reverseBacks: S.printing.reverseBacks, turnBacks: S.printing.turnBacks });
      for (const part of parts) {
        made.textContent = 'Laying out ' + (jobs.length > 1 ? job.name + ', ' : '') + 'printed sides ' + (sidesDone + 1) + ' to ' + Math.min(sidesAll, sidesDone + part.sides.length) + ' of ' + sidesAll + '...';
        await nextFrame();
        const bytes = await M.writePlan(PDFLib, job.plan, job.pages, sources, { sides: part.sides, turnSides: part.turnBacks, title: job.name + ' (' + M.JOB_NAMES[job.plan.job].toLowerCase() + ')' });
        // open it again to prove it reads and has every page
        const check = await PDFLib.PDFDocument.load(bytes);
        if (check.getPageCount() !== part.sides.length) throw new Error('The print file came out with the wrong number of pages.');
        outputs.push({ name: M.outputName(job.name, job.plan, part.key === 'all' ? '' : part.key), bytes });
        sidesDone += part.sides.length;
      }
    }
    const manual = S.printing.manual && plan.duplex;
    if (outputs.length === 1) download(outputs[0].bytes, outputs[0].name, 'application/pdf');
    else download(M.zipStore(outputs.map((o) => ({ name: o.name, data: o.bytes }))), (S.each ? 'print-files-' + plan.job + '-' + plan.sheet.paper + '.zip' : M.outputName(baseName(), plan).replace(/\.pdf$/, '-to-print.zip')), 'application/zip');
    S.made = outputs;
    const total = outputs.reduce((n, o) => n + o.bytes.length, 0);
    made.textContent = '';
    made.appendChild(el('strong', { text: outputs.length === 1 ? outputs[0].name : outputs.length + ' files in a zip' }));
    made.appendChild(document.createTextNode(' saved (' + fmtBytes(total) + ', checked: ' + (outputs.length === 1 ? 'it opens and has' : 'each opens and between them they have') + ' all ' + M.plural(sidesAll, 'printed side') + '). ' +
      (manual ? 'Print the fronts file first, then follow the steps for the backs.' : 'Open it, check the first sheet, then print with the settings below.')));
    const stamp = $('#stamp');
    stamp.classList.remove('on'); void stamp.offsetWidth; stamp.classList.add('on');
    renderRail();
  } catch (e) {
    made.textContent = 'The print file could not be made: ' + (e && e.message ? e.message : 'unknown problem') + '. Try taking out the file that caused it, or save the job and try the Python companion.';
  } finally {
    btn.disabled = false;
  }
}

async function makeTestSheet() {
  const plan = S.plan;
  const landscape = plan ? plan.sheet.landscape : true;
  const paper = plan ? plan.sheet.paper : 'A4';
  const flip = plan && plan.flip ? plan.flip : 'short';
  const longOnly = plan && plan.job === 'booklet' && plan.settings.longEdgeOnly;
  const t = M.testSheetPlan(paper, landscape, flip, longOnly);
  const PDFLib = await lib('pdflib');
  const bytes = await M.writePlan(PDFLib, t, [], [], { title: 'Two-sided test sheet' });
  download(bytes, 'test-sheet-' + paper + (landscape ? '-landscape' : '-portrait') + '.pdf', 'application/pdf');
  status('Test sheet saved: print it on both sides with the settings shown, then compare the arrows.');
}

function saveJob() {
  const job = M.jobFile(S.job, S.settings, S.pages, S.files.map((r) => ({ name: r.name, pages: r.pages, bytes: r.size })), { turns: S.turns, pageOptions: S.pageOptions, printing: S.printing });
  job.leftOut = S.leftOut;
  const name = M.outputName(baseName(), S.plan).replace(/\.pdf$/, '.foldhere.json');
  download(new Blob([JSON.stringify(job, null, 2)], { type: 'application/json' }), name, 'application/json');
  store.set('last-job', job);
  status('Job saved as ' + name + '. Open it here, or give it to the Python companion with --job.');
}

async function openJobFile(file) {
  let obj;
  try { obj = JSON.parse(await file.text()); } catch (e) { status(file.name + ' is not a job file Fold here can read.', true); return; }
  const r = M.readJobFile(obj);
  if (!r.ok) { status(r.problems[0], true); return; }
  M.JOBS.forEach((j) => { S.settings[j] = r.settings[j]; });
  S.job = r.job;
  S.pageOptions = Object.assign({ split: 'auto', useTrim: true, dropBlank: false }, r.pageOptions);
  S.printing = Object.assign({ manual: false, reverseBacks: false, turnBacks: false }, r.printing);
  const sameFiles = r.files.length === S.files.length && r.files.every((f, i) => S.files[i] && f.name === S.files[i].name && f.pages === S.files[i].pages.length);
  if (sameFiles && !S.sample) { S.order = r.order; S.turns = r.turns; S.leftOut = Array.isArray(obj.leftOut) ? obj.leftOut : []; }
  else S.pendingJob = { files: r.files, order: r.order, turns: r.turns, leftOut: Array.isArray(obj.leftOut) ? obj.leftOut : [] };
  formJob = null;
  refresh(false);
  const note = sameFiles ? 'Job opened, page order and all.' : 'Settings from ' + file.name + ' are in use. Choose ' + (r.files.map((f) => f.name).join(', ') || 'the PDF') + ' to lay it out the same way.';
  status(note + (r.problems.length ? ' ' + r.problems.join(' ') : ''));
}
