// ---------------------------------------------------------------- the run

function templateLabel(name) {
  return String(name || 'document').replace(/\.[a-z0-9]+$/i, '').replace(/[-_]+/g, ' ').replace(/\s+/g, ' ').trim();
}

// Fields of one template, rescanned when the list's columns change (square
// brackets and content controls only count when they name a column).
function fieldsOf(tpl, columns) {
  const key = columns.join('\u0001');
  // only the file formats are worth remembering; boxes and emails are edited
  if (tpl._scannedFor === key && tpl.fields && (tpl.kind === 'docx' || tpl.kind === 'pptx')) return tpl.fields;
  if (tpl.kind === 'docx') { tpl.knownColumns = columns; tpl.fields = scanFields(tpl); }
  else if (tpl.kind === 'pptx') { tpl.knownColumns = columns; tpl.fields = scanPptx(tpl); }
  else if (tpl.kind === 'email') tpl.fields = scanTextFields([tpl.subject, tpl.to, tpl.cc, tpl.text, decodeEntities(tpl.html || '')], columns);
  else if (tpl.kind === 'pdf') {
    const fromBoxes = scanTextFields((tpl.boxes || []).map((b) => b.text), columns);
    for (const f of fromBoxes) f.parts = ['box'];
    for (const ff of tpl.form || []) {
      const k = fieldKey(ff.name);
      if (fromBoxes.some((f) => f.key === k)) continue;
      fromBoxes.push({ name: ff.name, key: k, count: 1, syntaxes: ['form'], snippets: [], parts: ['form'], formats: [], bare: true });
    }
    tpl.fields = fromBoxes;
  }
  tpl._scannedFor = key;
  return tpl.fields || [];
}

function collectFields(templates, columns) {
  const out = [];
  const byKey = Object.create(null);
  for (const t of templates) {
    for (const f of fieldsOf(t, columns)) {
      if (!byKey[f.key]) { byKey[f.key] = { name: f.name, key: f.key, templates: [], syntaxes: [], snippets: [], formats: [], count: 0, optional: true, bare: false }; out.push(byKey[f.key]); }
      const g = byKey[f.key];
      g.templates.push(t.id);
      g.count += f.count;
      if (f.bare) g.bare = true;
      for (const s of f.syntaxes) if (!g.syntaxes.includes(s)) g.syntaxes.push(s);
      for (const s of f.formats) if (!g.formats.includes(s)) g.formats.push(s);
      for (const s of f.snippets) if (g.snippets.length < 3) g.snippets.push(Object.assign({ template: t.id }, s));
      if (f.plain) g.optional = false;
      if (f.group) g.group = f.group;
    }
  }
  return out;
}

