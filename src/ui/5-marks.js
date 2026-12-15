// The third view: what gets printed on the pages, shown on the real finished page.

const SPOTS = [['top-left', 'top left'], ['top-centre', 'top centre'], ['top-right', 'top right'], ['bottom-left', 'bottom left'], ['bottom-centre', 'bottom centre'], ['bottom-right', 'bottom right']];

function paintMarks() {
  const { job } = app;
  if (!job) return;
  const { marks } = job, total = app.result ? app.result.files.reduce((n, f) => n + f.pages, 0) : 0;
  $('marks-says').textContent = marks.numbers.on ? `Every page is numbered, ${marks.numbers.pos.replace('-', ' ')}. What you see here is the finished file.` : 'No page numbers at the moment. Switch them on and every page shows where it belongs.';
  const spots = (name, value, taken) => `<fieldset class="spots"><legend>Where</legend><div class="mini">${SPOTS.map(([v, label]) => `<label title="${label}"><input type="radio" name="${name}" value="${v}" ${v === value ? 'checked' : ''} ${v === taken ? 'disabled' : ''}><span class="sr">${label}</span><i></i></label>`).join('')}</div></fieldset>`;
  const sw = (key, on, label, help) => `<label class="switch"><input type="checkbox" name="${key}" ${on ? 'checked' : ''}><i></i><span><b>${label}</b>${help ? `<small>${help}</small>` : ''}</span></label>`;
  const named = Plan.tagsOf(job), firsts = [...named.values()], n = marks.numbers.start, last = n + Math.max(0, total - 1), head = app.job.rules.find((r) => r.kind === 'header');
  const focus = document.activeElement && $('marks-form').contains(document.activeElement) ? [document.activeElement.name, document.activeElement.value, document.activeElement.selectionStart] : null;
  $('marks-form').innerHTML = `
    <div class="set">${sw('numbers', marks.numbers.on, 'Page numbers', '')}
      <div class="inner" ${marks.numbers.on ? '' : 'hidden'}>${spots('pos', marks.numbers.pos, marks.header.on ? marks.header.pos : '')}
        <div class="pair"><label for="m-style">Written as</label><select id="m-style" name="style">${[['plain', `${n}`], ['of', `${n} of ${last}`], ['page', `Page ${n}`], ['page-of', `Page ${n} of ${last}`], ['each', marks.labels.on ? `${firsts[0] || 'A'}1, ${firsts[0] || 'A'}2, then ${firsts[1] || 'B'}1` : '1.1, 1.2, then 2.1']].map(([v, t]) => `<option value="${v}" ${marks.numbers.style === v ? 'selected' : ''}>${t}</option>`).join('')}</select></div>
        <div class="pair"><label for="m-start">Starting at</label><input id="m-start" name="start" type="number" min="1" max="9999" value="${n}" inputmode="numeric"></div></div></div>
    <div class="set">${sw('header', marks.header.on, head ? `Your ${esc(head.value)} on every page` : 'A line on every page', head ? 'They asked for this.' : 'A candidate number, a case name, a reference.')}
      <div class="inner" ${marks.header.on ? '' : 'hidden'}><div class="pair wide"><label for="m-header">What it says</label><input id="m-header" name="text" type="text" maxlength="80" value="${esc(marks.header.text)}" autocomplete="off"></div>${spots('hpos', marks.header.pos, marks.numbers.on ? marks.numbers.pos : '')}</div></div>
    <div class="set">${sw('labels', marks.labels.on, 'Label each document', 'Appendix A, Exhibit 1. Printed on a document\'s first page.')}
      <div class="inner" ${marks.labels.on ? '' : 'hidden'}><div class="pair"><label for="m-word">Called</label><select id="m-word" name="word">${['Appendix', 'Exhibit', 'Annex', 'Enclosure', 'Schedule', 'Tab', ''].map((w) => `<option value="${w}" ${marks.labels.word === w ? 'selected' : ''}>${w || 'just the letter'}</option>`).join('')}</select></div>
        <div class="pair"><label for="m-kind">Counted in</label><select id="m-kind" name="kind"><option value="A" ${marks.labels.kind === 'A' ? 'selected' : ''}>letters</option><option value="1" ${marks.labels.kind === '1' ? 'selected' : ''}>numbers</option></select></div>
        <fieldset class="which"><legend>On these documents</legend>${job.sections.filter((s) => s.pages.length).map((s) => { const tag = named.get(s.id); return `<label class="tick"><input type="checkbox" name="labelled" value="${s.id}" ${tag ? 'checked' : ''}><span>${esc(s.title)}${tag ? `<small>${esc(Plan.labelText(marks, tag))}</small>` : ''}</span></label>`; }).join('')}</fieldset></div></div>
    <div class="set"><div class="pair"><label for="m-paper">Paper size</label><select id="m-paper" name="paper"><option value="keep" ${marks.paper === 'keep' ? 'selected' : ''}>Leave pages as they are</option><option value="A4" ${marks.paper === 'A4' ? 'selected' : ''}>Fit everything to A4</option><option value="Letter" ${marks.paper === 'Letter' ? 'selected' : ''}>Fit everything to US Letter</option></select></div></div>
    <div class="set">${sw('contents', marks.contents, 'Contents page', 'Goes first. Each line is a link.')}${sw('titles', marks.titles, 'Title sheet before each document', '')}${sw('bookmarks', marks.bookmarks, 'Bookmarks', 'The list down the side in a PDF reader.')}${recs().some((r) => r.pages.some((p) => p.comments)) ? sw('comments', marks.comments === 'keep', 'Show comments and highlights', 'Notes other people left in the files.') : ''}</div>`;
  if (focus) { const el = [...$('marks-form').elements].find((x) => x.name === focus[0] && (x.type !== 'radio' || x.value === focus[1])); if (el) { el.focus(); if (focus[2] !== null && el.type === 'text') el.setSelectionRange(focus[2], focus[2]); } }
  paintProof();
}

