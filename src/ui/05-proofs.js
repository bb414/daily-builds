// ---------------------------------------------------------------- A3: proofs

function hexRgb(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex || '');
  const n = m ? parseInt(m[1], 16) : 0x14253d;
  return [(n >> 16 & 255) / 255, (n >> 8 & 255) / 255, (n & 255) / 255];
}
function canvasFont(font, size) {
  if (font === 'helvetica') return `400 ${size}px Helvetica, Arial, sans-serif`;
  if (font === 'helvetica-bold') return `700 ${size}px Helvetica, Arial, sans-serif`;
  if (font && font.startsWith('custom:')) return `400 ${size}px "YNH ${font.slice(7)}", Archivo, sans-serif`;
  return `${font === 'archivo-bold' ? 700 : 400} ${size}px Archivo, sans-serif`;
}

// Draw one person's text onto a rendered PDF page, where the real file will put it.
function drawPdfPerson(tpl, entry, page) {
  return async (ctx, scale, size) => {
    try { await document.fonts.load('700 20px Archivo'); await document.fonts.load('400 20px Archivo'); } catch (e) { /* fall back silently */ }
    const valueOf = M.personValue(S.run, S.plan, entry.person, entry.number);
    for (const b of (tpl.boxes || []).filter((x) => (x.page || 0) === page)) {
      const text = M.boxText(b, valueOf, columnsList());
      if (!text.trim()) continue;
      const metrics = metricsFor(b.font);
      const lay = M.layoutText(text, b, metrics);
      const [r, g, bl] = hexRgb(b.colour);
      ctx.fillStyle = `rgb(${r * 255},${g * 255},${bl * 255})`;
      ctx.font = canvasFont(b.font, lay.size * scale);
      for (const l of M.placeLines(lay, b, metrics)) ctx.fillText(l.text, l.x * scale, (size.h - l.y) * scale);
      if (!lay.fits) { ctx.strokeStyle = '#d8204c'; ctx.lineWidth = 2; ctx.setLineDash([6, 4]); ctx.strokeRect(b.x * scale, (size.h - b.y - b.h) * scale, b.w * scale, b.h * scale); ctx.setLineDash([]); }
    }
    if (tpl.form && tpl.form.length) {
      const values = M.formValues(S.run, S.plan, tpl, entry);
      for (const f of tpl.form.filter((x) => x.page === page && x.rect)) {
        const v = values[f.name];
        if (v === undefined || v === '' || v === false) continue;
        const [x, y, w, hh] = f.rect;
        const fs = Math.min(hh * 0.62, 18);
        ctx.fillStyle = '#14253d';
        ctx.font = canvasFont('archivo', fs * scale);
        const text = v === true ? '✓' : f.type === 'radio' ? `(${v})` : String(v);
        const tw = ctx.measureText(text).width / scale;
        ctx.fillText(text, (x + Math.max(2, (w - tw) / 2)) * scale, (size.h - y - hh / 2 + fs * 0.35) * scale);
      }
    }
  };
}

// The same value function with every value marked, for highlighting.
function markedValue(entry) {
  const base = M.personValue(S.run, S.plan, entry.person, entry.number);
  const f = (ref, row) => { const r = base(ref, row); return r.empty ? r : { text: MK.val + r.text + MK.end, empty: false }; };
  f.rows = base.rows; f.columns = base.columns;
  return f;
}

function proofDocx(tpl, entry) {
  if (tpl.hasNext) {
    const inc = includedEntries();
    const per = M.labelsPerSheet(tpl);
    const k = Math.floor(inc.findIndex((e) => e.id === entry.id) / per) * per;
    const slice = inc.slice(k, k + per);
    const base = M.mergeContext(S.run, S.plan, slice.map((e) => e.person), slice.map((e) => e.number));
    const ctx = Object.assign({}, base, { value: (ref) => { const r = base.value(ref); return r.empty ? r : { text: MK.val + r.text + MK.end, empty: false }; } });
    return { node: renderDocx(tpl, M.mergeDocxParts(tpl, ctx), { label: `${tpl.label}: the label sheet with ${entry.person.label}` }), problems: [] };
  }
  const parts = M.mergeDocxParts(tpl, displayCtx(entry));
  const text = [tpl.mainPath].concat(tpl.related).flatMap((path) => M.partText(parts[path]));
  const left = M.leftovers(text.map((t) => t.replace(/[\uE010-\uE015]/g, '')));
  return { node: renderDocx(tpl, parts, { label: `${tpl.label} for ${entry.person.label}` }), problems: left.length ? [`Still says ${left.join(', ')}: a placeholder that is not filled.`] : [] };
}

