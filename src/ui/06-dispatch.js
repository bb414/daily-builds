// ---------------------------------------------------------------- A4: making the files

const KIND = { pdf: 'PDF', docx: 'Word file', pptx: 'PowerPoint deck' };
function docTemplates() { return S.plan ? S.plan.templates.filter((t) => t.kind !== 'email') : []; }
function emailTemplate() { return S.plan ? S.plan.templates.find((t) => t.kind === 'email') : null; }
function pluralLabel(t, n) { const l = t.label; return n === 1 ? l : /s$/i.test(l) ? l : l + 's'; }

function renderA4() {
  const host = $('#dispatch');
  host.replaceChildren();
  if (!S.plan || !S.list || !S.plan.templates.length) { host.append(h('p', `There is nothing to make yet. ${S.list ? 'Add your letter' : 'Add your list'} on sheet A1 first.`)); return; }
  const inc = includedEntries();
  const n = inc.length;
  const docs = docTemplates();
  const perPerson = docs.filter((t) => !(t.kind === 'docx' && t.hasNext));
  const labels = docs.filter((t) => t.kind === 'docx' && t.hasNext);
  const em = emailTemplate();
  const o = S.outputs;
  const opt = (key, title, detail, disabled, extra) => h('label.out-opt', { class: `out-opt${disabled ? ' disabled' : ''}` },
    h('input', { type: 'checkbox', checked: !!o[key] && !disabled, disabled: !!disabled, onchange: (e) => { o[key] = e.target.checked; store('outputs', o); renderA4(); } }),
    h('b', title), h('span', detail), extra || null);
  const fs = h('fieldset.outputs', h('legend', 'What to make'));
  fs.append(opt('perPerson', 'A file for each person', perPerson.length ? `${perPerson.map((t) => `${n} ${pluralLabel(t, n)}`).join(' and ')}, named after each person` : 'No Word, PDF or slide template in this run.', !perPerson.length,
    perPerson.length ? h('div.out-sub', h('label.toggle', h('input', { type: 'radio', name: 'layout', checked: S.settings.layout !== 'by-person', onchange: () => { S.settings.layout = 'by-document'; store('layout', 'by-document'); recompute({ sameOutput: true }); } }), 'a folder for each document'),
      h('label.toggle', h('input', { type: 'radio', name: 'layout', checked: S.settings.layout === 'by-person', onchange: () => { S.settings.layout = 'by-person'; store('layout', 'by-person'); recompute({ sameOutput: true }); } }), 'a folder for each person')) : null));
  fs.append(opt('combined', 'Everyone in one file', docs.length ? docs.map((t) => t.hasNext ? `the ${t.label} sheets` : `one ${KIND[t.kind]} with all ${n} ${pluralLabel(t, n)}`).join(', ') + ', ready to print' : 'No Word, PDF or slide template in this run.', !docs.length));
  const okEmails = inc.filter((e) => e.email && e.email.ok).length;
  const attachNames = em ? attachList(em).map((d) => d.label).concat(S.own.length ? ['own file'] : [], S.shared.length ? [S.shared.map((f) => f.name).join(' and ')] : []) : [];
  fs.append(opt('emails', 'Email drafts', em ? `${plural(okEmails, 'draft')} (.eml)${attachNames.length ? `, each with that person’s ${attachNames.join(' and ')} attached` : ''}${n - okEmails ? `; ${words(n - okEmails)} without a working address ${n - okEmails === 1 ? 'gets' : 'get'} none` : ''}` : 'Add an email template on sheet A1 to make drafts.', !em,
    em ? h('div.out-sub', h('label', { for: 'from-addr' }, 'From (optional)'), h('input#from-addr', { type: 'text', value: S.settings.emailFrom || '', placeholder: 'Society <you@example.org>', style: { minWidth: '16em', minHeight: '36px', padding: '4px 8px', border: '1.5px solid var(--line-soft)', background: 'var(--sheet-deep)', borderRadius: '3px' }, onchange: (e) => { S.settings.emailFrom = e.target.value.trim(); store('emailFrom', S.settings.emailFrom); } })) : null));
  fs.append(opt('log', 'A merge log', 'a spreadsheet of who got what, who was left out and why', false));
  fs.append(opt('tidied', 'The tidied list', 'your list with names and emails tidied, to put back where it came from', false));
  fs.append(opt('project', 'A project file', 'reopen this run next time with the same joins, boxes and choices (it includes your files)', false));
  const patWrap = h('div', { style: { marginTop: '14px' } },
    h('label', { for: 'pattern', style: { fontSize: '14.5px', color: 'var(--ink-2)' } }, 'File names'),
    h('input#pattern', { type: 'text', value: S.settings.pattern, style: { width: '100%', minHeight: '42px', padding: '6px 10px', border: '1.5px solid var(--line-soft)', background: 'var(--sheet-deep)', borderRadius: '3px', marginTop: '4px' },
      oninput: (e) => { S.settings.pattern = e.target.value || '{{Name}} - {{Document}}'; store('pattern', S.settings.pattern); clearTimeout(patWrap._t); patWrap._t = setTimeout(() => { recompute({ skip: ['a1', 'a2', 'a3', 'a4'], sameOutput: true }); updatePatternPreview(); }, 250); } }),
    h('p.pattern-preview#pattern-preview'));
  fs.append(patWrap);
  fs.append(h('div.run-date', h('label', { for: 'run-date' }, 'The date on the letters'), h('input#run-date', { type: 'date', value: S.settings.date, onchange: (e) => { if (e.target.value) { S.settings.date = e.target.value; recompute(); } } }), h('span.place-hint', 'used where a template asks for today’s date')));
  host.append(fs);

  const errors = S.plan.issues.filter((i) => i.level === 'error');
  const kinds = docs.map((t) => pluralLabel(t, n)).concat(em ? ['emails'] : []);
  const what = kinds.length > 1 ? `${kinds.slice(0, -1).join(', ')} and ${kinds[kinds.length - 1]}` : kinds[0];
  const warnPeople = S.plan.counts.peopleWithWarnings;
  const make = h('div.make', { 'aria-labelledby': 'make-title' },
    h('h3#make-title', n ? `${what[0].toUpperCase()}${what.slice(1)} for ${plural(n, 'person', 'people')}` : 'Nobody to make anything for'),
    h('p', errors.length ? errors.map((i) => h('span.alarm', i.text + ' ')) : warnPeople ? `${plural(warnPeople, 'person has', 'people have')} something to check on sheet A3; theirs are still made. Everything goes in one zip.` : 'Nothing flagged. Everything goes in one zip.'),
    errors.length ? [h('button.make-btn', { type: 'button', onclick: goToGap }, errors.some((i) => i.code === 'unmatched') ? `Fill the ${errors.length === 1 ? 'gap' : errors.length + ' gaps'} first` : 'See what is missing'), h('button.btn.quiet#make-btn', { type: 'button', disabled: !n || null, onclick: makeFiles }, 'Make them with the gaps left in')]
      : h('button.make-btn#make-btn', { type: 'button', disabled: !n || null, onclick: makeFiles }, 'Make the files'),
    h('div.progress', { hidden: true, 'aria-hidden': 'true' }, h('i#progress-bar')),
    h('p.place-hint#make-status', { style: { marginTop: '8px' }, role: 'status' }, ''),
    h('div#done'));
  host.append(make);
  updatePatternPreview();
  if (S.made) showDone(S.made);
}

