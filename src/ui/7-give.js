// The last view: the name, one file or several, the line-by-line check, and the note to go with it.

function paintGive() {
  const { job } = app, box = $('give-body');
  if (!job) return;
  const parts = Plan.nameParts(job.name), asks = new Map();
  for (const p of parts) if (p.field && p.field !== 'date' && p.field !== 'title') { if (p.field === 'name' || p.field === 'initials') { asks.set('firstname', 'First name'); asks.set('surname', 'Surname'); } else asks.set(p.field, p.label); }
  if (job.rules.some((r) => r.kind === 'anonymous') && !asks.has('surname')) asks.set('you', 'Your name, to search for');
  const ok = Boolean(app.result), t = ok ? tally() : null;
  $('give-says').textContent = !ok ? 'Add files first, then everything here fills itself in.' : !t.all ? 'Name it, save it, send it.' : t.broken.length ? `${Core.plural(t.broken.length, 'thing is', 'things are')} not as they asked yet. You can still save it.` : 'Checked against what they asked, line by line.';
  const focus = document.activeElement && box.contains(document.activeElement) && document.activeElement.name ? [document.activeElement.name, document.activeElement.selectionStart] : null;
  const many = job.sections.filter((s) => s.pages.length).length > 1, limit = job.size.limit;
  const how = (v, label, help, off) => `<label class="choice"><input type="radio" name="split" value="${v}" ${job.split === v ? 'checked' : ''} ${off ? 'disabled' : ''}><span><b>${label}</b><small>${help}</small></span></label>`;
  box.innerHTML = `<div class="desk">
    <div class="ready">${app.saved ? savedCard() : `
      <form class="naming" id="give-form" onsubmit="return false">
        ${[...asks].map(([k, label]) => `<div class="pair wide"><label for="f-${k}">${esc(label)}</label><input id="f-${k}" name="field-${k}" type="text" value="${esc(k === 'you' ? app.yourName : job.fields[k] || '')}" autocomplete="off"></div>`).join('')}
        <div class="pair wide"><label for="f-name">File name${parts.some((p) => p.field) ? ', as they want it' : ''}</label><input id="f-name" name="name" type="text" value="${esc(job.name)}" placeholder="Documents" autocomplete="off" spellcheck="false"></div>
        ${many ? `<fieldset><legend>Save as</legend>${how('one', 'One PDF', 'What most people ask for.')}${how('sections', 'A PDF for each document', 'For upload pages with a box for each.')}${how('parts', limit ? `Several PDFs, each under ${Core.size(limit)}` : 'Several PDFs under a limit', limit ? 'Cut between documents, sent one after another.' : 'Set a limit under Size first.', !limit)}</fieldset>` : ''}
      </form>
      ${ok ? `<div class="files-out">${app.result.files.map((f) => `<p><b>${esc(f.name)}</b><span>${Core.plural(f.pages, 'page')}, ${Core.size(f.bytes)}</span></p>`).join('')}</div>
      <button type="button" class="go big" data-do="save">${app.result.files.length > 1 ? `Save ${app.result.files.length} PDFs as a zip` : 'Save the PDF'}</button>` : ''}`}
    </div>
    <div class="against">${ok && app.checks.length ? `<h3>What they asked, and what they get</h3><ul class="checks">${app.checks.map((c) => `<li class="${c.state}"><span class="c-mark">${ICON[c.state]}<span class="sr">${STATE[c.state]}</span></span><div><q>${esc(c.quote)}</q><p>${esc(c.says)}</p></div>${c.state === 'met' || c.view === 'give' || !c.view ? '' : `<button type="button" class="word" data-go="${c.view}">Go there</button>`}</li>`).join('')}</ul>` : ok ? '<p class="quiet">They set no rules, so there is nothing to check it against. Paste their instructions under The ask and each one is checked here.</p>' : ''}</div>
  </div>
  ${ok ? `<div class="also"><div class="note"><h3>A note to go with it</h3><textarea id="note" rows="12" aria-label="Covering note">${esc(theNote())}</textarea><button type="button" class="slip" data-do="copy-note">Copy the note</button><p class="quiet" id="note-own" ${app.ownNote ? '' : 'hidden'}>Your wording is kept when the pack changes, so check any page numbers in it. <button type="button" class="word" data-do="fresh-note">Write it afresh</button></p></div>
    <div class="others"><h3>Other ways out</h3><ul>
      <li><button type="button" class="word" data-do="as-email">An email with it attached</button><span>${app.result.files.length > 1 && job.split === 'parts' ? `${app.result.files.length} drafts, one for each part.` : 'A draft your mail program opens, note and all.'} Email adds about a third to the size, so allow ${Core.size(Math.round(Math.max(...app.result.files.map((f) => f.bytes)) * 1.37))}.</span></li>
      <li><button type="button" class="word" data-do="as-pictures">Pages as pictures</button><span>A zip of JPEGs, one for each page, for places that will not take a PDF.</span></li>
      <li><button type="button" class="word" data-do="as-text">The words as text</button><span>Everything typed in the pack, page by page. Scans have no words to take.</span></li>
      <li><button type="button" class="word" data-do="as-index">A list of what is where</button><span>A spreadsheet (CSV) with each page, its document and the file it came from.</span></li>
      <li><button type="button" class="word" data-do="keep-pack">The whole pack, to finish later</button><span>A zip with your files, every choice and any passwords you typed, so keep it to yourself. Drop it back on this page to carry on.</span></li></ul></div></div>` : ''}`;
  if (focus) { const el = box.querySelector(`[name="${focus[0]}"]`); if (el) { el.focus(); if (focus[1] !== null && el.type === 'text') el.setSelectionRange(focus[1], focus[1]); } }
}
const theNote = () => (app.ownNote || (app.note !== undefined && app.noteFor === app.made) ? app.note : freshNote());
function freshNote() { app.ownNote = false; app.note = Give.note(app.job, app.result, app.result.found); app.noteFor = app.made; return app.note; }