let proofTurn = 0;
async function paintProof() {
  const box = $('proof');
  if (app.view !== 'marks') return;
  if (!app.finals) { box.innerHTML = ''; $('proof-at').textContent = ''; return; }
  const total = app.result.files.reduce((n, f) => n + f.pages, 0), turn = ++proofTurn;
  app.proof = Math.max(0, Math.min(total - 1, app.proof));
  // Two pages side by side where there is room, as they would lie on a table.
  const room = box.clientWidth || 560, tall = Math.max(420, Math.min(820, window.innerHeight - 230)), shape = (n) => { const [f, i] = whichFinal(n); return app.finals[f].report.sizes[i]; };
  const upright = (n) => n < total && shape(n)[1] > shape(n)[0], pair = room > 600 && upright(app.proof) && app.proof + 1 < total, even = pair && upright(app.proof + 1);
  const first = Math.min(even ? (room - 26) / 2 : room, tall * shape(app.proof)[0] / shape(app.proof)[1]);
  app.proofStep = pair ? 2 : 1;
  $('proof-at').textContent = pair ? `${app.proof + 1} and ${app.proof + 2} of ${total}` : `${app.proof + 1} of ${total}`;
  $('proof-back').disabled = app.proof === 0; $('proof-on').disabled = app.proof + app.proofStep >= total;
  const drawn = [];
  for (let n = app.proof; n < app.proof + app.proofStep; n++) {
    const [f, i] = whichFinal(n), [w, h] = shape(n), width = n === app.proof ? first : Math.min(room - first - 26, tall * w / h), c = await drawPage(await finalPdf(f), i + 1, { width });
    if (turn !== proofTurn) return;
    c.style.width = `${width}px`; c.setAttribute('role', 'img'); c.setAttribute('aria-label', `Finished page ${n + 1}`);
    drawn.push(c);
  }
  box.replaceChildren(...drawn);
}

function marksChanged(el) {
  const { name } = el;
  change('', (job) => {
    const m = job.marks;
    if (name === 'numbers') m.numbers.on = el.checked;
    else if (name === 'pos') m.numbers.pos = el.value;
    else if (name === 'style') m.numbers.style = el.value;
    else if (name === 'start') m.numbers.start = Math.max(1, Math.min(9999, Math.round(Number(el.value)) || 1));
    else if (name === 'header') m.header.on = el.checked;
    else if (name === 'text') m.header.text = el.value;
    else if (name === 'hpos') m.header.pos = el.value;
    else if (name === 'labels') { m.labels.on = el.checked; if (el.checked && !m.labels.word) m.labels.word = 'Appendix'; } else if (name === 'word') m.labels.word = el.value;
    else if (name === 'labelled') section(el.value).plain = !el.checked;
    else if (name === 'kind') m.labels.kind = el.value;
    else if (name === 'paper') m.paper = el.value;
    else if (name === 'comments') m.comments = el.checked ? 'keep' : 'drop';
    else m[name] = el.checked;
    if (m.numbers.on && m.header.on && m.numbers.pos === m.header.pos) m.header.pos = m.numbers.pos === 'top-right' ? 'top-left' : 'top-right';
  }, { quiet: true });
}