function goToGap() {
  const f = S.plan.issues.find((i) => i.code === 'unmatched' && i.level === 'error');
  const field = f && S.plan.fields.find((x) => x.name === f.field);
  if (field) { S.current = Math.max(0, S.templates.findIndex((t) => field.templates.includes(t.id))); renderA1(); }
  $('#a1').scrollIntoView({ behavior: REDUCED ? 'auto' : 'smooth', block: 'start' });
  const sel = field && $(`#joins [data-key="${CSS.escape(field.key)}"] select`);
  if (sel) sel.focus({ preventScroll: true });
}

function updatePatternPreview() {
  const p = $('#pattern-preview');
  if (!p || !S.plan) return;
  const names = includedEntries().slice(0, 2).map((e) => e.files[0] && e.files[0].name).filter(Boolean);
  p.textContent = names.length ? `For example: ${names.join(', ')}. Use {{Name}}, {{Document}}, {{Number}} or any column.` : '';
}

async function personalPdf(tpl, entry, PDFLib, fontBytes, flatten) {
  const { PDFDocument, rgb, degrees, StandardFonts } = PDFLib;
  const doc = await PDFDocument.load(tpl.bytes, { updateMetadata: false });
  doc.registerFontkit(window.fontkit);
  const cache = {};
  const fontFor = async (name) => {
    name = name || 'archivo';
    if (cache[name]) return cache[name];
    let f;
    if (name === 'helvetica') f = await doc.embedFont(StandardFonts.Helvetica);
    else if (name === 'helvetica-bold') f = await doc.embedFont(StandardFonts.HelveticaBold);
    else if (name.startsWith('custom:')) { const cf = S.fonts.find((x) => 'custom:' + x.name === name); f = await doc.embedFont(cf ? cf.bytes : fontBytes.archivo, { subset: false }); } // cutting down other people's fonts can lose letters
    else f = await doc.embedFont(fontBytes[name] || fontBytes.archivo, { subset: true });
    cache[name] = f;
    return f;
  };
  const pages = doc.getPages();
  const valueOf = M.personValue(S.run, S.plan, entry.person, entry.number);
  for (const b of tpl.boxes || []) {
    const page = pages[b.page || 0];
    if (!page) continue;
    const text = M.boxText(b, valueOf, columnsList());
    if (!text.trim()) continue;
    const metrics = metricsFor(b.font);
    const lay = M.layoutText(text, b, metrics);
    const font = await fontFor(b.font);
    const [r, g, bl] = hexRgb(b.colour);
    const rot = ((page.getRotation().angle % 360) + 360) % 360;
    // what the page shows can start away from the corner of the sheet
    const crop = page.getCropBox();
    const W = crop.width, H = crop.height;
    for (const l of M.placeLines(lay, b, metrics)) {
      // letters the font does not have are left out rather than breaking the file
      const safe = Array.from(l.text).map((ch) => (/\s/.test(ch) ? ' ' : metrics.has(ch.codePointAt(0)) ? ch : '')).join('');
      let x = l.x, y = l.y;
      if (rot === 90) { x = W - l.y; y = l.x; } else if (rot === 180) { x = W - l.x; y = H - l.y; } else if (rot === 270) { x = l.y; y = H - l.x; }
      page.drawText(safe, { x: x + crop.x, y: y + crop.y, size: l.size, font, color: rgb(r, g, bl), rotate: degrees(rot) });
    }
  }
  if (tpl.form && tpl.form.length) {
    const form = doc.getForm();
    const values = M.formValues(S.run, S.plan, tpl, entry);
    for (const name of Object.keys(values)) {
      try {
        const field = form.getField(name);
        const v = values[name];
        if (field instanceof PDFLib.PDFTextField) field.setText(String(v));
        else if (field instanceof PDFLib.PDFCheckBox) { if (v) field.check(); else field.uncheck(); }
        else if (field instanceof PDFLib.PDFDropdown) { if (v && field.getOptions().includes(v)) field.select(v); }
        else if (field instanceof PDFLib.PDFRadioGroup) { if (v && field.getOptions().includes(v)) field.select(v); }
      } catch (e) { /* a field that will not take the value is left as it was */ }
    }
    form.updateFieldAppearances(await fontFor('archivo'));
    if (flatten || tpl.flatten !== false) form.flatten();
  }
  if (S.fonts.some((f) => cache['custom:' + f.name] && f.bytes[0] === 0x4F)) {
    // pdf-lib files a whole .otf font (OTTO) as if it were TrueType; say what
    // it is, so that strict readers and printers accept it
    await doc.flush();
    const { PDFName, PDFDict } = PDFLib;
    const N = (n) => PDFName.of(n);
    const names = S.fonts.filter((f) => f.bytes[0] === 0x4F && cache['custom:' + f.name]).map((f) => cache['custom:' + f.name].name);
    for (const [, font] of doc.context.enumerateIndirectObjects()) {
      if (!(font instanceof PDFDict) || font.get(N('Subtype')) !== N('CIDFontType2')) continue;
      const about = font.lookup(N('FontDescriptor'));
      if (!names.some((n) => String(font.get(N('BaseFont'))).startsWith('/' + n))) continue;
      const file = about.get(N('FontFile2'));
      if (!file) continue;
      font.set(N('Subtype'), N('CIDFontType0'));
      font.delete(N('CIDToGIDMap'));
      about.delete(N('FontFile2'));
      about.set(N('FontFile3'), file);
      doc.context.lookup(file).dict.set(N('Subtype'), N('OpenType'));
    }
  }
  return doc;
}