function savedCard() {
  const s = app.saved;
  return `<div class="saved"><svg class="done" viewBox="0 0 64 64" aria-hidden="true"><path d="M10 35 C18 41 23 48 26 53 C32 36 42 20 56 9"/></svg><h3>${s.many ? `${s.many} PDFs saved` : 'Saved'}</h3><p><b>${esc(s.name)}</b> is in your downloads: ${Core.plural(s.pages, 'page')}, ${Core.size(s.bytes)}.</p><p>${s.proof}</p><p>${s.next}</p><div class="hand"><button type="button" class="slip" data-do="unsave">Change something</button>${app.sample ? '<button type="button" class="slip" data-do="own">Start a new pack</button>' : '<button type="button" class="slip" data-do="next">Same request, next person</button>'}</div></div>`;
}

async function saveAll() {
  if (!await upToDate()) return;
  const files = app.finals, many = files.length > 1;
  const proof = await proveWords();
  const total = files.reduce((n, f) => n + f.report.bytes, 0), pages = files.reduce((n, f) => n + f.report.pages, 0);
  let { name } = files[0];
  if (many) { name = `${Plan.fileName(app.job.name, app.job.fields, app.today).name.replace(/\.pdf$/, '')}.zip`; save(name, Zip.make(files.map((f) => ({ name: f.name, bytes: f.bytes }))), 'application/zip'); } else save(name, files[0].bytes);
  const you = tally().you;
  app.saved = { name, many: many ? files.length : 0, bytes: total, pages, proof, next: you.length ? (you[0].short === 'yours to meet' ? `Now send it in time. They said: ${esc(you[0].quote)}.` : `Before you send it: ${esc(you[0].says)}`) : 'Attach it or upload it as it is. The note below is ready to paste.' };
  go('give');
  toast(`${esc(name)} saved.`);
}

// Open the finished file again and make sure no typed word went missing on the way.
async function proveWords() {
  let checked = 0, lost = 0;
  const flat = (s) => s.replace(/\s+/g, '');
  for (let f = 0; f < app.finals.length; f++) {
    const pdf = await finalPdf(f), lay = app.finals[f].report.layout;
    for (let i = 0; i < lay.length; i++) {
      const p = lay[i], src = p.kind === 'page' ? fileOf(p.file).pages[p.index] : null;
      if (!src || !src.words || !src.words.trim()) continue;
      const t = flat((await (await pdf.getPage(i + 1)).getTextContent()).items.map((x) => x.str).join(''));
      checked++;
      if (!t.includes(flat(src.words).slice(0, 4000))) lost++;
    }
  }
  if (!checked) return 'It was opened again after saving and every page is there.';
  return lost ? `It was opened again after saving. The words on ${Core.plural(lost, 'page')} read differently from the original, so look at ${lost === 1 ? 'that page' : 'those pages'} before you send it.` : `It was opened again after saving: all ${pages_(app.finals)} are there, and the words on the ${Core.plural(checked, 'typed page')} match the originals exactly.`;
}
const pages_ = (files) => Core.plural(files.reduce((n, f) => n + f.report.pages, 0), 'page');

