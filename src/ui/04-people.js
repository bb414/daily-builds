// ---------------------------------------------------------------- A2: the people

function usedColumns() {
  const cols = [];
  for (const f of S.plan.fields) {
    const m = S.plan.mapping[f.key];
    if (m && m.column && !cols.includes(m.column)) cols.push(m.column);
  }
  const roles = S.run.tidy.roles;
  return cols.filter((c) => c !== roles.email && c !== roles.full).slice(0, 4);
}

function tidyNotes() {
  const notes = [];
  const run = S.run, plan = S.plan;
  const caps = run.tidy.changes.filter((c) => c.why === 'capitals' || c.why === 'lower case');
  if (caps.length) {
    const names = Array.from(new Set(caps.map((c) => c.to)));
    notes.push({ cls: 'info', text: `${plural(names.length, 'name')} typed in ${caps.every((c) => c.why === 'capitals') ? 'capitals' : caps.every((c) => c.why === 'lower case') ? 'lower case' : 'capitals or lower case'}, written properly: ${names.slice(0, 4).join(', ')}${names.length > 4 ? ' and more' : ''}.` });
  }
  const spaces = new Set(run.tidy.changes.filter((c) => c.why === 'spaces').map((c) => c.row)).size;
  if (spaces) notes.push({ cls: 'info', text: `Extra spaces taken out of ${plural(spaces, 'row')}.` });
  const emails = run.tidy.changes.filter((c) => c.why === 'email').length;
  if (emails) notes.push({ cls: 'info', text: `${plural(emails, 'email address', 'email addresses')} cleaned up (spaces, capitals or a "mailto:" in front).` });
  if (plan.counts.grouped) notes.push({ cls: 'info', text: `${plural(plan.counts.grouped, 'row')} put together with the same ${S.settings.groupBy}: one letter each, ${plan.counts.included} in all.` });
  for (const e of plan.people.filter((x) => !x.included && x.held !== 'grouped')) notes.push({ cls: 'held', text: `Row ${e.person.n}, ${e.person.label}: ${e.reason}.` });
  for (const e of plan.people.filter((x) => x.included && x.issues.some((i) => i.code === 'no-email' || i.code === 'bad-email'))) {
    notes.push({ cls: 'held', text: `Row ${e.person.n}, ${e.person.label}: ${e.issues.find((i) => i.code === 'no-email' || i.code === 'bad-email').text}` });
  }
  for (const n of run.tidy.notes || []) notes.push({ cls: 'info', text: n });
  for (const n of S.list.notes) notes.push({ cls: 'info', text: n });
  return notes;
}