function renderA3(opts) {
  opts = opts || {};
  const picks = $('#proof-picks');
  const host = $('#proof');
  picks.replaceChildren();
  host.replaceChildren();
  if (!S.plan || !includedEntries().length) { host.append(h('p', !S.list ? 'The proofs appear here once there is a list.' : 'Nobody is in the run yet.')); return; }
  if (!S.plan.templates.length) { host.append(h('p', 'The proofs appear here once there is a letter.')); return; }
  const done = S.plan.proof.filter((p) => S.checked.has(p.id)).length;
  S.plan.proof.forEach((p, i) => {
    const e = entryById(p.id);
    const card = h('button.pick', { type: 'button', class: `pick${S.checked.has(p.id) ? ' checked' : ''}`, 'aria-pressed': S.proofId === p.id ? 'true' : 'false',
      onclick: () => { S.proofId = p.id; keepFocus(() => { renderA3({}); renderA2({}); }); } },
    h('i.tick', { 'aria-hidden': 'true' }), h('b', e.person.label), h('span', p.why + (S.checked.has(p.id) ? ', checked' : '')));
    if (opts.fan && !REDUCED) { card.classList.add('enter'); card.style.setProperty('--delay', `${i * 60}ms`); }
    picks.append(card);
  });
  const entry = entryById(S.proofId) || includedEntries()[0];
  const inc = includedEntries();
  const idx = inc.findIndex((e) => e.id === entry.id);
  const go = (d) => { const n = inc[(idx + d + inc.length) % inc.length]; S.proofId = n.id; keepFocus(() => renderA3({})); };
  host.append(h('div.proof-bar',
    h('span.who', entry.person.label),
    h('label.visually-hidden', { for: 'proof-person' }, 'Show the proofs for'),
    h('select#proof-person', { onchange: (e) => { S.proofId = +e.target.value; keepFocus(() => renderA3({})); } }, inc.map((e) => h('option', { value: e.id, selected: e.id === entry.id }, `${e.number}. ${e.person.label}${e.issues.some((i) => i.level === 'warn') ? '  (check)' : ''}`))),
    h('button.btn.quiet', { type: 'button', onclick: () => go(-1), 'aria-label': 'Previous person' }, 'Previous'),
    h('button.btn.quiet', { type: 'button', onclick: () => go(1), 'aria-label': 'Next person' }, 'Next')));
  const issues = entry.issues;
  const grid = h('div.proof-grid');
  const problems = [];
  const docs = S.plan.templates.filter((t) => t.kind !== 'email');
  for (const t of docs) {
    const cell = h('div');
    if (t.kind === 'pptx') cell.append(h('span.label', t.label), renderPptx(t, displayCtx(entry), `${t.label} for ${entry.person.label}`));
    else if (t.kind === 'docx') {
      try { const r = proofDocx(t, entry); problems.push(...r.problems); cell.append(h('span.label', t.hasNext ? `${t.label}, the sheet this person is on` : t.label), r.node); } catch (err) { cell.append(h('div.error-box', `${t.label}: ${err.message}`)); }
    } else {
      // every page that has something of this person's on it
      const used = new Set((t.boxes || []).map((b) => b.page || 0).concat((t.form || []).map((f) => f.page)));
      for (const page of used.size ? Array.from(used).sort((a, b) => a - b) : [0]) {
        cell.append(h('span.label', `${t.label}${t.pages.length > 1 ? `, page ${page + 1} of ${t.pages.length}` : ''}`), pdfPaper(t, page, { label: `${t.label} for ${entry.person.label}`, draw: drawPdfPerson(t, entry, page) }));
      }
    }
    grid.append(cell);
  }
  const emailTpl = S.plan.templates.find((t) => t.kind === 'email');
  if (emailTpl) {
    const msg = M.emailFor(S.run, S.plan, entry);
    const cell = h('div', h('span.label', 'Email draft'));
    if (msg) {
      const marked = M.renderEmail(emailTpl, markedValue(entry), columnsList());
      const files = entry.files.filter((f) => attachList(emailTpl).some((d) => d.id === f.template)).map((f) => f.name).concat(ownFilesFor(entry).map((f) => f.name));
      cell.append(emailCard({ to: msg.to || '(no address)', cc: msg.cc, subject: marked.subject, text: marked.text }, { label: `Email draft for ${entry.person.label}`, attachments: files }));
    }
    grid.append(cell);
  }
  const gaps = S.plan.issues.filter((i) => i.level === 'error' || i.code === 'template-warning').map((i) => ({ level: 'warn', text: i.text }));
  if (emailTpl) { const msg = M.emailFor(S.run, S.plan, entry); const left = msg ? M.leftovers([msg.subject, msg.text]) : []; if (left.length) problems.push(`The email still says ${left.join(', ')}: a placeholder that is not filled.`); }
  const all = gaps.concat(issues,problems.map((t) => ({ level: 'warn', text: t })));
  host.append(h('ul.proof-issues', { 'aria-label': `Things to check for ${entry.person.label}` }, all.length ? all.map((i) => h('li', { class: i.level }, i.text)) : h('li', 'Nothing to flag. Read it through once anyway.')));
  const isPick = S.plan.proof.some((p) => p.id === entry.id);
  if (isPick) {
    host.append(h('div.looks-right', h('button.btn', { type: 'button', onclick: () => {
      S.checked.add(entry.id);
      const next = S.plan.proof.find((p) => !S.checked.has(p.id));
      if (next) S.proofId = next.id;
      keepFocus(() => renderA3({}));
      renderTitleBlock();
      say(next ? `Checked. Next: ${entryById(next.id).person.label}.` : 'All three checked.');
    } }, S.checked.has(entry.id) ? 'Checked' : `${entry.person.label.split(' ')[0]}’s look right`),
    h('span.place-hint', { style: { marginLeft: '12px' } }, done === S.plan.proof.length ? 'All checked.' : done ? `${words(S.plan.proof.length - done)} still to look at` : 'none checked yet')));
  }
  host.append(grid);
}