function fileSafe(s) {
  return String(s).replace(/[^\p{L}\p{M}\p{N} ._'’-]+/gu, ' ').replace(/\s+/g, ' ').replace(/^[ .]+|[ .]+$/g, '').slice(0, 90).trim();
}

function fileNameFor(pattern, person, valueOf, docLabel, number, ext, used) {
  let base = String(pattern || '{{Name}} - {{Document}}').replace(/\{\{\s*([^{}]+?)\s*\}\}/g, (m, inner) => {
    const ref = parseTypedField(inner, 'braces');
    if (ref.key === 'name') return person.label;
    if (ref.key === 'document') return docLabel;
    if (ref.key === 'number' || ref.key === 'no') return formatValue(String(number), ref.format || '');
    return valueOf(ref).text;
  });
  base = fileSafe(base) || `${docLabel} ${number}`;
  let name = `${base}.${ext}`;
  let k = 2;
  while (used && used.has(name.toLowerCase())) name = `${base} ${k++}.${ext}`;
  if (used) used.add(name.toLowerCase());
  return name;
}

// Today on this computer's own calendar.
function today() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function defaultSettings() {
  return {
    tidyNames: true, tidyEmails: true, dropTests: true, dropDuplicates: true,
    dateOrder: 'dmy', date: today(),
    pattern: '{{Name}} - {{Document}}', layout: 'by-document', emailFrom: '',
    filter: null, groupBy: null,
  };
}

// How one person fills a field: (ref) for their own values, (ref, row) for
// one of their rows inside a repeated {{each}} line.
function personValue(run, plan, person, number) {
  const vctx = valueContext(run, plan, number);
  const value = (ref, row) => resolveValue(ref, person, vctx, row);
  value.rows = () => (person ? person.rows || [person.values] : []);
  value.columns = run.list.columns.map((c) => c.name);
  return value;
}

function valueContext(run, plan, number) {
  return { mapping: plan.mapping, roles: run.tidy.roles, date: run.settings.date, number, dateOrder: run.settings.dateOrder, dateOrders: plan.dateOrders };
}

// Work out the whole run before anything is made: who is in and why, what
// every field becomes for every person, and what would go wrong.
function hasSource(m) { return !!m && !!(m.column || m.orColumn || m.derive || m.blank || (m.fixed !== undefined && m.fixed !== null)); }

// Folder names inside the zip or output folder.
function folderFor(settings, tpl, person, number) {
  if (settings.layout === 'by-person') return fileSafe(person.label) || `Person ${number}`;
  return fileSafe(/s$/i.test(tpl.label) ? tpl.label : tpl.label + 's') || 'Files';
}

function planRun(run) {
  const settings = run.settings = Object.assign(defaultSettings(), run.settings || {});
  const columns = run.list ? run.list.columns.map((c) => c.name) : [];
  const templates = (run.templates || []).filter((t) => t.use !== false);
  // two templates with one name would write over each other
  const names = new Set();
  for (const t of templates) {
    const base = t.label = t.label || templateLabel(t.name);
    for (let k = 2; names.has(t.label.toLowerCase()); k++) t.label = `${base} ${k}`;
    names.add(t.label.toLowerCase());
  }
  const fields = collectFields(templates, columns);
  const mapping = run.list ? matchFields(fields.map((f) => f.name), run.list, run.overrides) : {};
  const plan = { mapping, fields, people: [], issues: [], counts: {}, templates, roles: run.tidy ? run.tidy.roles : {}, dateOrders: Object.create(null) };
  if (!run.list) return plan;
  for (const c of run.list.columns) if (c.dateOrder) plan.dateOrders[c.name] = c.dateOrder;
  const roles = run.tidy.roles;
  const emailTpl = templates.find((t) => t.kind === 'email');
  const docTemplates = templates.filter((t) => t.kind !== 'email');
  // global problems
  for (const f of fields) {
    const m = mapping[f.key];
    if (!hasSource(m)) {
      const where = f.templates.map((id) => templates.find((t) => t.id === id).label).join(' and ');
      plan.issues.push({ level: f.optional ? 'info' : 'error', code: 'unmatched', field: f.name,
        text: f.optional ? `${f.name} has no column, so that part of the ${f.group ? f.group.toLowerCase() : 'form'} stays blank.` : `«${f.name}» is in the ${where} but no column in the list matches it, so it would be blank for everyone. Pick a column for it.` });
    }
  }
  if (emailTpl && !roles.email && !/@|\{\{|«|<</.test(emailTpl.to || '')) {
    plan.issues.push({ level: 'error', code: 'no-email-column', text: 'The list has no email address column, so there is nobody to send the emails to.' });
  }
  for (const t of templates) for (const n of t.notes || []) plan.issues.push({ level: 'info', code: 'template-note', text: n, template: t.id });
  for (const t of templates) for (const n of t.warnings || []) plan.issues.push({ level: 'warn', code: 'template-warning', text: `${t.label}: ${n}`, template: t.id });
  for (const n of run.list.notes || []) plan.issues.push({ level: 'info', code: 'list-note', text: n });
  for (const n of run.tidy.notes || []) plan.issues.push({ level: 'info', code: 'shared-email', text: n });
  const eachUsed = templates.some((t) => t.hasEach || (t.kind === 'email' && EACH.test(t.text)) || (t.boxes || []).some((b) => EACH.test(b.text || '')));
  if (eachUsed && !settings.groupBy) plan.issues.push({ level: 'warn', code: 'each-ungrouped', text: 'A template repeats a line for {{each}} row, but everyone is getting one letter per row. Choose “One letter for each” on sheet A2 to put a person’s rows together.' });
  plan.usesEach = eachUsed;
  // who is in
  let number = 0;
  const used = Object.create(null); // file names already taken, folder by folder
  for (const p of run.tidy.people) {
    let included = !p.held;
    let reason = p.held ? p.heldNote : '';
    if (included && settings.skip && alreadyDone(settings.skip, p, roles)) { included = false; reason = `already in ${settings.skip.name || 'the last run'}`; }
    const choice = run.include && run.include[p.id];
    if (choice === true) { included = true; reason = ''; }
    if (choice === false) { included = false; reason = 'left out by you'; }
    const entry = { id: p.id, person: p, included, reason, held: p.held, issues: [], values: {}, files: [], email: null };
    if (included) {
      entry.number = ++number;
      const vctx = valueContext(run, plan, entry.number);
      const valueOf = personValue(run, plan, p, entry.number);
      // the words around a gap, with this person's other details in place
      const read = (text) => fillText(text, valueOf, null, columns).text;
      for (const f of fields) {
        const m = mapping[f.key];
        if (m && m.derive === 'sum') {
          const odd = (p.rows || [p.values]).map((r) => r[m.from] || '').filter((v) => v && parseNumber(v) === null);
          if (odd.length) entry.issues.push({ level: 'warn', code: 'not-added', field: f.name, text: `“${odd.join('” and “')}” in ${m.from} is not a number, so it is not in the total.` });
        }
        const r = resolveValue({ name: f.name, key: f.key, format: '', fallback: '' }, p, vctx);
        entry.values[f.key] = r.text;
        if (r.empty) {
          if (!hasSource(mapping[f.key]) || f.optional) continue;
          if (!f.bare) entry.issues.push({ level: 'info', code: 'fallback', field: f.name, text: `No ${f.name}, so the fallback wording is used.` });
          else {
            const sn = f.snippets[0];
            entry.issues.push({ level: 'warn', code: 'blank', field: f.name, text: sn ? `No ${f.name}: “${read(sn.before)}___${read(sn.after)}”` : `No ${f.name}.` });
          }
        }
      }
      for (const t of docTemplates) {
        if (t.kind === 'docx' && t.hasNext) continue;
        const folder = folderFor(settings, t, p, entry.number);
        const taken = used[folder.toLowerCase()] = used[folder.toLowerCase()] || new Set();
        entry.files.push({ template: t.id, folder, name: fileNameFor(settings.pattern, p, valueOf, t.label, entry.number, t.kind, taken) });
      }
      if (emailTpl) {
        const msg = renderEmail(emailTpl, valueOf, columns);
        let to = msg.to;
        if (!to && roles.email) to = p.values[roles.email] || '';
        const addrs = parseAddressList(to);
        const ok = addrs.length > 0 && addrs.every((a) => validEmail(a.address));
        entry.email = { to, ok, subject: msg.subject };
        if (!to) entry.issues.push({ level: 'warn', code: 'no-email', text: 'No email address, so no email draft. The files are still made.' });
        else if (!ok) entry.issues.push({ level: 'warn', code: 'bad-email', text: `“${to}” does not look like a working email address, so no email draft.` });
      }
      const changed = run.tidy.changes.filter((c) => c.row === p.n && c.why !== 'spaces');
      for (const c of changed) entry.issues.push({ level: 'info', code: 'tidied', field: c.column, text: `${c.column}: “${c.from}” written as “${c.to}”` });
    }
    plan.people.push(entry);
  }
  const inc = plan.people.filter((e) => e.included);
  plan.counts = {
    rows: plan.people.length, included: inc.length,
    held: plan.people.filter((e) => !e.included).length,
    skipped: plan.people.filter((e) => !e.included && /^already in /.test(e.reason)).length,
    heldTests: plan.people.filter((e) => !e.included && e.held === 'test').length,
    grouped: plan.people.filter((e) => e.held === 'grouped').length,
    heldDuplicates: plan.people.filter((e) => !e.included && e.held === 'duplicate').length,
    emails: emailTpl ? inc.filter((e) => e.email && e.email.ok).length : 0,
    noEmail: emailTpl ? inc.filter((e) => !e.email || !e.email.ok).length : 0,
    warnings: inc.reduce((s, e) => s + e.issues.filter((i) => i.level === 'warn').length, 0),
    peopleWithWarnings: inc.filter((e) => e.issues.some((i) => i.level === 'warn')).length,
    errors: plan.issues.filter((i) => i.level === 'error').length,
    tidied: new Set(run.tidy.changes.filter((c) => c.why !== 'spaces').map((c) => c.row)).size,
  };
  plan.proof = proofPicks(plan, run);
  return plan;
}

// The three people most likely to come out wrong, to look at first.
function proofPicks(plan, run) {
  const inc = plan.people.filter((e) => e.included);
  if (!inc.length) return [];
  const picks = [];
  const add = (e, why) => { if (e && !picks.some((p) => p.id === e.id)) picks.push({ id: e.id, why }); };
  const nameCols = run.list.columns.filter((c) => c.kind === 'name').map((c) => c.name);
  const nameField = plan.fields.find((f) => { const m = plan.mapping[f.key]; return m && (nameCols.includes(m.column) || nameCols.includes(m.orColumn)); });
  const nameKey = nameField && nameField.key;
  const nameOf = (e) => (nameKey ? e.values[nameKey] : e.person.label) || e.person.label;
  let longest = inc[0];
  for (const e of inc) if (nameOf(e).length > nameOf(longest).length) longest = e;
  add(longest, `the longest name (${Array.from(nameOf(longest)).length} letters)`);
  const blank = inc.find((e) => e.issues.some((i) => i.level === 'warn'));
  if (blank) add(blank, 'something is missing for them');
  const accent = inc.find((e) => !picks.some((p) => p.id === e.id) && Object.values(e.values).some((v) => /[^\x00-\x7F’‘“”–\u2014£€]/.test(v)));
  if (accent) add(accent, 'letters with accents');
  const tidied = inc.find((e) => !picks.some((p) => p.id === e.id) && e.issues.some((i) => i.code === 'tidied'));
  if (picks.length < 3 && tidied) add(tidied, 'their name was tidied');
  const fallback = inc.find((e) => !picks.some((p) => p.id === e.id) && e.issues.some((i) => i.code === 'fallback'));
  if (picks.length < 3 && fallback) add(fallback, 'the fallback wording is used');
  for (const e of inc) { if (picks.length >= 3) break; add(e, 'first in the list'); }
  return picks.slice(0, 3);
}

// A merge context for one person (or, for label sheets, a run of people
// that Word's Next Record fields step through).
function mergeContext(run, plan, persons, numbers) {
  let i = 0;
  const notes = [];
  const columns = run.list ? run.list.columns.map((c) => c.name) : [];
  return {
    value: (ref, row) => resolveValue(ref, persons[i] || null, valueContext(run, plan, numbers[i] || 0), row),
    rows: () => (persons[i] ? persons[i].rows || [persons[i].values] : []),
    number: () => numbers[i] || 0,
    date: () => run.settings.date,
    next: () => { i++; },
    note: (m) => { if (!notes.includes(m)) notes.push(m); },
    isKnown: (name) => columns.some((c) => matchScore(name, c) >= 0.6) || !!virtualKind(fieldKey(name)) || !!plan.mapping[fieldKey(name)],
    notes,
  };
}

function entryContext(run, plan, entry) { return mergeContext(run, plan, [entry.person], [entry.number]); }

function labelsPerSheet(tpl) {
  let count = 1;
  const root = parseXml(tpl.parts[tpl.mainPath]);
  for (const p of findAll(root, 'w:p')) {
    const { fields } = paragraphFields(inlineTokens(p));
    const walk = (f) => {
      const d = describeInstr(f.parts.map((x) => (typeof x === 'string' ? x : '')).join(''));
      if (d.type === 'NEXT') count++;
    };
    fields.forEach(walk);
  }
  return count;
}

// Word and PowerPoint outputs: one file per person, the combined file, label sheets.
function docxForEntry(run, plan, tpl, entry) {
  const ctx = entryContext(run, plan, entry);
  const bytes = tpl.kind === 'pptx' ? mergePptx(tpl, ctx) : mergeDocx(tpl, ctx);
  return { bytes, notes: ctx.notes };
}
function combinedDocx(run, plan, tpl) {
  const inc = plan.people.filter((e) => e.included);
  if (tpl.hasNext) {
    const per = labelsPerSheet(tpl);
    const ctxs = [];
    for (let k = 0; k < inc.length; k += per) {
      const slice = inc.slice(k, k + per);
      ctxs.push(mergeContext(run, plan, slice.map((e) => e.person), slice.map((e) => e.number)));
    }
    return { bytes: combineDocx(tpl, ctxs), sheets: ctxs.length, perSheet: per };
  }
  const ctxs = inc.map((e) => entryContext(run, plan, e));
  return { bytes: tpl.kind === 'pptx' ? combinePptx(tpl, ctxs) : combineDocx(tpl, ctxs) };
}

// Anything that still looks like a placeholder after merging.
function leftovers(paragraphs) {
  const out = [];
  for (const p of paragraphs) {
    const m = p.match(/\{\{[^{}]*\}?\}?|«[^«»]*»?|<<[^<>]*>?>?/g);
    if (m) for (const x of m) if (!out.includes(x)) out.push(x);
  }
  return out;
}

function emailFor(run, plan, entry) {
  const tpl = plan.templates.find((t) => t.kind === 'email');
  if (!tpl || !entry.included) return null;
  const columns = run.list.columns.map((c) => c.name);
  const msg = renderEmail(tpl, personValue(run, plan, entry.person, entry.number), columns);
  if (!msg.to && run.tidy.roles.email) {
    msg.to = entry.person.values[run.tidy.roles.email] || '';
    msg.toName = entry.person.label !== msg.to ? entry.person.label : '';
  }
  if (run.settings.emailFrom) msg.from = run.settings.emailFrom;
  return msg;
}

// ---------------------------------------------------------------- the last run

// Read a merge log from an earlier run: who it already made things for.
function readLog(name, data) {
  const list = buildList(readListFile(name, data).sheets[0].rows);
  const col = (n) => (list.columns.find((c) => c.name.toLowerCase() === n) || {}).name;
  const result = col('result'), who = col('name'), email = col('email'), why = col('why');
  if (!result || !who) throw userError(`${name} is not a merge log from this page (it needs Name and Result columns).`);
  // people left out last time because an even earlier run covered them still count
  const done = list.records.filter((r) => /^(made|sent|draft)/i.test(r.values[result].trim()) || (why && /^already in /.test(r.values[why])));
  return {
    name, count: done.length,
    emails: Array.from(new Set(done.map((r) => (email ? r.values[email].trim().toLowerCase() : '')).filter(Boolean))),
    names: Array.from(new Set(done.filter((r) => !email || !r.values[email].trim()).map((r) => plainName(r.values[who])))),
  };
}
function plainName(s) { return foldAccents(s).toLowerCase().replace(/[^\p{L}\p{M}\p{N}]+/gu, ' ').trim(); }
function alreadyDone(skip, p, roles) {
  const email = roles.email ? (p.values[roles.email] || '').toLowerCase() : '';
  if (email) return (skip.emails || []).includes(email);
  return (skip.names || []).includes(plainName(p.label));
}

// ---------------------------------------------------------------- files that already exist

// Match files (invoices, photos, tickets) to people by what the file is
// called: a cell that names the file, a value only they have such as an
// invoice number, their email, or their whole name. Everybody in the list is
// considered, so a file for someone left out is not handed to a namesake.
function matchFiles(names, plan, run) {
  const everyone = plan.people.filter((e) => e.held !== 'grouped' && e.held !== 'duplicate' && e.held !== 'test');
  const cols = run.list.columns.map((c) => c.name);
  const plain = everyone.map((e) => { const o = Object.create(null); for (const c of cols) o[c] = plainName(e.person.values[c] || ''); return o; });
  const counts = Object.create(null);
  for (const c of cols) { counts[c] = Object.create(null); for (const o of plain) if (o[c]) counts[c][o[c]] = (counts[c][o[c]] || 0) + 1; }
  const byPerson = Object.create(null);
  const unmatched = [];
  for (const file of names) {
    const base = String(file).replace(/^.*[\\/]/, '');
    const stem = plainName(base.replace(/\.[a-z0-9]{1,5}$/i, ''));
    const words = ' ' + stem + ' ';
    const hits = [];
    everyone.forEach((e, i) => {
      const v = e.person.values;
      const email = plan.roles.email && v[plan.roles.email];
      const name = plainName(e.person.label);
      // rank 3 names the file or a reference, 2 the address, 1 the whole name
      for (const c of cols) if (v[c] && v[c].trim().toLowerCase() === base.toLowerCase()) { hits.push({ e, rank: 3, why: `the ${c} column` }); return; }
      for (const c of cols) if (plain[i][c].length >= 4 && /\d/.test(plain[i][c]) && counts[c][plain[i][c]] === 1 && words.includes(' ' + plain[i][c] + ' ')) { hits.push({ e, rank: 3, why: `the ${c} column` }); return; }
      const local = email ? email.split('@')[0] : '';
      if (/[\d._-]/.test(local) && base.toLowerCase().includes(local.toLowerCase()) && plainName(local).length > 3 && words.includes(' ' + plainName(local) + ' ') && !name.startsWith(plainName(local) + ' ')) { hits.push({ e, rank: 2, why: 'their email address' }); return; }
      if (name.includes(' ') && words.includes(' ' + name + ' ')) hits.push({ e, rank: 1, name, why: 'their name' });
      else if (name.includes(' ') && words.includes(' ' + name.split(' ').reverse().join(' ') + ' ')) hits.push({ e, rank: 1, name, why: 'their name' });
    });
    const top = Math.max(0, ...hits.map((h) => h.rank));
    let best = hits.filter((h) => h.rank === top);
    // Ann Lee Smith.pdf is not Ann Lee's: a longer name takes in the shorter ones inside it
    if (top === 1) best = best.filter((h) => !best.some((o) => o.name.length > h.name.length && ` ${o.name} `.includes(` ${h.name} `)));
    if (best.length === 1 && best[0].e.included) (byPerson[best[0].e.id] = byPerson[best[0].e.id] || []).push({ file, why: best[0].why });
    else unmatched.push({ file, why: best.length === 1 ? `is for ${best[0].e.person.label}, who is not in this run` : best.length ? `fits ${best.length} people` : 'fits nobody in this list' });
  }
  return { byPerson, unmatched, without: plan.people.filter((e) => e.included && !byPerson[e.id]).map((e) => e.id) };
}

// ---------------------------------------------------------------- CSV out

function csvCell(v) {
  const s = v == null ? '' : String(v);
  return /[",\r\n]/.test(s) || /^\s|\s$/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
}
function toCsv(rows) { return '\uFEFF' + rows.map((r) => r.map(csvCell).join(',')).join('\r\n') + '\r\n'; }

function mergeLogCsv(plan, made) {
  made = made || {};
  const rows = [['Row in list', 'Name', 'Email', 'Result', 'Why', 'Files', 'Email draft', 'Things to check']];
  for (const e of plan.people) {
    const m = made[e.id] || {};
    rows.push([e.person.n, e.person.label, e.email ? e.email.to : (plan.roles.email && e.person.values[plan.roles.email]) || '', e.included ? 'made' : 'left out', e.included ? '' : e.reason,
      (m.files || e.files.map((f) => f.name)).join('; '), m.email || '', e.issues.filter((i) => i.level !== 'info').map((i) => i.text).join(' | ')]);
  }
  return toCsv(rows);
}

function tidiedListCsv(run, plan) {
  const cols = run.list.columns.map((c) => c.name);
  const rows = [cols.concat(['Merge result'])];
  for (const e of plan.people) rows.push(cols.map((c) => e.person.values[c]).concat([e.included ? 'made' : 'left out: ' + e.reason]));
  return toCsv(rows);
}

// ---------------------------------------------------------------- project files

function projectJson(state) {
  const pack = (f) => (f ? { name: f.name, data: b64encode(f.bytes) } : null);
  return JSON.stringify({
    app: 'your-name-here', version: 1, saved: state.saved || new Date().toISOString(),
    list: pack(state.listFile), sheet: state.sheet || null, headerRow: state.headerRow === undefined ? null : state.headerRow,
    templates: state.templates.map((t) => ({ name: t.name, kind: t.kind, label: t.label || '', use: t.use !== false, data: t.bytes ? b64encode(t.bytes) : null,
      boxes: t.boxes || null, fontChoice: t.fontChoice || null, flatten: t.flatten !== false, email: t.kind === 'email' ? { subject: t.subject, to: t.to, cc: t.cc, bcc: t.bcc, replyTo: t.replyTo, text: t.text, html: t.html,
        // which documents go with it, by their place in this file
        attach: t.attach ? t.attach.map((id) => state.templates.findIndex((x) => x.id === id)).filter((i) => i >= 0) : null } : null })),
    fonts: (state.fonts || []).map(pack), own: (state.own || []).map(pack), shared: (state.shared || []).map(pack),
    overrides: state.overrides || {}, settings: state.settings || {}, include: state.include || {}, edits: state.edits || {},
  }, null, 1);
}

function readProject(text) {
  let j;
  try { j = JSON.parse(typeof text === 'string' ? text : fromUtf8(text)); } catch (e) { throw userError('That project file is damaged: it is not valid JSON.'); }
  if (!j || j.app !== 'your-name-here') throw userError('That is not a project file saved by this page.');
  const unpack = (f) => (f && f.data ? { name: f.name, bytes: b64decode(f.data) } : null);
  return {
    listFile: unpack(j.list), sheet: j.sheet, headerRow: j.headerRow,
    templates: (j.templates || []).map((t) => ({ name: t.name, kind: t.kind, label: t.label, use: t.use, bytes: t.data ? b64decode(t.data) : null, boxes: t.boxes, fontChoice: t.fontChoice, flatten: t.flatten, email: t.email })),
    fonts: (j.fonts || []).map(unpack).filter(Boolean),
    own: (j.own || []).map(unpack).filter(Boolean), shared: (j.shared || []).map(unpack).filter(Boolean),
    overrides: j.overrides || {}, settings: j.settings || {}, include: j.include || {}, edits: j.edits || {}, saved: j.saved,
  };
}

// Build the run's list from a file: read it, find the header, tidy it.
function loadList(name, data, opts) {
  opts = opts || {};
  const read = readListFile(name, data);
  const sheet = opts.sheet ? read.sheets.find((s) => s.name === opts.sheet) || pickSheet(read) : pickSheet(read);
  const list = buildList(sheet.rows, { headerRow: opts.headerRow });
  list.format = read.format;
  list.encoding = read.encoding;
  list.fileName = name;
  list.sheet = sheet.name;
  list.sheets = read.sheets.map((s) => s.name);
  list.notes = (read.notes || []).concat(list.notes);
  if (read.encoding === 'Windows-1252') list.notes.unshift('The file was saved in the older Windows-1252 text format; it was read as that, so accents and £ signs come through.');
  if (read.sheets.filter((s) => !s.hidden && s.rows.length).length > 1) list.notes.push(`The workbook has ${read.sheets.length} sheets; this is "${sheet.name}". Pick another below if that is the wrong one.`);
  if (/\?/.test(list.records.map((r) => Object.values(r.values).join(' ')).join(' ')) && read.encoding === 'Windows-1252') {
    const q = list.records.filter((r) => Object.values(r.values).some((v) => /\p{L}\?\p{L}|\p{L}\?$|^\?\p{L}/u.test(v)));
    if (q.length) list.notes.push(`${q.length === 1 ? 'One row has' : q.length + ' rows have'} question marks where letters should be (row ${q.map((r) => r.n).join(', ')}): the program that saved the file could not write those letters. Fix them in the list or below.`);
  }
  return list;
}

function makeRun(list, templates, settings, overrides, include, edits) {
  list = applyEdits(list, edits);
  const run = { list, templates: templates || [], settings: Object.assign(defaultSettings(), settings || {}), overrides: overrides || {}, include: include || {} };
  run.tidy = tidyPeople(list, run.settings);
  return run;
}

// ---------------------------------------------------------------- PDF boxes

const FONT_LABELS = { 'archivo': 'Archivo', 'archivo-bold': 'Archivo Bold', 'helvetica': 'Helvetica', 'helvetica-bold': 'Helvetica Bold' };
function fontLabel(font, fonts) {
  if (FONT_LABELS[font]) return FONT_LABELS[font];
  const f = (fonts || []).find((x) => 'custom:' + x.name === font);
  return f ? f.name.replace(/\.(ttf|otf)$/i, '') : 'chosen';
}

function boxText(box, valueOf, columns) { return fillText(eachLines(box.text || '', valueOf), valueOf, null, columns).text; }

// Where each line of a box's text goes on the page, in PDF points from the
// bottom left: centred in the box from top to bottom, aligned as chosen.
function placeLines(lay, box, metrics) {
  const lh = box.lineHeight || 1.2;
  const L = lay.size * lh;
  const top = box.y + box.h / 2 + (lay.lines.length * L) / 2;
  const glyphH = (metrics.ascent - metrics.descent) * lay.size;
  return lay.lines.map((line, i) => {
    const boxTop = top - i * L;
    const baseline = boxTop - (L - glyphH) / 2 - metrics.ascent * lay.size;
    const align = box.align || 'left';
    const x = align === 'centre' ? box.x + (box.w - line.width) / 2 : align === 'right' ? box.x + box.w - line.width : box.x;
    return { text: line.text, x: Math.round(x * 100) / 100, y: Math.round(baseline * 100) / 100, size: lay.size, width: Math.round(line.width * 100) / 100 };
  });
}

// Fit every person's text into the boxes of each PDF template and note what
// had to shrink, what does not fit, and letters the chosen font lacks.
function checkPdfFits(run, plan, metricsFor, fonts) {
  const columns = run.list.columns.map((c) => c.name);
  for (const t of plan.templates.filter((x) => x.kind === 'pdf')) {
    const label = t.label;
    for (const e of plan.people.filter((x) => x.included)) {
      const valueOf = personValue(run, plan, e.person, e.number);
      for (const b of t.boxes || []) {
        const text = boxText(b, valueOf, columns);
        if (!text.trim()) continue;
        const metrics = metricsFor(b.font, t);
        if (!metrics) continue;
        const lay = layoutText(text, b, metrics);
        if (lay.missing.length) e.issues.push({ level: 'warn', code: 'missing-letters', template: t.id, text: `${fontLabel(b.font, fonts)} on the ${label} has no ${lay.missing.join(' ')}, so “${text}” would print with gaps. Choose Archivo for that box.` });
        if (!lay.fits) e.issues.push({ level: 'warn', code: 'too-long', template: t.id, text: `“${text.replace(/\n/g, ', ')}” does not fit its box on the ${label}, even at ${lay.size} pt. Make the box wider or allow a smaller size.` });
        else if (lay.shrunk) e.issues.push({ level: 'info', code: 'shrunk', template: t.id, text: `“${text.replace(/\n/g, ', ')}” is set at ${lay.size} pt instead of ${b.size || 12} pt so it fits the ${label}.` });
      }
    }
  }
  // the form's own fields: letters Archivo lacks, length limits, choices
  for (const t of plan.templates.filter((x) => x.kind === 'pdf' && (x.form || []).length)) {
    const metrics = metricsFor('archivo', t);
    for (const e of plan.people.filter((x) => x.included)) {
      const vctx = valueContext(run, plan, e.number);
      for (const f of t.form) {
        const key = fieldKey(f.name);
        if (!hasSource(plan.mapping[key])) continue;
        const text = resolveValue({ name: f.name, key, format: '', fallback: '' }, e.person, vctx).text;
        if (!text) continue;
        const warn = (code, words) => e.issues.push({ level: 'warn', code, template: t.id, text: words });
        if (f.type === 'text' && f.maxLength && text.length > f.maxLength) warn('too-long', `“${text}” is longer than the ${f.maxLength} letters the form allows for ${f.name}, so that field stays empty.`);
        else if (f.type === 'text' && metrics && missingChars(metrics, text).length) warn('missing-letters', `The form's font has no ${missingChars(metrics, text).join(' ')}, so “${text}” would print with gaps in ${f.name}. Use a text box with your own font there instead.`);
        else if ((f.type === 'dropdown' || f.type === 'radio') && formOption(f, text) === null) warn('no-option', `“${text}” is not one of the choices for ${f.name} on the ${t.label}, so it is left as the form has it.`);
        else if (f.type === 'other') warn('unsupported', `${f.name} on the ${t.label} is a kind of form field this page cannot fill.`);
      }
    }
  }
  const inc = plan.people.filter((x) => x.included);
  plan.counts.warnings = inc.reduce((s, x) => s + x.issues.filter((i) => i.level === 'warn').length, 0);
  plan.counts.peopleWithWarnings = inc.filter((x) => x.issues.some((i) => i.level === 'warn')).length;
  plan.proof = proofPicks(plan, run);
  return plan;
}

// Values for a PDF form's own fields, by the field's name. A choice is
// matched to the form's own options; one that fits none is left alone.
function formValues(run, plan, tpl, entry) {
  const vctx = valueContext(run, plan, entry.number);
  const out = {};
  for (const ff of tpl.form || []) {
    const key = fieldKey(ff.name);
    // a field nothing is joined to keeps whatever the form already says
    if (!hasSource(plan.mapping[key])) continue;
    const r = resolveValue({ name: ff.name, key, format: '', fallback: '' }, entry.person, vctx);
    if (ff.type === 'checkbox') out[ff.name] = /^(yes|y|true|1|x|✓|ticked|checked|on)$/i.test(r.text.trim());
    else if (ff.type === 'dropdown' || ff.type === 'radio') {
      const option = formOption(ff, r.text);
      if (option !== null) out[ff.name] = option;
    } else if (ff.type === 'text' && !(ff.maxLength && r.text.length > ff.maxLength)) out[ff.name] = r.text;
  }
  return out;
}
function formOption(ff, text) {
  const want = plainName(text);
  if (!want) return null;
  const opts = ff.options || [];
  const hit = opts.find((o) => o === text) || opts.find((o) => plainName(o) === want);
  return hit === undefined ? null : hit;
}