function renderA2(opts) {
  opts = opts || {};
  const tools = $('#schedule-tools');
  const wrap = $('#schedule-wrap');
  tools.replaceChildren();
  wrap.replaceChildren();
  if (!S.list) { wrap.append(nextStep('No list yet', 'Choose the spreadsheet or contacts file with everyone in it, or paste a table onto the page.', 'Choose the list', '.csv,.tsv,.txt,.xlsx,.xlsm,.ods,.vcf')); return; }
  const list = S.list, plan = S.plan, run = S.run;
  const left = h('div');
  left.append(h('p.list-source', h('b', S.listFile.name), `: ${plural(list.records.length, 'row')}${list.headerRow > 1 ? `, with headings in row ${list.headerRow}` : ''}`));
  const replace = h('label.btn', { tabindex: '0', onkeydown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.currentTarget.querySelector('input').click(); } } }, 'Use a different list',
    h('input', { type: 'file', accept: '.csv,.tsv,.txt,.xlsx,.xlsm,.ods,.vcf', onchange: (e) => { intake(Array.from(e.target.files)); e.target.value = ''; } }));
  const row1 = h('div.tools-row', replace);
  if (list.sheets && list.sheets.length > 1) {
    row1.append(h('label', { for: 'sheet-pick' }, 'Sheet'), h('select#sheet-pick', { onchange: (e) => rereadList({ sheet: e.target.value }) },
      list.sheets.map((s) => h('option', { value: s, selected: s === list.sheet }, s))));
  }
  left.append(row1);
  const groups = M.groupChoices(list);
  if (groups.length) {
    left.append(h('div.tools-row', h('label', { for: 'group-by' }, 'One letter for each'),
      h('select#group-by', { onchange: (e) => { S.settings.groupBy = e.target.value || null; S.include = {}; recompute(); } },
        h('option', { value: '' }, 'row'), groups.map((g) => h('option', { value: g.column, selected: S.settings.groupBy === g.column }, `${g.column} (${g.groups})`))),
      S.settings.groupBy ? h('span.place-hint', 'Put {{each}} in a table row or line to repeat it for each of their rows. {{Total Amount}} adds a column up.') : null));
  }
  const changed = S.settings.filter || S.settings.skip || ['tidyNames', 'dropTests', 'dropDuplicates'].some((k) => S.settings[k] === false);
  const more = h('details.more', { open: !!(S.moreOpen || changed), ontoggle: (e) => { S.moreOpen = e.target.open; } }, h('summary', 'More about who is in and how names are tidied'));
  left.append(more);
  const headerRow = h('div.tools-row', h('label', { for: 'header-pick' }, 'Headings are in row'), h('select#header-pick', { style: { minWidth: '70px' }, onchange: (e) => rereadList({ sheet: list.sheet, headerRow: +e.target.value }) },
    h('option', { value: 0, selected: !list.headerRow }, 'none'), Array.from({ length: Math.min(12, list.headerRow + 8) }, (x, i) => h('option', { value: i + 1, selected: i + 1 === list.headerRow }, String(i + 1)))));
  more.append(headerRow);
  const toggles = h('div.tools-row');
  const tog = (key, label) => h('label.toggle', h('input', { type: 'checkbox', checked: S.settings[key] !== false, onchange: (e) => { S.settings[key] = e.target.checked; recompute(); } }), label);
  toggles.append(tog('tidyNames', 'Fix names typed in capitals'), tog('dropTests', 'Hold back test entries'), tog('dropDuplicates', 'Hold back double sign-ups'));
  more.append(toggles);
  const last = S.settings.skip;
  more.append(h('div.tools-row', h('label.btn.quiet', { tabindex: '0', onkeydown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.currentTarget.querySelector('input').click(); } } }, 'Leave out people already in an earlier merge log',
    h('input', { type: 'file', accept: '.csv', onchange: async (e) => {
      const f = e.target.files[0]; if (!f) return;
      try { S.settings.skip = M.readLog(f.name, new Uint8Array(await f.arrayBuffer())); recompute(); say(`${S.plan.counts.skipped} already done, ${S.plan.counts.included} new.`); } catch (err) { showProblems([err.message]); }
    } })),
    last ? [h('span', `${plural(plan.counts.skipped, 'person', 'people')} already in ${last.name}`), h('button.btn.quiet', { type: 'button', onclick: () => { S.settings.skip = null; recompute(); } }, 'Include them again')] : null));
  // a group: only people where a column has a value
  const filter = S.settings.filter || {};
  const groupCols = list.columns.filter((c) => { const vals = new Set(run.tidy.people.map((p) => p.values[c.name] || '')); return vals.size > 1 && vals.size <= 12; });
  if (groupCols.length) {
    const fcol = list.columns.find((c) => c.name === filter.column);
    const values = fcol ? Array.from(new Set(run.tidy.people.map((p) => p.values[fcol.name] || ''))).sort() : [];
    more.append(h('div.tools-row', h('label', { for: 'group-col' }, 'Only people whose'),
      h('select#group-col', { onchange: (e) => { S.settings.filter = e.target.value ? { column: e.target.value, values: [] } : null; recompute(); } },
        h('option', { value: '' }, '(everyone)'), groupCols.map((c) => h('option', { value: c.name, selected: c.name === filter.column }, c.name))),
      fcol ? [h('label', { for: 'group-val' }, 'is'), h('select#group-val', { onchange: (e) => { S.settings.filter = { column: fcol.name, values: e.target.value === '\u0000' ? [] : [e.target.value] }; recompute(); } },
        h('option', { value: '\u0000' }, '(choose)'), values.map((v) => h('option', { value: v, selected: filter.values && filter.values[0] === v }, v || '(blank)')))] : null));
  }
  tools.append(left);
  const notes = tidyNotes();
  tools.append(h('div', h('ul.tidy-notes', { 'aria-label': 'What was tidied or held back' }, notes.length ? notes.map((n) => h('li', { class: n.cls }, n.text)) : h('li', 'Nothing needed tidying.'))));

  // the schedule itself
  const roles = run.tidy.roles;
  const extra = usedColumns();
  const table = h('table.schedule');
  table.append(h('caption', `${plural(plan.counts.included, 'person', 'people')} in this run${plan.counts.grouped ? `, ${plural(plan.counts.grouped, 'row')} joined to them` : ''}${plan.counts.held > plan.counts.grouped ? `, ${plural(plan.counts.held - plan.counts.grouped, 'row')} left out` : ''}. Untick anyone to leave them out, or click a value to change it.`));
  table.append(h('thead', h('tr', h('th', { scope: 'col' }, 'In'), h('th', { scope: 'col' }, 'Row'), h('th', { scope: 'col' }, 'Name'), roles.email ? h('th', { scope: 'col' }, roles.email) : null,
    extra.map((c) => h('th', { scope: 'col' }, c)), h('th', { scope: 'col' }, 'Status'))));
  const gaps = plan.issues.filter((i) => i.code === 'unmatched' && i.level === 'error').length;
  const tbody = h('tbody');
  const rows = S.showAll || plan.people.length <= 30 ? plan.people : plan.people.slice(0, 24);
  rows.forEach((e, idx) => {
    const p = e.person;
    const warn = e.issues.filter((i) => i.level === 'warn');
    const tidied = e.issues.filter((i) => i.code === 'tidied');
    const status = e.held === 'grouped' && !e.included ? h('span.status', e.reason) : !e.included ? h('span.status.warn', e.reason) : warn.length ? h('span.status.warn', warn.map((w) => w.text).join(' ')) : gaps ? h('span.status.warn', `${plural(gaps, 'gap')} on sheet A1`) : h('span.status.ok', tidied.length ? 'ready, name tidied' : 'ready');
    const nameCol = roles.full || roles.first;
    const was = nameCol && p.original[nameCol] && p.original[nameCol].trim() !== p.values[nameCol] && p.original[nameCol].replace(/\s+/g, ' ').trim() !== p.values[nameCol] ? h('span.was', p.original[nameCol].trim()) : null;
    const tr = h('tr', { class: `${e.included ? '' : e.held === 'grouped' ? 'joined' : 'out'}${e.held && e.held !== 'grouped' ? ' held' : ''}${S.proofId === e.id ? ' focus' : ''}`, 'data-id': e.id, 'data-held': e.held || '' },
      h('td.inc', h('input', { type: 'checkbox', checked: e.included, 'aria-label': `Include ${p.label}`, onchange: (ev) => { S.include[e.id] = ev.target.checked; recompute({ keepRows: true }); } })),
      h('td.num', String(p.n)),
      h('td.who', nameCol && p.label === p.values[nameCol] ? editable(p, nameCol) : p.label, was, h('span.status-here', status.cloneNode(true))),
      roles.email ? h('td', editable(p, roles.email)) : null,
      extra.map((c) => h('td', editable(p, c))),
      h('td.status-cell', status));
    if (opts.fresh && !REDUCED && idx < 18) { tr.classList.add('row-in'); tr.style.setProperty('--delay', `${idx * 22}ms`); }
    tbody.append(tr);
  });
  table.append(tbody);
  wrap.append(table);
  if (rows.length < plan.people.length) wrap.append(h('button.more-rows', { type: 'button', onclick: () => { S.showAll = true; renderA2({}); } }, `Show all ${plan.people.length} rows`));
  requestAnimationFrame(markHeldRows);
}