const tick = () => new Promise((r) => setTimeout(r, 0));

async function makeFiles() {
  settleNow();
  if (S.making) return;
  // nothing can change under the run while it is being made
  S.making = true;
  $$('#top > section, #titleblock').forEach((n) => { n.inert = true; });
  const btn = $('#make-btn');
  const bar = $('#progress-bar');
  const status = $('#make-status');
  const label = btn.textContent;
  btn.disabled = true;
  btn.textContent = 'Making…';
  $('.progress').hidden = false;
  $('#done').replaceChildren();
  const started = performance.now();
  try {
    const inc = includedEntries();
    const docs = docTemplates();
    const perPerson = docs.filter((t) => !(t.kind === 'docx' && t.hasNext));
    const em = emailTemplate();
    const o = S.outputs;
    const needPdf = docs.some((t) => t.kind === 'pdf');
    const PDFLib = needPdf ? await lib('pdflib') : null;
    const fontBytes = needPdf ? { archivo: await lib('archivo'), 'archivo-bold': await lib('archivo-bold') } : null;
    const steps = inc.length * perPerson.length + (o.combined ? docs.length : 0) + (o.emails && em ? inc.length : 0) + 1;
    let done = 0;
    const step = async (msg) => { done++; bar.style.width = `${Math.round((done / steps) * 100)}%`; if (msg) status.textContent = msg; if (done % 2 === 0) await tick(); };
    const files = [];
    const gaps = S.plan.issues.filter((i) => i.level === 'error' || i.code === 'template-warning').map((i) => i.text);
    const made = { counts: {}, problems: gaps, people: {}, emails: 0, combined: [] };
    const personal = {};
    for (const e of inc) {
      personal[e.id] = [];
      for (const t of perPerson) {
        const f = e.files.find((x) => x.template === t.id);
        let data;
        if (t.kind !== 'pdf') {
          const r = M.docxForEntry(S.run, S.plan, t, e);
          data = r.bytes;
          const left = M.leftovers(t.kind === 'pptx' ? M.pptxParagraphs(data) : M.docxParagraphs(data));
          if (left.length) made.problems.push(`${e.person.label}'s ${t.label} still says ${left.join(', ')}.`);
        } else {
          const doc = await personalPdf(t, e, PDFLib, fontBytes);
          data = await doc.save();
        }
        personal[e.id].push({ name: f.name, data, template: t.id });
        if (o.perPerson) {
          files.push({ name: `${f.folder}/${f.name}`, data, stored: true });
          made.counts[t.id] = (made.counts[t.id] || 0) + 1;
        }
        const mine = made.people[e.id] = made.people[e.id] || { files: [] };
        if (o.perPerson || (o.emails && em && attachList(em).includes(t))) mine.files.push(f.name);
        await step(`${t.label} for ${e.person.label}`);
      }
    }
    if (o.combined) {
      for (const t of docs) {
        let data, name;
        if (t.kind !== 'pdf') {
          const r = M.combinedDocx(S.run, S.plan, t);
          data = r.bytes;
          name = t.hasNext ? `${M.fileSafe(t.label)} - ${plural(r.sheets, 'sheet')}.docx` : `Everyone - ${M.fileSafe(pluralLabel(t, 2))}.${t.kind}`;
          made.combined.push(t.hasNext ? `${t.label}: ${plural(r.sheets, 'sheet')} of ${r.perSheet}` : `one ${KIND[t.kind]} with all ${inc.length} ${pluralLabel(t, inc.length)}`);
        } else {
          const out = await PDFLib.PDFDocument.create();
          for (const e of inc) {
            const own = personal[e.id] && personal[e.id].find((x) => x.template === t.id);
            // a fillable form cannot repeat its field names, so the combined copy is flattened
            const bytes = own && !(t.flatten === false && t.form.length) ? own.data : await (await personalPdf(t, e, PDFLib, fontBytes, true)).save();
            const src = await PDFLib.PDFDocument.load(bytes);
            for (const p of await out.copyPages(src, src.getPageIndices())) out.addPage(p);
            if (inc.indexOf(e) % 4 === 0) await tick();
          }
          out.setTitle(`${S.sampleName}: ${pluralLabel(t, 2)}`);
          data = await out.save();
          name = `Everyone - ${M.fileSafe(pluralLabel(t, 2))}.pdf`;
          made.combined.push(`one PDF with all ${inc.length} ${pluralLabel(t, inc.length)}`);
        }
        files.push({ name, data, stored: true });
        await step(`Everyone's ${pluralLabel(t, 2)} in one file`);
      }
    }
    if (o.emails && em) {
      const want = attachList(em).map((d) => d.id);
      const used = new Set();
      for (const e of inc) {
        await step(`Email draft for ${e.person.label}`);
        if (!e.email || !e.email.ok) continue;
        const msg = M.emailFor(S.run, S.plan, e);
        const attachments = (personal[e.id] || []).filter((x) => want.includes(x.template)).map((x) => ({ name: x.name, data: x.data })).concat(ownFilesFor(e));
        const left = M.leftovers([msg.subject, msg.text, msg.html || '']);
        if (left.length) made.problems.push(`${e.person.label}’s email still says ${left.join(', ')}.`);
        const eml = M.buildEml(msg, attachments);
        const base = M.fileSafe(e.person.label) || `Email ${e.number}`;
        let name = base + '.eml', k = 2;
        while (used.has(name.toLowerCase())) name = `${base} ${k++}.eml`;
        used.add(name.toLowerCase());
        files.push({ name: 'Email drafts/' + name, data: M.utf8(eml) });
        made.emails++;
        (made.people[e.id] = made.people[e.id] || { files: [] }).email = name;
      }
    }
    if (o.log) files.push({ name: 'Merge log.csv', data: M.utf8(M.mergeLogCsv(S.plan, made.people)) });
    if (o.tidied) files.push({ name: 'Tidied list.csv', data: M.utf8(M.tidiedListCsv(S.run, S.plan)) });
    if (o.project) files.push({ name: M.fileSafe(S.sampleName) + ' project.json', data: projectBytes() });
    status.textContent = 'Packing the zip…';
    await tick();
    const zip = M.writeZip(files);
    await step('');
    const zipName = `${M.fileSafe(S.sampleName)} merged ${S.settings.date}.zip`;
    const blob = new Blob([zip], { type: 'application/zip' });
    if (S.made && S.made.url) URL.revokeObjectURL(S.made.url);
    made.url = URL.createObjectURL(blob);
    made.zipName = zipName;
    made.size = zip.length;
    made.seconds = (performance.now() - started) / 1000;
    made.files = files.length;
    S.made = made;
    save(made.url, zipName);
    status.textContent = '';
    showDone(made);
    say(`Made ${zipName}, ${sizeText(zip.length)}.`);
  } catch (err) {
    console.error(err);
    $('#done').replaceChildren(h('div.error-box', { role: 'alert' }, h('b', 'Making the files stopped. '), err.message || String(err), ' Nothing was saved; the files you brought in are unchanged.'));
  } finally {
    S.making = false;
    $$('#top > section, #titleblock').forEach((n) => { n.inert = false; });
    btn.disabled = false;
    btn.textContent = S.made ? 'Make the files again' : label;
    btn.focus({ preventScroll: true });
  }
}