async function asPictures() {
  if (!await upToDate()) return;
  const { finals, made } = app, out = [], total = finals.reduce((n, f) => n + f.report.pages, 0);
  for (let f = 0; f < finals.length; f++) for (let i = 0; i < finals[f].report.pages; i++) {
    if (made !== app.made) { toast('The pack changed part way through. Press it again for the new pages.'); return; }
    progress({ step: 'draw', done: out.length, of: total });
    const c = await drawPage(await finalPdf(f), i + 1, { scale: 200 / 72 }), b = await toBlob(c, 'image/jpeg', 0.88);
    out.push({ name: `page ${String(out.length + app.job.marks.numbers.start).padStart(3, '0')}.jpg`, bytes: new Uint8Array(await b.arrayBuffer()) });
  }
  const name = app.result.files[0].name.replace(/\.pdf$/, '');
  save(`${name} pages.zip`, Zip.make(out), 'application/zip');
  toast(`${Core.plural(out.length, 'picture')} saved, 200 dots per inch.`);
}
// Each finished file with its pages and the number its first page carries.
const sets = () => app.finals.map((f) => ({ name: f.name, pages: f.report.layout, start: app.job.marks.numbers.start + (f.from || 0) }));
async function asText() {
  if (!await upToDate()) return;
  const all = sets(), out = all.flatMap(({ name, pages, start }) => [...(all.length > 1 ? [`=== ${name} ===`] : []), ...pages.map((p, i) => { const facts = p.kind === 'page' ? Plan.factsOf(app.job, p) : null; return `--- Page ${start + i} ---\n${facts ? [facts.words, facts.answers].filter(Boolean).join('\n').trim() || '(a scan or photo, so no words to take)' : ''}`; })]);
  save(`${app.result.files[0].name.replace(/\.pdf$/, '')}.txt`, Core.utf8(`${out.join('\n\n')}\n`), 'text/plain');
  toast('The words are saved as a text file.');
}

async function asEmail() {
  if (!await upToDate()) return;
  const files = app.finals, apart = app.job.split === 'parts' && files.length > 1, note = theNote(), title = titleFor(Plan.fileName(app.job.name, app.job.fields, app.today).name);
  const make = (list, subject, body) => Give.email({ subject, body, files: list, boundary: `pack-${Core.quickHash(list[0].bytes)}` });
  if (!apart) save(`${title}.eml`, make(files, title, note), 'message/rfc822');
  else save(`${title} emails.zip`, Zip.make(files.map((f, i) => ({ name: `${i + 1} of ${files.length}.eml`, bytes: make([f], `${title} (${i + 1} of ${files.length})`, i ? `Hello,\n\nPart ${i + 1} of ${files.length} is attached.\n\nKind regards,\n${[app.job.fields.firstname, app.job.fields.surname].filter(Boolean).join(' ')}` : note) }))), 'application/zip');
  toast(apart ? `${files.length} email drafts saved in a zip.` : 'Draft saved. Open it and your mail program fills in the rest.');
}

function giveChanged(el) {
  const { name, value } = el;
  if (name === 'split') { change('', (job) => { job.split = value; }, { quiet: true }); return; }
  if (name === 'field-you') app.yourName = value; else if (name === 'name') { app.job.name = value.replace(/\.pdf$/i, ''); app.typedName = true; } else if (name.startsWith('field-')) app.job.fields[name.slice(6)] = value;
  app.saved = null;
  remember();
  schedule();
}

// Names, numbers and the last few requests are kept in this browser, when it allows that, until told to forget.
function remember() { try { if (!app.sample && !app.forgot) localStorage.setItem('one-pdf-please', JSON.stringify({ ...recall(), fields: app.job.fields, yourName: app.yourName })); } catch (e) { /* private window or frame: fine without */ } }
// The last few requests are kept too, so a form that comes round every month is one click away.
function keepAsk(text) {
  try {
    if (app.sample || app.forgot || text.length < 30 || PRESETS.some((p) => p[1] === text)) return;
    const r = recall(), asks = [text, ...(r.asks || []).filter((a) => a !== text)].slice(0, 5);
    localStorage.setItem('one-pdf-please', JSON.stringify({ ...r, asks }));
  } catch (e) { /* fine without */ }
}
function recall() { try { return JSON.parse(localStorage.getItem('one-pdf-please')) || {}; } catch (e) { return {}; } }