// A cell that turns into a text box when clicked; the change is kept with the
// run and the file itself is left alone.
function editable(p, col) {
  const v = p.values[col] || '';
  const btn = h('button.cell', { type: 'button', class: `cell${v ? '' : ' empty'}${S.edits[p.n] && col in S.edits[p.n] ? ' edited' : ''}`, 'aria-label': `${col} for ${p.label}: ${v || 'blank'}. Change it`, onclick: () => {
    const input = h('input.cell-input', { type: 'text', value: v, 'aria-label': `${col} for ${p.label}` });
    let done = false;
    const finish = (keep) => {
      if (done) return;
      done = true;
      if (keep && input.value !== v) { (S.edits[p.n] = S.edits[p.n] || {})[col] = input.value; recompute(); say(`${col} changed for row ${p.n}.`); } else input.replaceWith(btn);
      if (document.activeElement === document.body) { const again = $(`tr[data-id="${p.id}"] .cell`); if (again) again.focus({ preventScroll: true }); }
    };
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); finish(true); } if (e.key === 'Escape') finish(false); });
    // give a click on another button the chance to land before the redraw
    input.addEventListener('blur', () => { if (!done) settleLater(() => finish(true), 180); });
    btn.replaceWith(input);
    input.focus(); input.select();
  } }, v ? v.split(/(?=@)/).flatMap((x, i) => (i ? [h('wbr'), x] : [x])) : '');
  return btn;
}