function save(url, name) {
  const a = h('a', { href: url, download: name, style: { display: 'none' } });
  document.body.append(a);
  a.click();
  setTimeout(() => a.remove(), 1000);
}

function showDone(made) {
  const host = $('#done');
  if (!host) return;
  host.replaceChildren();
  if (made.stale) {
    host.append(h('div.done', h('p.alarm', 'Something has changed since these files were made. Make them again to bring them up to date.')));
    return;
  }
  const docs = docTemplates();
  const lines = [];
  for (const t of docs) if (made.counts[t.id]) lines.push(`${made.counts[t.id]} ${pluralLabel(t, made.counts[t.id])} (${KIND[t.kind].replace(' file', '')}), one per person`);
  for (const c of made.combined) lines.push(c);
  if (made.emails) lines.push(`${plural(made.emails, 'email draft')}, attachments included`);
  const steps = made.emails ? [
    ['Outlook on Windows (classic)', 'Double-click a draft. It opens as a new message, attachments and all. Press Send.'],
    ['Apple Mail', 'Open a draft and choose Message, then Send Again.'],
    ['Thunderbird', 'Open a draft and choose Message, then Edit as New Message.'],
    ['Gmail or Outlook on the web', 'These cannot open drafts from files. The Python companion can put them in your Drafts folder.'],
  ] : null;
  host.append(h('div.done',
    h('span.stamp', 'Made'),
    h('ul', lines.map((l) => h('li', l))),
    made.problems.length ? h('div.error-box', h('b', 'Check these before sending: '), made.problems.slice(0, 12).map((p) => h('div', p)), made.problems.length > 12 ? h('div', `and ${made.problems.length - 12} more like these`) : null) : null,
    h('p', `The zip is in your downloads: ${made.zipName}, ${sizeText(made.size)}, made in ${made.seconds.toFixed(1)} seconds.`),
    h('p', h('a.btn', { href: made.url, download: made.zipName }, 'Save the zip again')),
    h('h4', 'What next'),
    steps ? [h('p.next', 'Unzip it, then send the drafts from your own mail program:'), h('dl.steps', steps.map(([a, b]) => [h('dt', a), h('dd', b)]))]
      : h('p.next', `Unzip it and open one or two to be sure. ${made.combined.length ? 'The “Everyone” file is the one to print.' : ''}`),
    h('p.next', 'Keep the merge log: bring it back next time and nobody gets the same thing twice.')));
}