// Red pencil: a revision cloud round each row held back, and one note.
function cloudPath(w, hgt, seed) {
  let s = seed;
  const rnd = () => { s = (s * 9301 + 49297) % 233280; return s / 233280; };
  const pts = [];
  const r = 9;
  const step = 22;
  const edge = (x1, y1, x2, y2, out) => {
    const len = Math.hypot(x2 - x1, y2 - y1);
    const n = Math.max(2, Math.round(len / step));
    for (let i = 0; i < n; i++) {
      const ax = x1 + ((x2 - x1) * i) / n, ay = y1 + ((y2 - y1) * i) / n;
      const bx = x1 + ((x2 - x1) * (i + 1)) / n, by = y1 + ((y2 - y1) * (i + 1)) / n;
      const mx = (ax + bx) / 2 + out[0] * (r + rnd() * 3), my = (ay + by) / 2 + out[1] * (r + rnd() * 3);
      pts.push(`Q${mx.toFixed(1)},${my.toFixed(1)} ${bx.toFixed(1)},${by.toFixed(1)}`);
    }
  };
  const d = [`M2,2`];
  edge(2, 2, w - 2, 2, [0, -1]); edge(w - 2, 2, w - 2, hgt - 2, [1, 0]); edge(w - 2, hgt - 2, 2, hgt - 2, [0, 1]); edge(2, hgt - 2, 2, 2, [-1, 0]);
  return d.concat(pts).join(' ');
}

function markHeldRows() {
  const wrap = $('#schedule-wrap');
  $$('.cloud, .pencil-note', wrap).forEach((n) => n.remove());
  const wr = wrap.getBoundingClientRect();
  let noted = false;
  for (const tr of $$('tr.held', wrap)) {
    const cell = tr.querySelector('td.who');
    const last = Array.from(tr.children).filter((td) => td.offsetWidth).pop();
    if (!cell) continue;
    const a = cell.getBoundingClientRect(), b = last.getBoundingClientRect();
    const x = a.left - wr.left + wrap.scrollLeft - 6, y = a.top - wr.top + wrap.scrollTop + 2;
    const w = b.right - a.left - 4, hgt = a.height - 4;
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', 'cloud'); svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('width', w + 24); svg.setAttribute('height', hgt + 24);
    svg.style.left = `${x - 8}px`; svg.style.top = `${y - 8}px`;
    svg.setAttribute('viewBox', `-12 -12 ${w + 24} ${hgt + 24}`);
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    path.setAttribute('d', cloudPath(w, hgt, +tr.dataset.id + 7));
    svg.append(path);
    wrap.append(svg);
    if (!noted && tr.dataset.held === 'test') {
      // written across the widest stretch of empty cells in the row
      let best = null, start = null;
      for (const td of Array.from(tr.children).slice(3)) {
        if (!td.offsetWidth) continue;
        const r = td.getBoundingClientRect();
        if (td.querySelector('.status') || td.textContent.trim()) { start = null; continue; }
        if (start === null) start = r.left;
        if (!best || r.right - start > best.width) best = { left: start, width: r.right - start };
      }
      if (!best || best.width < 118) continue; // no room to write
      noted = true;
      const note = h('div.pencil-note', { 'aria-hidden': 'true' }, 'nobody is called', h('br'), entryById(+tr.dataset.id).person.label.slice(0, 14));
      const gl = best.left - wr.left + wrap.scrollLeft + 8;
      note.style.left = `${gl}px`;
      note.style.top = `${y + hgt / 2 - 24}px`;
      const u = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      u.setAttribute('width', '124'); u.setAttribute('height', '8');
      const up = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      up.setAttribute('d', 'M2,5 C26,2 50,7 76,4 S112,3 122,6');
      u.append(up); note.append(u);
      wrap.append(note);
    }
  }
}
