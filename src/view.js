/* VIEW START */
/*
  Paid right: the views. Each function takes the model (M) and the state and
  returns HTML as a string, so the same code renders the page in the browser
  and prerenders the sample into app/index.html at build time.
*/
(function (root) {
  'use strict';
  var V = {};

  function esc(s) { return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); }
  V.esc = esc;
  var WORD = { ok: 'Matches', close: 'Within £1', differs: 'Differs', missing: 'Missing', ask: 'Ask', info: 'Noted' };
  /* Verdicts are printed in the result column: problems get the red "**" flag a
     printout uses, questions a "?", and a match prints plainly (with "OK" where the
     column is too narrow for the word). */
  var MARK = { ok: 'OK', close: '~', differs: '**', missing: '**', ask: '?', info: '' };
  function stamp(v, text) { var mk = MARK[v] || ''; return '<span class="stamp ' + esc(v) + '">' + (mk ? '<span class="mk" aria-hidden="true">' + mk + '</span> ' : '') + '<span class="w">' + esc(text || WORD[v] || v) + '</span></span>'; }
  V.stamp = stamp;
  function plural(n, one, many) { return n + ' ' + (n === 1 ? one : (many || one + 's')); }
  V.plural = plural;

  /* The state the sample opens with. */
  V.sampleState = function (M, samples) {
    var built = M.buildProject(samples.setup, samples.files);
    var project = built.project;
    var an = M.analyse(project);
    var files = {};
    samples.files.forEach(function (f) { files[f.name] = f.text; });
    return { project: project, an: an, sample: true, ui: { view: 'payslips', slipId: defaultSlip(M, project, an), yearKey: an.currentYear, lastImport: built.reports, files: files, hoursJob: null, open: {} } };
  };
  function defaultSlip(M, project, an) {
    var worst = null, order = { differs: 4, missing: 3, ask: 2, close: 1, ok: 0, info: 0 };
    project.payslips.forEach(function (s) {
      var c = an.slips[s.id]; if (!c) return;
      if (!worst || (order[c.overall] || 0) > (order[an.slips[worst.id].overall] || 0) || ((order[c.overall] || 0) === (order[an.slips[worst.id].overall] || 0) && s.payDate > worst.payDate)) worst = s;
    });
    return worst ? worst.id : null;
  }
  V.defaultSlip = defaultSlip;

  V.renderAll = function (M, state) {
    return { who: V.who(M, state), lede: V.lede(M, state), summary: V.summary(M, state), steps: V.steps(M, state), views: { payslips: V.payslips(M, state), check: V.check(M, state), hours: V.hours(M, state), year: V.year(M, state), takeaway: V.takeaway(M, state) } };
  };

  V.who = function (M, state) {
    var p = state.project;
    if (state.sample) return 'Sample: <b>Jordan</b>, a student with two jobs (invented)';
    return '<b>' + esc(p.person.name || 'Your check') + '</b>: ' + plural(p.jobs.length, 'job') + ', ' + plural(p.payslips.length, 'payslip');
  };

  function unpaid(state) {
    var h = 0, m = 0, w = 0;
    state.an.jobs.forEach(function (jr) { jr.hours.rows.forEach(function (r) { if (r.gap > 0 && r.verdict === 'differs') { h += r.gap; m += r.owed || 0; } if (r.nmw && r.nmw.short) w += r.nmw.short; }); });
    return { hours: Math.round(h * 100) / 100, money: m, wage: w };
  }
  V.unpaid = unpaid;

  /* Figures set out like the totals page of a printout: a label, dot leaders, the
     figure, and a red "**" against anything that needs looking at. */
  function calcRow(l, v, o) {
    o = o || {};
    return '<p class="r' + (o.cls ? ' ' + o.cls : '') + '"><span class="l">' + l + '</span><span class="v num">' + v + '</span>' +
      (o.flag ? '<span class="fl"><span aria-hidden="true">**</span><span class="sr"> (needs looking at)</span></span>' : '<span class="fl" aria-hidden="true"></span>') + '</p>';
  }
  V.calcRow = calcRow;

  /* The run summary on the first screen: what was read and what the checks found. */
  V.summary = function (M, state) {
    var p = state.project, an = state.an, ys = an.years[an.currentYear], u = unpaid(state);
    var msgs = an.actions.filter(function (a) { return a.message; }).length;
    var out = '<h2 class="run-h" id="run-h">Run summary</h2><p class="run-as">' + (state.sample ? 'Sample, as at ' : 'As at ') + esc(M.niceDate(an.asOf)) + '</p><div class="run calc">';
    out += calcRow('Payslips read', String(p.payslips.length), { cls: 'read-row' }) + calcRow('Jobs', String(p.jobs.length), { cls: 'read-row' }) + calcRow('Shifts read', String(p.shifts.length), { cls: 'read-row' });
    out += calcRow('Payslips not adding up', String(an.counts.problems), { flag: an.counts.problems > 0, cls: 'sp' }) + calcRow('Payslips with a question', String(an.counts.asks));
    out += calcRow('Hours not paid', p.shifts.length ? esc(M.fmtHours(u.hours)) : 'no shifts', { flag: u.hours > 0 });
    if (u.hours > 0) out += calcRow('Pay missing for them', M.money(u.money), { flag: true });
    if (u.wage > 0) out += calcRow('Short of minimum wage', M.money(u.wage), { flag: true });
    if (ys) {
      var over = ys.overYear;
      out += calcRow('Tax taken by 5 April', M.money(ys.totals.projTax), { cls: 'sp' });
      out += calcRow('Less the tax you owe', M.money(ys.liabilityYear), { cls: 'less' });
      out += calcRow(over > 2000 ? 'Too much tax by 5 April' : over < -2000 ? 'Too little tax by 5 April' : 'Difference, within ' + M.money(2000), M.money(Math.abs(over)), { cls: 'tot', flag: Math.abs(over) > 2000 });
    }
    out += calcRow('Messages ready to send', String(msgs), { cls: 'sp' });
    out += '</div>';
    var act = an.counts.problems || u.hours > 0 || u.wage > 0 || (ys && Math.abs(ys.overYear) > 2000);
    if (p.payslips.length) out += '<p class="ink-stamp ' + (act ? 'red' : 'green') + '" aria-hidden="true">' + (act ? 'Action needed' : an.counts.asks ? 'Questions to ask' : 'All correct') + '</p>';
    return out;
  };

  /* The answer to "Is your pay right?": yes or no, by how much, and why, in that order. */
  V.lede = function (M, state) {
    var an = state.an, ys = an.years[an.currentYear], u = unpaid(state);
    function say(yn, fig, what, why, tone) {
      return '<p class="answer ' + tone + '"><span class="yn">' + yn + '</span> <strong class="fig num" style="--n:' + fig.length + '">' + fig + '</strong> <span class="what">' + what + '</span></p>' + (why ? '<p class="why">' + why + '</p>' : '');
    }
    var mostly = ys && ys.jobs.filter(function (j) { return j.code.valid && (j.code.kind === 'BR' || j.code.kind === '0T'); })[0];
    if (!state.project.payslips.length) return say('', 'Find out', 'by loading a payslip', 'Text copied from a PDF payslip, a payroll export or your own spreadsheet all work.', 'none');
    /* a second finding, said in a line rather than left for a later page */
    var also = u.money > 0 ? ' Your shifts also show <b>' + M.money(u.money) + '</b> of pay missing, for ' + M.fmtHours(u.hours) + ' worked but not paid.' : '';
    if (ys && ys.overYear > 2000) return say('No:', M.money(ys.overYear), 'too much tax by 5 April',
      (state.sample && mostly ? 'That is what the bar job\'s ' + esc(mostly.code.canonical) + ' tax code is on course to take, on the sample payslips.' : 'That is what your tax codes are on course to take, on these payslips.') + also, 'bad');
    if (ys && ys.overYear < -2000) return say('No:', M.money(-ys.overYear), 'too little tax by 5 April', 'Your tax codes are on course to take too little, and HMRC will want it back.' + also, 'bad');
    if (u.money > 0) return say('No:', M.money(u.money), 'of pay is missing', 'Your shifts come to ' + M.fmtHours(u.hours) + ' more than your payslips pay for.', 'bad');
    if (u.wage > 0) return say('No:', M.money(u.wage), 'below the minimum wage', 'That is how far your pay falls short of the minimum wage for your age.', 'bad');
    if (an.counts.problems) return say('No:', String(an.counts.problems), (an.counts.problems === 1 ? 'payslip does' : 'payslips do') + ' not add up', 'Open Check to see which lines, and by how much.', 'bad');
    return say('', 'Yes', 'as far as these payslips show', 'All ' + state.project.payslips.length + ' add up, line by line.' + (an.counts.asks ? ' ' + plural(an.counts.asks, 'question') + ' worth asking.' : ''), 'good');
  };

  var STEPS = [['payslips', 'Payslips'], ['check', 'Check'], ['hours', 'Hours'], ['year', 'Tax year'], ['takeaway', 'Take away']];
  V.steps = function (M, state) {
    var an = state.an, ys = an.years[an.currentYear], u = unpaid(state);
    var sub = {
      payslips: [plural(state.project.payslips.length, 'payslip') + ', ' + plural(state.project.jobs.length, 'job'), false],
      check: an.counts.problems ? [plural(an.counts.problems, 'to look at', 'to look at'), true] : an.counts.asks ? [plural(an.counts.asks, 'question'), false] : [state.project.payslips.length ? 'All add up' : 'Nothing yet', false],
      hours: u.hours > 0 ? [M.fmtHours(u.hours) + ' unpaid', true] : u.wage > 0 ? ['Below minimum wage', true] : [state.project.shifts.length ? 'Hours match' : 'No shifts yet', false],
      year: ys ? (ys.overYear > 2000 ? [M.money(ys.overYear) + ' too much', true] : ys.overYear < -2000 ? [M.money(-ys.overYear) + ' too little', true] : ['On track', false]) : ['No payslips yet', false],
      takeaway: [plural(an.actions.filter(function (a) { return a.message; }).length, 'message') + ' ready', false]
    };
    return STEPS.map(function (s, i) {
      var cur = (state.ui.view || 'payslips') === s[0];
      return '<a class="step" href="#' + s[0] + '" data-go="' + s[0] + '"' + (cur ? ' aria-current="true"' : '') + '><span class="n">0' + (i + 1) + '</span> <span class="t">' + s[1] + '</span><span class="s' + (sub[s[0]][1] ? ' bad' : '') + '">' + esc(sub[s[0]][0]) + '</span></a>';
    }).join('');
  };

  /* Each step opens like a page of a printed report: a running header, then the title. */
  function head(n, id, title, text, side, asAt) {
    return '<div class="view-head"><p class="kicker"><span class="k-run" aria-hidden="true">Paid right report</span><span class="k-part">Part ' + n + ' of 5</span>' + (asAt ? '<span class="k-date">As at ' + esc(asAt) + '</span>' : '') + '<span class="k-page" aria-hidden="true">Page 000' + n + '</span></p>' +
      '<div class="vh-main"><h2 id="h-' + id + '">' + title + '</h2>' + (text ? '<p>' + text + '</p>' : '') + '</div>' + (side ? '<div class="view-side">' + side + '</div>' : '') + '</div>';
  }
  function asAt(M, state) { return state.an && state.an.asOf ? M.niceDate(state.an.asOf) : ''; }

  function jobOptions(M, state, selected, extra) {
    var o = (extra || []).map(function (e) { return '<option value="' + esc(e[0]) + '"' + (selected === e[0] ? ' selected' : '') + '>' + esc(e[1]) + '</option>'; }).join('');
    return o + state.project.jobs.map(function (j) { return '<option value="' + esc(j.id) + '"' + (selected === j.id ? ' selected' : '') + '>' + esc(j.name) + '</option>'; }).join('');
  }
  V.jobOptions = jobOptions;

  /* ---------------------------------------------------------------- */
  /* 1. Payslips                                                      */
  /* ---------------------------------------------------------------- */
  V.payslips = function (M, state) {
    var p = state.project, an = state.an;
    var out = head(1, 'payslips', 'Your payslips', 'Bring them in as you have them: text copied out of a PDF, an export from your staff app, or your own spreadsheet. Add your shifts to check the hours too.', '', asAt(M, state));
    out += '<div class="intake">';
    out += '<div class="drop" id="drop" tabindex="0" role="button" aria-describedby="drop-hint" data-act="choose-files">' +
      '<p class="drop-title">Drop payslips, exports or shift files here</p>' +
      '<p class="drop-or"><span class="btn btn-ink">Choose files</span> <button type="button" class="btn btn-line" data-act="toggle-paste">Paste text</button> <button type="button" class="btn btn-line" data-act="toggle-type">Type one in</button></p>' +
      '<p class="hint" id="drop-hint">Reads .txt payslip text, .csv and .tsv tables in any column order, .ics calendars and saved checks. Files are read here and never uploaded.</p></div>';
    out += '<div class="import-report" id="import-report" aria-live="polite">' + V.importReport(M, state) + '</div>';
    out += '</div>';
    if (state.ui.earlier) out += '<p class="earlier-check"><b>Your last check is still here:</b> ' + plural(state.ui.earlier.payslips.length, 'payslip') + '. <button type="button" class="link-btn" data-act="reopen">Go back to it</button></p>';
    out += V.pastePanel(M, state) + V.typePanel(M, state);
    out += '<h3 class="small-h">Your jobs and you</h3><div class="setup-row">' + V.jobsPanel(M, state) + V.personPanel(M, state) + '</div>';
    out += V.ledger(M, state) + V.templates(M, state);
    return out;
  };

  V.importReport = function (M, state) {
    var reps = state.ui.lastImport || [];
    if (!reps.length) return '<p class="muted small">Nothing read yet. The sample is loaded so you can see how it works; drop your own files to replace it.</p>';
    var kinds = { 'payslip-text': 'payslip text', payslips: 'payslip table', shifts: 'timesheet', calendar: 'calendar', rota: 'rota lines', project: 'saved check', 'unknown-table': 'table', unknown: 'file' };
    var rows = reps.map(function (r) {
      var what = r.kind === 'payslip-text' || r.kind === 'payslips' ? plural(r.added, 'payslip') : r.kind === 'project' ? 'whole check' : plural(r.added, 'shift');
      var probs = (r.problems || []).concat((r.warnings || []).map(function (w) { return { row: 0, reason: w }; }));
      return '<li class="' + (probs.length ? 'has-probs' : '') + '"><span class="fname">' + esc(r.name) + '</span> <span class="muted small">' + esc(kinds[r.kind] || r.kind) + '</span> <span class="got num">' + esc(what) + '</span>' +
        (r.skipped ? ' <span class="muted small">(' + r.skipped + ' other calendar entries left out)</span>' : '') +
        (r.unused && r.unused.length ? '<p class="small muted">Columns not used: ' + esc(r.unused.join(', ')) + '. If one of them matters, pick what it holds under Columns.</p>' : '') +
        V.columnPicker(M, state, r) +
        (probs.length ? '<ul class="probs">' + probs.slice(0, 6).map(function (q) { return '<li>' + (q.row ? 'Row ' + q.row + ': ' : '') + esc(q.reason) + '</li>'; }).join('') + (probs.length > 6 ? '<li>and ' + (probs.length - 6) + ' more</li>' : '') + '</ul>' : '') + '</li>';
    }).join('');
    var total = reps.reduce(function (t, r) { return t + (r.problems ? r.problems.length : 0) + (r.warnings ? r.warnings.length : 0); }, 0);
    var slips = reps.reduce(function (t, r) { return t + (r.kind === 'payslip-text' || r.kind === 'payslips' || r.kind === 'project' ? (r.added || 0) : 0); }, 0);
    var shifts = reps.reduce(function (t, r) { return t + (r.kind === 'shifts' || r.kind === 'calendar' || r.kind === 'rota' ? (r.added || 0) : 0); }, 0);
    var sum = '<p class="read-sum">' + (state.sample ? 'Sample: ' : 'Read ') + plural(reps.length, 'file') + ': <b>' + plural(slips, 'payslip') + '</b>' + (shifts ? ' and <b>' + plural(shifts, 'shift') + '</b>' : '') + '.</p>' +
      (total ? '<p class="small muted">' + plural(total, 'row') + ' could not be used; the reasons are below.' + (slips + shifts ? ' Everything else was read.' : '') + '</p>' : '<p class="small muted">Every row was read.</p>');
    if (reps.length <= 3) return '<h3 class="small-h">What was read</h3>' + sum + '<ul class="reads">' + rows + '</ul>';
    var withProbs = reps.filter(function (r) { return (r.problems || []).length || (r.warnings || []).length; }).length;
    return '<h3 class="small-h">What was read</h3>' + sum + '<details class="reads-more"' + (withProbs && !state.sample ? ' open' : '') + '><summary>Each file (' + reps.length + ')</summary><ul class="reads">' + rows + '</ul></details>';
  };

  /* For tables: what each column was taken to be, with a picker to change it. */
  V.columnPicker = function (M, state, r) {
    if (!r.columns || !r.columns.length || !(state.ui.files || {})[r.name]) return '';
    var kind = r.kind === 'shifts' ? 'shifts' : 'payslips';
    var names = M.COLUMN_NAMES[kind];
    var used = r.columns.filter(function (c) { return c.key; }).length;
    var open = r.needsMapping || state.ui.open['cols:' + r.name];
    var fid = 'c' + String(r.name).replace(/[^a-z0-9]/gi, '').slice(0, 24);
    var out = '<details class="cols"' + (open ? ' open' : '') + '><summary data-act="toggle-cols" data-file="' + esc(r.name) + '">' + (r.needsMapping ? 'Pick what each column holds' : 'Columns: ' + used + ' of ' + r.columns.length + ' used') + '</summary>';
    out += '<div class="cols-grid"><div class="field"><label class="f" for="' + fid + '-kind">This table holds</label><select id="' + fid + '-kind" data-act="table-kind" data-file="' + esc(r.name) + '">' + opts([['payslips', 'Payslips'], ['shifts', 'Shifts']], kind) + '</select></div>';
    r.columns.forEach(function (c, i) {
      out += '<div class="field"><label class="f" for="' + fid + '-' + i + '">' + esc(c.name || 'Column ' + (i + 1)) + '</label><select id="' + fid + '-' + i + '" data-act="col-key" data-file="' + esc(r.name) + '" data-col="' + i + '" aria-label="What the column ' + esc(c.name || 'Column ' + (i + 1)) + ' holds">' + opts([['', 'Not used']].concat(names), c.key || '') + '</select></div>';
    });
    return out + '</div></details>';
  };

  V.pastePanel = function (M, state) {
    if (!state.ui.open.paste) return '';
    return '<div class="card panel-open" id="paste-panel"><h3>Paste a payslip, a table or rota lines</h3><p class="small muted">Open your payslip PDF, select all, copy and paste here. Tables copied from a spreadsheet and lines like <span class="mono">Fri 20 Nov 18:00-00:30 (30 min break)</span> work too.</p>' +
      '<label class="f" for="paste-text">Text</label><textarea id="paste-text" spellcheck="false">' + esc(state.ui.unread || '') + '</textarea>' +
      '<div class="row-fields"><div class="field"><label class="f" for="paste-job">Which job is it from?</label><select id="paste-job">' + jobOptions(M, state, '', [['', 'Work it out from the text'], ['new', 'A new job']]) + '</select></div>' +
      '<div class="field actions-end"><button type="button" class="btn btn-ink" data-act="read-paste">Read it</button> <button type="button" class="link-btn" data-act="toggle-paste">Close</button></div></div></div>';
  };

  V.typePanel = function (M, state) {
    if (!state.ui.open.type) return '';
    function f(id, label, type, hint, val) { return '<div class="field"><label class="f" for="t-' + id + '">' + label + '</label><input id="t-' + id + '" type="' + (type || 'text') + '" inputmode="' + (type === 'date' ? '' : 'decimal') + '"' + (val ? ' value="' + esc(val) + '"' : '') + '>' + (hint ? '<p class="hint">' + hint + '</p>' : '') + '</div>'; }
    return '<div class="card panel-open" id="type-panel"><h3>Type a payslip in</h3><p class="small muted">Copy the figures from your payslip. Leave a box empty if the line is not on it.</p>' +
      '<div class="form-grid">' +
      '<div class="field"><label class="f" for="t-job">Job</label><select id="t-job">' + jobOptions(M, state, state.project.jobs[0] && state.project.jobs[0].id, [['new', 'A new job']]) + '</select></div>' +
      f('date', 'Pay date', 'date') + f('code', 'Tax code', 'text', 'For example 1257L, BR or 1257L M1') +
      f('hours', 'Hours paid') + f('rate', 'Hourly rate (£)') + f('gross', 'Gross pay (£)', 'text', 'Leave empty to use hours × rate') +
      f('tax', 'Tax (£)', 'text', 'A refund is a minus figure') + f('ni', 'National Insurance (£)') + f('sl', 'Student loan (£)') + f('pension', 'Pension (£)') + f('other', 'Other deductions (£)') + f('net', 'Take-home pay (£)') +
      '</div><div class="actions-end"><button type="button" class="btn btn-ink" data-act="add-typed">Add payslip</button> <button type="button" class="link-btn" data-act="toggle-type">Close</button></div></div>';
  };

  V.ledger = function (M, state) {
    var p = state.project, an = state.an;
    if (!p.payslips.length) return '<div class="empty"><h3>No payslips yet</h3><p>Drop a file above, paste a payslip or type one in. Or <button type="button" class="link-btn" data-act="load-sample">reload the sample</button>.</p></div>';
    var out = '<h3 class="small-h">Every payslip, newest first</h3><div class="ledgers">';
    p.jobs.forEach(function (job) {
      var slips = p.payslips.filter(function (s) { return s.jobId === job.id; }).sort(function (a, b) { return (a.payDate || '') > (b.payDate || '') ? -1 : 1; });
      if (!slips.length) return;
      out += '<div class="ledger"><h4>' + esc(job.name) + ' <span class="muted small">' + esc(M.FREQ[job.freq].label) + ', ' + plural(slips.length, 'payslip') + '</span></h4><div class="table-wrap"><table><thead><tr><th scope="col">Paid</th><th scope="col" class="opt">Period</th><th scope="col" class="num">Gross</th><th scope="col" class="num">Tax</th><th scope="col" class="num opt">NI</th><th scope="col" class="num opt">Take-home</th><th scope="col">Result</th></tr></thead><tbody>';
      var all = state.ui.open['all:' + job.id];
      var LATEST = 8;
      /* older rows that raise nothing are folded away on screen and still printed */
      var flagged = function (r) { return r === 'differs' || r === 'missing' || r === 'ask'; };
      slips.forEach(function (s, i) {
        var older = !all && i >= LATEST && !flagged((an.slips[s.id] || {}).overall);
        if (older && i >= 26) return;
        var c = an.slips[s.id] || {};
        var sel = state.ui.slipId === s.id;
        out += '<tr class="pick' + (sel ? ' sel' : '') + (older ? ' older' : '') + '" data-slip="' + esc(s.id) + '" tabindex="0" aria-label="Check the payslip paid ' + esc(M.niceDate(s.payDate)) + '"><td class="nw">' + esc(M.niceDate(s.payDate)) + '</td><td class="muted opt nw">' + esc(c.period ? (c.freq === 'monthly' ? 'Month ' : 'Week ') + c.period : '') + '</td>' +
          '<td class="num">' + M.money(M.slipGross(s)) + '</td><td class="num">' + M.money(M.itemAmount(s, 'tax') || 0) + '</td><td class="num opt">' + M.money(M.itemAmount(s, 'ni') || 0) + '</td><td class="num opt">' + M.money(s.totals.net) + '</td><td>' + stamp(c.overall || 'info') + '</td></tr>';
      });
      out += '</tbody></table></div>';
      if (slips.length > LATEST) out += '<p class="small"><button type="button" class="link-btn" data-act="show-all" data-key="all:' + esc(job.id) + '">' + (all ? 'Show the latest only' : 'Show all ' + slips.length + ' payslips') + '</button></p>';
      out += '</div>';
    });
    out += '</div>';
    var orphan = p.payslips.filter(function (s) { return !M.jobById(p, s.jobId); });
    if (orphan.length) out += '<p class="small">' + plural(orphan.length, 'payslip') + ' not in a job.</p>';
    return out;
  };

  var FREQ_OPTS = [['weekly', 'Weekly'], ['fortnightly', 'Fortnightly'], ['fourweekly', 'Every four weeks'], ['monthly', 'Monthly']];
  var PLAN_OPTS = [['none', 'No student loan'], ['plan1', 'Plan 1'], ['plan2', 'Plan 2'], ['plan4', 'Plan 4 (Scotland)'], ['plan5', 'Plan 5 (started 2023 or later, England)']];
  function opts(list, val) { return list.map(function (o) { return '<option value="' + esc(o[0]) + '"' + (String(val) === String(o[0]) ? ' selected' : '') + '>' + esc(o[1]) + '</option>'; }).join(''); }
  V.opts = opts;

  V.jobsPanel = function (M, state) {
    var p = state.project;
    var out = '';
    if (!p.jobs.length) return '<p class="muted small">Jobs appear here as payslips are read.</p>';
    p.jobs.forEach(function (j) {
      var code = M.parseTaxCode(j.code);
      var open = state.ui.open['job:' + j.id];
      var pen = j.pension && j.pension.status !== 'none' ? (j.pension.eePct + '% pension') : 'no pension';
      out += '<div class="job card">' +
        '<div class="job-top"><div><h4>' + esc(j.name) + '</h4><p class="small muted">' + esc(M.FREQ[j.freq].label) + ', code <span class="mono">' + esc(code.valid ? code.canonical : j.code) + '</span>, NI letter ' + esc(j.niLetter) + (j.rate ? ', ' + M.money(j.rate) + ' an hour' : '') + ', ' + esc(pen) + '</p></div>' +
        '<button type="button" class="btn btn-line btn-small" data-act="toggle-job" data-job="' + esc(j.id) + '" aria-expanded="' + (open ? 'true' : 'false') + '">' + (open ? 'Done' : 'Edit') + '</button></div>';
      if (open) out += V.jobForm(M, state, j);
      out += '</div>';
    });
    return out;
  };

  V.jobForm = function (M, state, j) {
    var pid = 'j-' + j.id + '-';
    function fld(key, label, inner, hint) { return '<div class="field"><label class="f" for="' + pid + key + '">' + label + '</label>' + inner + (hint ? '<p class="hint">' + hint + '</p>' : '') + '</div>'; }
    var pen = j.pension || {};
    var lagLabel = j.freq === 'monthly' ? 'Hours counted' : 'Days between the end of the pay week and payday';
    var monthBasis = j.monthBasis || 'calendar';
    var cutoff = /^cutoff:(\d+)$/.exec(monthBasis);
    return '<div class="job-form form-grid" data-job="' + esc(j.id) + '">' +
      fld('name', 'Name', '<input type="text" id="' + pid + 'name" data-jobfield="name" value="' + esc(j.name) + '">') +
      fld('freq', 'Paid', '<select id="' + pid + 'freq" data-jobfield="freq">' + opts(FREQ_OPTS, j.freq) + '</select>') +
      fld('code', 'Tax code (from your latest payslip or the HMRC app)', '<input type="text" id="' + pid + 'code" data-jobfield="code" value="' + esc(j.code) + '" autocapitalize="characters">', M.explainCode(M.parseTaxCode(j.code), state.an.currentYear)[0]) +
      fld('ni', 'NI letter', '<select id="' + pid + 'ni" data-jobfield="niLetter">' + opts(Object.keys(M.NI_LETTERS).map(function (k) { return [k, k + ': ' + M.NI_LETTER_NOTES[k]]; }), j.niLetter) + '</select>', 'Used when a payslip does not print its own letter; payslips that do are checked with theirs.') +
      fld('rate', 'Hourly rate (£), if paid by the hour', '<input type="text" inputmode="decimal" id="' + pid + 'rate" data-jobfield="rate" value="' + (j.rate ? (j.rate / 100).toFixed(2) : '') + '">') +
      fld('plan', 'Student loan taken here', '<select id="' + pid + 'plan" data-jobfield="plan">' + opts([['none', 'Use my details (below)']].concat(PLAN_OPTS.slice(1)), j.plan) + '</select>') +
      fld('pension', 'Workplace pension', '<select id="' + pid + 'pension" data-jobfield="pension.status">' + opts([['none', 'Not in it'], ['enrolled', 'In it']], pen.status || 'none') + '</select>') +
      (pen.status && pen.status !== 'none' ?
        fld('pct', 'You pay (% of pay)', '<input type="text" inputmode="decimal" id="' + pid + 'pct" data-jobfield="pension.eePct" value="' + esc(pen.eePct) + '">') +
        fld('basis', 'Worked out on', '<select id="' + pid + 'basis" data-jobfield="pension.basis">' + opts([['qualifying', 'Qualifying earnings (the usual)'], ['full', 'All pay'], ['basic', 'Basic pay only']], pen.basis) + '</select>') +
        fld('method', 'Tax relief', '<select id="' + pid + 'method" data-jobfield="pension.method">' + opts([['net', 'Net pay (taken before tax)'], ['ras', 'Relief at source (80% taken after tax)'], ['sacrifice', 'Salary sacrifice']], pen.method) + '</select>') : '') +
      (j.freq === 'monthly'
        ? fld('basis2', 'Hours paid each month', '<select id="' + pid + 'basis2" data-jobfield="monthBasis">' + opts([['calendar', 'The month you are paid in'], ['previous', 'The month before'], ['cutoff:15', 'Up to the 15th'], ['cutoff:20', 'Up to the 20th'], ['cutoff:25', 'Up to the 25th']].concat(cutoff && [15, 20, 25].indexOf(+cutoff[1]) < 0 ? [[monthBasis, 'Up to the ' + cutoff[1] + 'th']] : []), monthBasis) + '</select>', 'Used to match your shifts to each payslip when the payslip does not print its dates.')
        : fld('lag', lagLabel, '<input type="number" min="0" max="35" id="' + pid + 'lag" data-jobfield="payLag" value="' + esc(j.payLag) + '">', 'For example 5 when a Monday to Sunday week is paid on the Friday after.')) +
      fld('holiday', 'Holiday', '<select id="' + pid + 'holiday" data-jobfield="holiday">' + opts([['unknown', 'Not sure'], ['accrued', 'I build it up and take paid days off'], ['rolled-up', 'Paid as an extra 12.07% on each payslip'], ['salaried', 'Fixed days a year (salaried)']], j.holiday) + '</select>') +
      '<div class="field full"><button type="button" class="link-btn danger" data-act="remove-job" data-job="' + esc(j.id) + '">Remove this job and its payslips</button></div>' +
      '</div>';
  };

  V.personPanel = function (M, state) {
    var p = state.project.person;
    var open = state.ui.open.person;
    var age = p.dob ? M.ageOn(p.dob, state.an.asOf) : null;
    var summary = [age != null ? 'aged ' + age : 'age not set', p.region === 'S' ? 'Scottish taxpayer' : p.region === 'C' ? 'Welsh taxpayer' : 'England or Northern Ireland', p.studying ? 'studying' : 'not studying', M.LOAN_LABEL[p.loanPlan || 'none']].join(', ');
    var out = '<div class="person card"><div class="job-top"><div><h4>About you</h4><p class="small muted">' + esc(summary) + '</p></div><button type="button" class="btn btn-line btn-small" data-act="toggle-person" aria-expanded="' + (open ? 'true' : 'false') + '">' + (open ? 'Done' : 'Edit') + '</button></div>';
    if (open) {
      out += '<div class="form-grid">' +
        '<div class="field"><label class="f" for="p-name">Name for messages (optional)</label><input type="text" id="p-name" data-personfield="name" value="' + esc(p.name) + '"></div>' +
        '<div class="field"><label class="f" for="p-dob">Date of birth</label><input type="date" id="p-dob" data-personfield="dob" value="' + esc(p.dob || '') + '"><p class="hint">Sets your minimum wage band and NI letter checks. Kept only in this page and your saved file.</p></div>' +
        '<div class="field"><label class="f" for="p-region">Where you live</label><select id="p-region" data-personfield="region">' + opts([['rUK', 'England or Northern Ireland'], ['S', 'Scotland'], ['C', 'Wales']], p.region || 'rUK') + '</select></div>' +
        '<div class="field"><label class="f" for="p-plan">Student loan</label><select id="p-plan" data-personfield="loanPlan">' + opts(PLAN_OPTS, p.loanPlan || 'none') + '</select></div>' +
        '<div class="field full"><label class="check"><input type="checkbox" id="p-studying" data-personfield="studying"' + (p.studying ? ' checked' : '') + '> I am still studying (student loan repayments are not due yet)</label></div>' +
        '<div class="field"><label class="f" for="p-other">Other taxable income this year (£)</label><input type="text" inputmode="decimal" id="p-other" data-personfield="otherIncome" value="' + (p.otherIncome ? (p.otherIncome / 100).toFixed(2) : '') + '"><p class="hint">Not from these jobs: for example a taxable bursary or self-employed profit.</p></div>' +
        '</div>';
    }
    return out + '</div>';
  };

  V.templates = function (M, state) {
    return '<div class="templates"><h3 class="small-h">Templates</h3><p class="small">If your payroll has no export, fill in <button type="button" class="link-btn" data-act="template" data-file="payslips-template.csv">the payslip template</button> or <button type="button" class="link-btn" data-act="template" data-file="shifts-template.csv">the shifts template</button> in any spreadsheet and drop it above. Column names do not have to match exactly.</p></div>';
  };

  /* ---------------------------------------------------------------- */
  /* 2. Check one payslip                                             */
  /* ---------------------------------------------------------------- */
  V.check = function (M, state) {
    var p = state.project, an = state.an;
    var slip = p.payslips.filter(function (s) { return s.id === state.ui.slipId; })[0] || p.payslips[0];
    var out = head(2, 'check', 'Line by line', 'Each line on the payslip, set against what HMRC\'s own rules give for your tax code, NI letter, loan plan and pension. Open a line to see the working.', '', asAt(M, state));
    if (!slip) return out + '<div class="empty"><p>Load a payslip to check it.</p></div>';
    var job = M.jobById(p, slip.jobId) || M.newJob({ name: slip.employer || 'Unknown job' });
    var c = an.slips[slip.id];
    var all = p.payslips.slice().sort(function (a, b) { return (a.payDate || '') < (b.payDate || '') ? -1 : 1; });
    var idx = all.indexOf(slip);
    out += '<div class="picker"><button type="button" class="btn btn-line btn-small" data-act="slip-step" data-step="-1"' + (idx <= 0 ? ' disabled' : '') + ' aria-label="Earlier payslip">\u2039<span class="long"> Earlier</span></button>' +
      '<label class="sr" for="slip-pick">Payslip</label><select id="slip-pick" data-act="slip-pick">' + all.map(function (s) {
        var j = M.jobById(p, s.jobId); var cc = an.slips[s.id];
        return '<option value="' + esc(s.id) + '"' + (s === slip ? ' selected' : '') + '>' + esc(M.niceDate(s.payDate) + ', ' + (j ? j.name : s.employer || '') + (cc && (cc.overall === 'differs' || cc.overall === 'missing') ? ' (differs)' : cc && cc.overall === 'ask' ? ' (question)' : '')) + '</option>';
      }).join('') + '</select>' +
      '<button type="button" class="btn btn-line btn-small" data-act="slip-step" data-step="1"' + (idx >= all.length - 1 ? ' disabled' : '') + ' aria-label="Later payslip"><span class="long">Later </span>\u203a</button></div>';
    var problems = c.lines.filter(function (l) { return l.verdict === 'differs' || l.verdict === 'missing'; });
    var asks = c.lines.filter(function (l) { return l.verdict === 'ask'; });
    var lead = problems.length ? plural(problems.length, 'line') + ' on this payslip ' + (problems.length === 1 ? 'does' : 'do') + ' not match: ' + problems.map(function (l) { return l.label.toLowerCase(); }).join(', ') + '.'
      : asks.length ? 'Everything adds up. ' + (asks.length === 1 ? 'One thing is' : asks.length + ' things are') + ' worth asking about: ' + asks.map(function (l) { return l.label.replace(/^Tax code /, 'tax code ').replace(/^(\w)/, function (x) { return x.toLowerCase(); }); }).join(', ') + '.'
      : 'Every line on this payslip adds up.';
    out += '<p class="verdict-lead ' + (problems.length ? 'bad' : asks.length ? 'ask' : 'good') + '">' + esc(lead) + '</p>';
    out += '<div class="grid-2 check-grid"><div>' + V.slipCard(M, state, slip, job, c) + '</div><div class="stack">' + V.readPanel(M, state, slip, job, c) + '</div></div>';
    return out;
  };

  V.slipCard = function (M, state, slip, job, c) {
    var out = '<article class="slip card" aria-label="Payslip paid ' + esc(M.niceDate(slip.payDate)) + '">';
    out += '<header class="slip-head"><div><h3>' + esc(job.name) + '</h3><p class="small muted">Paid ' + esc(M.niceDate(slip.payDate, { day: true })) + (c.period ? ', ' + (c.freq === 'monthly' ? 'month ' : 'week ') + c.period + ' of ' + esc(c.yearKey) : '') + '</p></div>' +
      '<dl class="slip-meta"><div><dt>Code</dt><dd class="mono">' + esc(slip.code || job.code) + '</dd></div><div><dt>NI</dt><dd class="mono">' + esc(slip.niLetter || job.niLetter) + '</dd></div><div><dt>Result</dt><dd>' + stamp(c.overall) + '</dd></div></dl></header>';
    out += '<div class="table-wrap"><table class="lines"><thead><tr><th scope="col">Line</th><th scope="col" class="num">Payslip</th><th scope="col" class="num">Should be</th><th scope="col">Result</th></tr></thead><tbody>';
    c.lines.forEach(function (l, i) {
      var key = slip.id + ':' + i;
      var open = state.ui.open['line:' + key] || ((l.verdict === 'differs' || l.verdict === 'missing') && state.ui.open['line:' + key] !== false);
      out += '<tr class="line ' + esc(l.verdict) + ' ln-' + esc(l.key) + '"><th scope="row"><button type="button" class="line-btn" data-act="toggle-line" data-key="' + esc(key) + '" aria-expanded="' + (open ? 'true' : 'false') + '">' + esc(l.label) + '</button></th>' +
        '<td class="num">' + (l.shown == null ? (l.expected == null ? '' : '<span class="muted">none</span>') : M.money(l.shown)) + '</td><td class="num">' + (l.expected == null ? '' : M.money(l.expected)) + '</td><td>' + stamp(l.verdict) + '</td></tr>';
      if (open) out += '<tr class="working"><td colspan="4"><ul>' + (l.explain || []).map(function (e) { return '<li>' + esc(e) + '</li>'; }).join('') + '</ul>' + (l.cause ? '<p class="cause">' + esc(l.cause) + '</p>' : '') + (l.key === 'other' ? V.deductionKind(M, state, job, l) : '') + '</td></tr>';
    });
    out += '</tbody></table></div>';
    if (c.notes && c.notes.length) out += '<ul class="slip-notes">' + c.notes.map(function (n) { return '<li>' + esc(n) + '</li>'; }).join('') + '</ul>';
    return out + '</article>';
  };

  V.deductionKind = function (M, state, job, l) {
    var k = (job.deductionKinds || {})[String(l.deductionLabel || '').toLowerCase().trim()] || 'ask';
    return '<div class="seg" role="group" aria-label="What is this deduction for?"><span class="small">This deduction is for:</span> ' + [['personal', 'Something I bought for myself'], ['work', 'Something I need for the job'], ['ask', 'Not sure']].map(function (o) {
      return '<button type="button" class="chip' + (k === o[0] ? ' on' : '') + '" aria-pressed="' + (k === o[0]) + '" data-act="ded-kind" data-job="' + esc(job.id) + '" data-label="' + esc(l.deductionLabel) + '" data-kind="' + o[0] + '">' + o[1] + '</button>';
    }).join(' ') + '</div>';
  };

  V.readPanel = function (M, state, slip, job, c) {
    var out = '';
    var src = slip.source || {};
    out += '<div class="read card ruled"><h3 class="small-h">Where it came from</h3><p class="small">' + esc(src.kind === 'text' ? 'Payslip text' : src.kind === 'csv' ? 'Table' : 'Typed in') + (src.kind === 'text' || src.kind === 'csv' ? ': <span class="mono">' + esc(src.name || '') + (src.row ? ', row ' + src.row : '') + '</span>' : '') + '</p>';
    var reads = (slip.read || []).filter(function (r) { return r.field !== 'niNumber'; });
    if (reads.length) {
      out += '<details class="reads-detail"><summary>What was read from each line (' + reads.length + ')</summary><ul class="read-lines">' + reads.map(function (r) {
        return '<li><span class="mono small">' + esc(r.line.slice(0, 80)) + '</span><span class="small muted"> → ' + esc(fieldName(r.field)) + '</span></li>';
      }).join('') + '</ul></details>';
    }
    if ((slip.read || []).some(function (r) { return r.field === 'niNumber'; })) out += '<p class="small muted">A National Insurance number was on the payslip. It was ignored and is not kept.</p>';
    if (slip.warnings && slip.warnings.length) out += '<ul class="probs">' + slip.warnings.map(function (w) { return '<li>' + esc(w) + '</li>'; }).join('') + '</ul>';
    out += '</div>';
    /* Correct a figure */
    var open = state.ui.open['fix:' + slip.id];
    out += '<div class="fix"><button type="button" class="btn btn-line btn-small" data-act="toggle-fix" data-slip="' + esc(slip.id) + '" aria-expanded="' + (open ? 'true' : 'false') + '">' + (open ? 'Close corrections' : 'Correct a figure on this payslip') + '</button>';
    if (open) {
      function f(key, label, val) { return '<div class="field"><label class="f" for="fx-' + key + '">' + label + '</label><input type="text" id="fx-' + key + '" data-fix="' + key + '" value="' + esc(val) + '"></div>'; }
      out += '<div class="form-grid fix-form" data-slip="' + esc(slip.id) + '">' +
        '<div class="field"><label class="f" for="fx-job">Job</label><select id="fx-job" data-fix="jobId">' + jobOptions(M, state, slip.jobId) + '</select></div>' +
        f('payDate', 'Pay date', slip.payDate || '') + f('code', 'Tax code', slip.code || '') + f('niLetter', 'NI letter', slip.niLetter || '') + f('period', 'Tax period (week or month number)', slip.period || '') +
        f('gross', 'Gross pay', M.plain(M.slipGross(slip))) + f('tax', 'Tax', M.plain(M.itemAmount(slip, 'tax'))) + f('ni', 'National Insurance', M.plain(M.itemAmount(slip, 'ni'))) +
        f('sl', 'Student loan', M.plain(M.itemAmount(slip, 'sl'))) + f('pension', 'Pension', M.plain(M.itemAmount(slip, 'pension'))) + f('net', 'Take-home pay', M.plain(slip.totals.net)) +
        f('ytdTaxable', 'Taxable pay to date', M.plain(slip.ytd.taxable)) + f('ytdTax', 'Tax to date', M.plain(slip.ytd.tax)) +
        '<div class="field full"><button type="button" class="btn btn-ink btn-small" data-act="apply-fix" data-slip="' + esc(slip.id) + '">Recheck with these figures</button> <button type="button" class="link-btn danger" data-act="remove-slip" data-slip="' + esc(slip.id) + '">Remove this payslip</button></div></div>';
    }
    out += '</div>';
    /* The tax code, explained */
    var code = M.parseTaxCode(slip.code || job.code);
    out += '<div class="code-explain"><h3 class="small-h">Your code, ' + esc(code.valid ? code.canonical : (slip.code || job.code)) + '</h3>' + M.explainCode(code, c.yearKey).map(function (t) { return '<p class="small">' + esc(t) + '</p>'; }).join('') + '</div>';
    return out;
  };
  function fieldName(f) {
    var n = { payDate: 'pay date', period: 'tax period', periodStart: 'period start', periodEnd: 'period end', code: 'tax code', niLetter: 'NI letter', freq: 'pay frequency', employer: 'employer', taxYear: 'tax year',
      gross: 'gross pay', net: 'take-home pay', deductions: 'total deductions', taxablePay: 'taxable pay', niablePay: 'pay for NI',
      'ytd.taxable': 'taxable pay to date', 'ytd.tax': 'tax to date', 'ytd.gross': 'gross to date', 'ytd.ni': 'NI to date', 'ytd.pension': 'pension to date', 'ytd.sl': 'student loan to date', 'ytd.niable': 'NI pay to date', 'ytd.net': 'net to date' };
    if (n[f]) return n[f];
    var m = /^(pay|ded|add|er)\.(.*)$/.exec(f);
    if (m) return ({ pay: 'pay line', ded: 'deduction', add: 'addition', er: 'employer only' })[m[1]] + ': ' + m[2];
    return f;
  }

  /* ---------------------------------------------------------------- */
  /* 3. Hours                                                         */
  /* ---------------------------------------------------------------- */
  /* On a phone, detail that backs up the answer folds away under a line saying what it holds. */
  function phoneFold(state, key, summary, body) {
    if (!state.ui.phone) return body;
    return '<details class="advanced phone-fold" data-fold="' + esc(key) + '"' + (state.ui.open[key] ? ' open' : '') + '><summary>' + summary + '</summary>' + body + '</details>';
  }

  V.hours = function (M, state) {
    var p = state.project, an = state.an;
    var u = unpaid(state);
    var out = head(3, 'hours', 'Hours worked, hours paid', 'Your shifts set against the hours on each payslip, with the minimum wage for your age and the holiday you have built up.', '', asAt(M, state));
    if (!p.shifts.length) out += '<div class="empty"><p>No shifts loaded yet. Drop a timesheet export or a calendar file on the Payslips step, or paste rota lines below.</p></div>';
    else if (u.hours > 0 || u.wage > 0) out += '<p class="verdict-lead bad">' + (u.hours > 0 ? '<span class="big num">' + M.money(u.money) + '</span> missing: ' + M.fmtHours(u.hours) + ' worked but not paid.' : '') + (u.wage > 0 ? (u.hours > 0 ? '<br>' : '') + '<span class="big num">' + M.money(u.wage) + '</span> short of the minimum wage.' : '') + '</p>';
    else out += '<p class="verdict-lead good">Every payslip with shifts loaded pays the hours you worked.</p>';
    /* a job with hours missing comes first */
    var short = function (jr) { return jr.hours.rows.some(function (r) { return r.verdict === 'differs'; }) ? 0 : 1; };
    an.jobs.slice().sort(function (x, y) { return short(x) - short(y); }).forEach(function (jr) {
      var job = jr.job, h = jr.hours;
      var rows = h.rows.filter(function (r) { return r.paid != null || r.worked != null; });
      if (!rows.length) return;
      out += '<section class="hours-job"><div class="hj-head"><h3>' + esc(job.name) + '</h3><p class="small muted">' + plural(h.shifts.length, 'shift') + ' loaded' + (h.notYetPaid.length ? ', ' + plural(h.notYetPaid.length, 'shift') + ' after the last payslip (not paid yet)' : '') + '</p></div>';
      var flagged = function (x) { return x.verdict === 'differs' || x.verdict === 'missing' || x.verdict === 'ask'; };
      var problem = rows.some(flagged), before = out;
      out = V.hoursChart(M, state, job, rows);
      out += '<div class="table-wrap"><table class="hours-table"><thead><tr><th scope="col">Dates worked</th><th scope="col" class="opt">Paid on</th><th scope="col" class="num opt">Shifts</th><th scope="col" class="num">Worked</th><th scope="col" class="num">Paid</th><th scope="col" class="num opt">Per hour</th><th scope="col">Result</th></tr></thead><tbody>';
      var noShifts = rows.filter(function (r) { return r.worked == null; });
      var showAll = state.ui.open['noshift:' + job.id] || noShifts.length === rows.length;
      var hall = state.ui.open['hall:' + job.id], HLATEST = state.ui.phone ? (problem ? 0 : 3) : 6, shown = 0, tucked = 0;
      rows.slice().reverse().forEach(function (r) {
        if (r.worked == null && !showAll) return;
        var older = ++shown > HLATEST && !hall && !flagged(r);
        if (older) tucked++;
        if (older && shown > 26) return;
        var key = 'hrs:' + r.slipId;
        var open = state.ui.open[key] || (r.verdict === 'differs' && state.ui.open[key] !== false);
        out += '<tr class="' + esc(r.verdict) + (older ? ' older' : '') + '"><th scope="row"><button type="button" class="line-btn" data-act="toggle-hours" data-key="' + esc(key) + '" aria-expanded="' + (open ? 'true' : 'false') + '">' + esc(M.niceDate(r.start, { year: false }) + ' to ' + M.niceDate(r.end, { year: false })) + '</button></th><td class="opt nw">' + esc(M.niceDate(r.payDate, { year: false })) + '</td><td class="num opt">' + (r.shifts.length || '') + '</td>' +
          '<td class="num">' + (r.worked == null ? '<span class="muted">none</span>' : esc(M.fmtHours(r.worked))) + '</td><td class="num">' + (r.paid == null ? '' : esc(M.fmtHours(r.paid))) + '</td><td class="num opt">' + (r.nmw && r.nmw.perHour ? M.money(r.nmw.perHour) : '') + '</td><td>' + stamp(r.verdict, r.verdict === 'differs' && r.owed ? M.money(r.owed) + ' short' : null) + '</td></tr>';
        if (open) {
          var shifts = h.shifts.filter(function (s) { return r.shifts.indexOf(s.id) >= 0; });
          out += '<tr class="working"><td colspan="7"><ul>' + r.explain.map(function (e) { return '<li>' + esc(e) + '</li>'; }).join('') + '<li>Minimum wage for these dates: ' + M.money(r.nmw.rate) + ' an hour (' + esc(r.nmw.band) + ').</li></ul>' +
            (shifts.length ? '<ul class="shift-list">' + shifts.map(function (s) { return '<li><span class="mono">' + esc(M.niceDate(s.date, { day: true, year: false })) + '</span> ' + (s.start != null ? esc(M.fmtTime(s.start) + ' to ' + M.fmtTime(s.end)) : '') + (s.breakMins ? ', ' + s.breakMins + ' min break' : '') + ' <b class="num">' + esc(M.fmtHours(s.hours)) + '</b>' + (s.note ? ' <span class="small muted">' + esc(s.note) + '</span>' : '') + '</li>'; }).join('') + '</ul>' : '') + '</td></tr>';
        }
      });
      out += '</tbody></table></div>';
      if (hall ? shown > HLATEST : tucked) out += '<p class="small"><button type="button" class="link-btn" data-act="show-all" data-key="hall:' + esc(job.id) + '">' + (hall ? (state.ui.phone && problem ? 'Show only the ones to look at' : 'Show the latest only') : 'Show all ' + shown + ' pay periods') + '</button></p>';
      if (noShifts.length && noShifts.length < rows.length) out += '<p class="small"><button type="button" class="link-btn" data-act="toggle-noshift" data-job="' + esc(job.id) + '" aria-expanded="' + (showAll ? 'true' : 'false') + '">' + (showAll ? 'Hide' : 'Show') + ' the ' + plural(noShifts.length, 'payslip') + ' with no shifts loaded</button></p>';
      /* a job with nothing to look at is one line on a phone */
      out = before + (problem ? out : phoneFold(state, 'periods:' + job.id, 'Hours in each pay period (' + rows.length + ')', out));
      var lg = h.holiday.ledger;
      var lyOpts = [['01-01', '1 January'], ['04-01', '1 April'], ['04-06', '6 April'], ['09-01', '1 September']];
      if (job.started && !lyOpts.some(function (o) { return o[0] === job.started.slice(5); })) lyOpts.push([job.started.slice(5), M.niceDate(job.started, { year: false }) + ' (your first payslip loaded)']);
      if (job.leaveYearStart && !lyOpts.some(function (o) { return o[0] === job.leaveYearStart; })) lyOpts.push([job.leaveYearStart, job.leaveYearStart]);
      /* what to raise stays in view; the working behind it folds away */
      var raise = lg && h.holiday.explain.length > 1 && (h.holiday.verdict === 'ask' || h.holiday.verdict === 'differs');
      out += '<div class="holiday ' + esc(h.holiday.verdict) + '"><h4>Holiday ' + stamp(h.holiday.verdict, h.holiday.verdict === 'ask' ? 'Ask' : null) + '</h4>' +
        (lg ? '<p class="hol-big"><span class="num">' + esc(M.fmtHours(Math.round(lg.balance * 10) / 10)) + '</span> left</p><p class="hol-sub">' + (lg.value ? 'Worth about <b class="num">' + M.money(lg.value) + '</b>, with ' : 'With ') + plural(lg.daysLeft, 'day') + ' to take it, until ' + esc(M.niceDate(lg.end)) + '.</p>' : '') +
        (raise ? '<p class="small">' + esc(h.holiday.explain[0]) + '</p>' : '') +
        '<details class="advanced hol-more"' + (lg ? '' : ' open') + '><summary>How it was worked out</summary>' + h.holiday.explain.slice(raise ? 1 : 0).map(function (e) { return '<p class="small">' + esc(e) + '</p>'; }).join('') +
        (lg ? '<div class="field hol-year" data-job="' + esc(job.id) + '"><label class="f" for="ly-' + esc(job.id) + '">Your holiday year at ' + esc(job.name) + ' starts on</label><select id="ly-' + esc(job.id) + '" data-jobfield="leaveYearStart">' + opts(lyOpts, job.leaveYearStart || '01-01') + '</select><p class="hint">Your contract or staff handbook says; if not, it starts on the day you started.</p></div>' : '') + '</details></div>';
      out += '</section>';
    });
    out += V.nextPanel(M, state);
    var add = '<p class="small muted">Paste rota lines, one shift a line, for example <span class="mono">Sat 21 Nov 6pm-1am, 30 min break</span>.</p>' +
      '<label class="f" for="rota-text">Rota lines</label><textarea id="rota-text" spellcheck="false" style="min-height:96px">' + esc(state.ui.unreadRota || '') + '</textarea>' +
      '<div class="row-fields"><div class="field"><label class="f" for="rota-job">Job</label><select id="rota-job">' + jobOptions(M, state, p.jobs[0] && p.jobs[0].id) + '</select></div><div class="field actions-end"><button type="button" class="btn btn-ink" data-act="add-rota">Add shifts</button></div></div>';
    out += '<div class="add-shifts card">' + (state.ui.phone && p.shifts.length ? phoneFold(state, 'addshifts', 'Add shifts', add) : '<h3>Add shifts</h3>' + add) + '</div>';
    return out;
  };

  /* What the next payslip from each job should say, from the shifts not paid yet. */
  V.nextPanel = function (M, state) {
    var list = state.an.next || [];
    if (!list.length) return '';
    var out = '<div class="next"><h3>Your next payslips</h3><p class="small muted">Worked out from the shifts after your last payslip and your current tax code, so you know what to expect.</p><div class="next-grid">';
    list.forEach(function (n) {
      out += '<article class="next-slip card"><header><h4>' + esc(n.name) + '</h4><p class="small muted">Paid about ' + esc(M.niceDate(n.payDate, { day: true })) + ', for ' + esc(M.niceDate(n.start, { year: false }) + ' to ' + M.niceDate(n.end, { year: false })) + '</p></header>' +
        '<p class="next-net"><span class="num dbl">' + M.money(n.net) + '</span> take-home</p>' + phoneFold(state, 'next:' + n.name, 'How it is made up',
        '<dl class="next-lines"><div><dt>Gross</dt><dd class="num">' + M.money(n.gross) + '</dd></div><div><dt>Tax (' + esc(n.code) + ')</dt><dd class="num">' + M.money(n.tax) + '</dd></div><div><dt>NI</dt><dd class="num">' + M.money(n.ni) + '</dd></div>' +
        (n.sl ? '<div><dt>Student loan</dt><dd class="num">' + M.money(n.sl) + '</dd></div>' : '') + (n.pension ? '<div><dt>Pension</dt><dd class="num">' + M.money(n.pension) + '</dd></div>' : '') + '</dl>' +
        n.notes.map(function (t) { return '<p class="tiny muted">' + esc(t) + '</p>'; }).join('')) + '</article>';
    });
    return out + '</div></div>';
  };

  /* Bars of hours worked and paid for each pay period, in HTML so the text stays readable on a phone. */
  V.hoursChart = function (M, state, job, rows) {
    var max = 0;
    rows.forEach(function (r) { max = Math.max(max, r.worked || 0, r.paid || 0); });
    if (!max) return '';
    var show = rows.slice(state.ui.phone ? -8 : -12);
    var out = '<figure class="hchart" aria-label="Hours worked and paid for each pay period"><figcaption class="small muted"><span class="key k-worked"></span> worked <span class="key k-paid"></span> paid <span class="key k-gap"></span> not paid</figcaption><ol>';
    show.forEach(function (r) {
      var w = r.worked == null ? null : r.worked, pd = r.paid == null ? 0 : r.paid;
      var gap = w != null && w > pd + 0.2 ? w - pd : 0;
      out += '<li><span class="hl">' + esc(M.niceDate(r.end, { year: false })) + '</span><span class="track">' +
        (w != null ? '<span class="b worked" style="width:' + (w / max * 100).toFixed(2) + '%"></span>' : '') +
        '<span class="b paid" style="width:' + (pd / max * 100).toFixed(2) + '%"></span>' +
        (gap ? '<span class="b gap" style="left:' + (pd / max * 100).toFixed(2) + '%;width:' + (gap / max * 100).toFixed(2) + '%"></span>' : '') +
        '</span><span class="hv num">' + (w != null ? esc(String(Math.round(w * 10) / 10)) : '–') + ' / ' + esc(String(Math.round(pd * 10) / 10)) + '</span></li>';
    });
    return out + '</ol></figure>';
  };

  /* ---------------------------------------------------------------- */
  /* 4. Tax year                                                      */
  /* ---------------------------------------------------------------- */
  V.year = function (M, state) {
    var an = state.an, yk = state.ui.yearKey && an.years[state.ui.yearKey] ? state.ui.yearKey : an.currentYear;
    var ys = an.years[yk];
    var keys = Object.keys(an.years).sort();
    var side = keys.length > 1 ? '<label class="f" for="year-pick">Tax year</label><select id="year-pick" data-act="year-pick">' + keys.map(function (k) { return '<option value="' + k + '"' + (k === yk ? ' selected' : '') + '>' + esc(an.years[k].label) + '</option>'; }).join('') + '</select>' : '';
    var out = head(4, 'year', 'Will your code take the right tax?', 'Tax so far in every job, carried forward to 5 April at your recent pay, set against the tax you actually owe on the year\'s income.', side, asAt(M, state));
    if (!ys) return out + '<div class="empty"><p>Load payslips from ' + M.YEARS.map(function (k) { return M.RATES[k].label; }).join(', ') + ' to see the year.</p></div>';
    var big = ys.overYear > 2000 ? '<span class="big num bad">' + M.money(ys.overYear) + '</span> too much tax by 5 April' : ys.overYear < -2000 ? '<span class="big num bad">' + M.money(-ys.overYear) + '</span> too little tax by 5 April' : '<span class="big num good">On track</span> within ' + M.money(Math.max(2000, Math.abs(ys.overYear))) + ' of what you owe';
    var off = ys.overYear > 2000 || ys.overYear < -2000;
    out += '<div class="year-top"><div class="run calc year-sub">' + calcRow('Tax your codes will take at this rate', M.money(ys.totals.projTax)) +
      calcRow('Less the tax you owe on ' + M.money(ys.totals.projTaxable + ys.other) + ' for ' + esc(ys.label), M.money(ys.liabilityYear), { cls: 'less' }) + '</div>' +
      '<p class="year-big ' + (off ? 'bad' : 'good') + '">' + big + '</p>' + (off ? '<p class="ink-stamp red" aria-hidden="true">Ask HMRC</p>' : '') + '</div>';
    out += V.allowanceChart(M, state, ys);
    out += '<div class="table-wrap"><table class="year-table"><thead><tr><th scope="col">Job</th><th scope="col">Code</th><th scope="col" class="num">Taxable pay so far</th><th scope="col" class="num">Tax so far</th><th scope="col" class="num">Paydays left</th><th scope="col" class="num">Expected each payday</th><th scope="col" class="num">Year</th><th scope="col" class="num">Tax by April</th></tr></thead><tbody>';
    ys.jobs.forEach(function (j) {
      out += '<tr><th scope="row">' + esc(j.job.name) + '</th><td class="mono" data-l="Code">' + esc(j.code.canonical) + '</td><td class="num" data-l="Taxable pay so far">' + M.money(j.totals.taxable) + '</td><td class="num" data-l="Tax so far">' + M.money(j.totals.tax) + '</td><td class="num" data-l="Paydays left">' + (j.job.stopped ? 'none' : j.future) + '</td>' +
        '<td class="num" data-l="Expected each payday"><label class="sr" for="exp-' + esc(j.job.id) + '">Expected pay each payday at ' + esc(j.job.name) + '</label><input class="mini num" type="text" inputmode="decimal" id="exp-' + esc(j.job.id) + '" data-act="expected" data-job="' + esc(j.job.id) + '" value="' + (j.perPeriod / 100).toFixed(2) + '"' + (j.job.stopped ? ' disabled' : '') + '></td>' +
        '<td class="num" data-l="Pay for the year">' + M.money(j.projTaxable) + '</td><td class="num" data-l="Tax by April">' + M.money(j.projTax) + '</td></tr>' +
        '<tr class="subrow"><td colspan="8"><label class="check small"><input type="checkbox" data-act="stopped" data-job="' + esc(j.job.id) + '"' + (j.job.stopped ? ' checked' : '') + '> No more pay from ' + esc(j.job.name) + ' this tax year</label> <span class="small muted">Expected pay starts at your average for the last ' + ({ weekly: '8 weeks', fortnightly: '4 fortnights', fourweekly: '2 periods', monthly: '3 months' }[j.job.freq]) + ' (' + M.money(j.avg) + ').</span>' + (j.notes.length ? '<span class="small muted"> ' + esc(j.notes.join(' ')) + '</span>' : '') + '</td></tr>';
    });
    var T = ys.totals;
    out += '</tbody><tfoot><tr><th scope="row">' + (ys.earlier.length ? 'All jobs, with jobs left' : 'All jobs') + '</th><td></td><td class="num" data-l="Taxable pay so far"><span class="dbl">' + M.money(T.taxable) + '</span></td><td class="num" data-l="Tax so far"><span class="dbl">' + M.money(T.tax) + '</span></td><td></td><td></td>' +
      '<td class="num" data-l="Pay for the year"><span class="dbl">' + M.money(T.projTaxable) + '</span></td><td class="num" data-l="Tax by April"><span class="dbl">' + M.money(T.projTax) + '</span></td></tr></tfoot></table></div>';
    out += '<div class="findings">' + ys.findings.filter(function (f) { return !(f.kind === 'split' && ys.split); }).map(function (f) { return '<div class="finding ' + esc(f.verdict) + '">' + stamp(f.verdict, f.verdict === 'differs' ? 'Act' : f.verdict === 'ask' ? 'Ask' : f.verdict === 'ok' ? 'Fine' : 'Good to know') + '<p>' + esc(f.text) + '</p></div>'; }).join('') + '</div>';
    if (ys.split) {
      out += '<div class="split card card-edge"><h3>Codes to ask HMRC for</h3><p class="small">Your allowance goes where your pay is. These leave a little spare in the first job in case your hours go up; HMRC sets the final codes.</p><ul class="codes">' + ys.split.map(function (s) { return '<li><span class="mono code-big">' + esc(s.code) + '</span><span>' + esc(s.name) + '<br><span class="small muted">' + M.money(s.allowance, { whole: true }) + ' tax-free, for about ' + M.money(s.projTaxable) + ' of pay</span></span></li>'; }).join('') + '</ul><p class="small"><a href="#takeaway" data-go="takeaway">The message for HMRC is ready on the Take away step.</a></p></div>';
    }
    out += V.earlierPanel(M, state, ys, yk);
    out += '<details class="advanced"><summary>Allowance and other income</summary><div class="form-grid"><div class="field"><label class="f" for="y-allow">Personal allowance (£)</label><input type="text" inputmode="decimal" id="y-allow" data-personfield="allowance" value="' + (ys.allowance / 100) + '"><p class="hint">Standard is ' + M.money(M.RATES[yk].pa * 100, { whole: true }) + '. Change it if HMRC has told you yours is different (marriage allowance, or a reduction).</p></div><div class="field"><label class="f" for="y-other">Other taxable income this year (£)</label><input type="text" inputmode="decimal" id="y-other" data-personfield="otherIncome" value="' + (ys.other / 100).toFixed(2) + '"></div></div></details>';
    return out;
  };

  /* Pay and tax from jobs left earlier in the tax year (a P45, or the P60's previous employment figures). */
  V.earlierPanel = function (M, state, ys, yk) {
    var list = (state.project.person.earlier || []).map(function (e, i) { return { e: e, i: i }; }).filter(function (x) { return x.e.yearKey === yk; });
    var out = '<div class="earlier"><h3 class="small-h">Jobs you have left this tax year</h3><p class="small muted">If you left a job since 6 April, add the pay and tax from its P45 (part 1A: "Total pay to date" and "Total tax to date"). They count towards the year.</p>';
    if (list.length) out += '<ul class="earlier-list">' + list.map(function (x) { return '<li><b>' + esc(x.e.name || 'Earlier job') + '</b> <span class="num">' + M.money(x.e.pay || 0) + '</span> pay, <span class="num">' + M.money(x.e.tax || 0) + '</span> tax <button type="button" class="link-btn danger" data-act="remove-earlier" data-index="' + x.i + '">Remove</button></li>'; }).join('') + '</ul>';
    out += '<div class="form-grid earlier-form"><div class="field"><label class="f" for="e-name">Job</label><input type="text" id="e-name" placeholder="Summer job"></div><div class="field"><label class="f" for="e-pay">Total pay to date (\u00a3)</label><input type="text" inputmode="decimal" id="e-pay"></div><div class="field"><label class="f" for="e-tax">Total tax to date (\u00a3)</label><input type="text" inputmode="decimal" id="e-tax"></div><div class="field actions-end"><button type="button" class="btn btn-line" data-act="add-earlier" data-year="' + esc(yk) + '">Add to ' + esc(M.RATES[yk].label) + '</button></div></div></div>';
    return out;
  };

  /* For each job: pay expected this year against the tax-free allowance its code gives. */
  V.allowanceChart = function (M, state, ys) {
    var max = ys.allowance;
    ys.jobs.forEach(function (j) { max = Math.max(max, j.projTaxable, j.code.valid && j.code.kind === 'L' ? j.code.number * 1000 : 0); });
    if (!max) return '';
    function pct(v) { return (Math.max(0, v) / max * 100).toFixed(2) + '%'; }
    var out = '<figure class="achart" aria-label="Pay expected in each job against the allowance its tax code gives"><figcaption><span class="key k-pay"></span> pay this tax year (expected) <span class="key k-allow"></span> tax-free in its code <span class="key k-waste"></span> allowance not used</figcaption>';
    ys.jobs.forEach(function (j) {
      var allow = j.code.valid && j.code.kind === 'L' ? j.code.number * 1000 : 0;
      var waste = Math.max(0, allow - j.projTaxable);
      out += '<div class="arow"><div class="alabel"><b>' + esc(j.job.name) + '</b> <span class="mono small">' + esc(j.code.canonical) + '</span></div>' +
        '<div class="atrack"><span class="abar pay" style="width:' + pct(j.projTaxable) + '"></span></div><div class="aval num">' + M.money(j.projTaxable, { whole: true }).replace(/\.\d\d$/, '') + '</div>' +
        '<div class="atrack"><span class="abar allow" style="width:' + pct(allow) + '"></span>' + (waste ? '<span class="abar waste" style="left:' + pct(j.projTaxable) + ';width:' + pct(waste) + '"></span>' : '') + '</div><div class="aval num">' + (allow ? M.money(allow, { whole: true }) : 'none (' + esc(j.code.kind) + ')') + '</div></div>';
    });
    var used = ys.jobs.reduce(function (t, j) { return t + Math.min(j.projTaxable, j.code.valid && j.code.kind === 'L' ? j.code.number * 1000 : 0); }, 0);
    out += '<p class="small muted">Your allowance for the year is ' + M.money(ys.allowance, { whole: true }) + '. The codes let you use about ' + M.money(used, { whole: true }) + ' of it.</p>';
    return out + '</figure>';
  };

  /* ---------------------------------------------------------------- */
  /* 5. Take away                                                     */
  /* ---------------------------------------------------------------- */
  V.takeaway = function (M, state) {
    var an = state.an;
    var out = head(5, 'takeaway', 'What to send, and to whom', 'Messages written from your figures, ready to copy or send, and files to keep. Untick anything you do not want to raise.', '', asAt(M, state));
    if (!an.actions.length) out += '<div class="empty"><p>Nothing to raise: every payslip adds up and your codes look right. Download your records below to keep them.</p></div>';
    out += '<div class="todo">';
    an.actions.forEach(function (a) {
      var sent = state.project.marks && state.project.marks[a.id];
      var optionalOnly = a.items.every(function (i) { return i.optional; });
      out += '<article class="todo-item card' + (sent ? ' sent' : '') + (optionalOnly ? ' optional-only' : '') + '" id="act-' + esc(a.id) + '"><header><div><span class="who-to">' + esc({ payroll: 'Payroll', hmrc: 'HMRC', slc: 'Student Loans Company' }[a.who]) + '</span><h3>' + esc(a.title) + '</h3></div>' + (a.owed ? '<p class="owed num"><span class="dbl">' + M.money(a.owed) + '</span></p>' : '') + '</header>';
      out += '<ul class="todo-points">' + a.items.map(function (it) {
        return '<li><label class="check"><input type="checkbox" data-act="toggle-item" data-item="' + esc(it.id) + '" data-optional="' + (it.optional ? '1' : '') + '"' + (it.chosen ? ' checked' : '') + '> <span>' + esc(it.text) + '</span></label></li>';
      }).join('') + '</ul>';
      if (a.message) {
        out += '<details class="msg"' + (state.ui.open['msg:' + a.id] ? ' open' : '') + '><summary data-act="toggle-msg" data-key="' + esc(a.id) + '">Read the message</summary><p class="small muted msg-subject">' + (a.who === 'hmrc' ? '' : 'Subject: ' + esc(a.message.subject)) + '</p><pre class="msg-body">' + esc(a.message.body) + '</pre></details>' +
          (a.short ? '<details class="msg"' + (state.ui.open['short:' + a.id] ? ' open' : '') + '><summary data-act="toggle-short" data-key="' + esc(a.id) + '">Read the short version (for WhatsApp, Teams or a staff app)</summary><pre class="msg-body">' + esc(a.short) + '</pre></details>' : '') +
          '<div class="todo-actions"><button type="button" class="btn btn-ink btn-small" data-act="copy-msg" data-id="' + esc(a.id) + '">Copy message</button>' + (a.short ? '<button type="button" class="btn btn-line btn-small" data-act="copy-short" data-id="' + esc(a.id) + '">Copy short version</button>' : '') + (a.who !== 'hmrc' ? '<button type="button" class="btn btn-line btn-small" data-act="eml" data-id="' + esc(a.id) + '">Download as email (.eml)</button>' : '<span class="small muted">HMRC takes this through the app, your online account or by phone, not email.</span>') +
          '<label class="check small"><input type="checkbox" data-act="mark-sent" data-id="' + esc(a.id) + '"' + (sent ? ' checked' : '') + '> Sent</label></div>';
      } else out += '<p class="small muted">' + (optionalOnly ? 'Nothing needs raising here. Tick the point if you would like to ask it.' : 'Tick at least one point to write the message.') + '</p>';
      out += '</article>';
    });
    out += '</div>';
    out += '<div class="files"><h3>Files to keep</h3><div class="save-row"><button type="button" class="btn btn-ink" data-act="file" data-kind="save">Save this check (.json)</button><span class="small muted">Everything you loaded and changed. Next payday, open it with "Open a check" and drop in the new payslip.</span></div><ul class="file-list">' +
      fileItem('ledger', 'Payslip record (.csv)', 'Every payslip with what was taken and what should have been: opens in Excel, Numbers or Google Sheets.') +
      fileItem('checks', 'Every check with its working (.csv)', 'One row per line checked, with the working and the likely reason for any gap.') +
      fileItem('shifts', 'Shifts (.csv)', 'All shifts loaded, matched to each job.') +
      fileItem('ics', 'Payday reminders (.ics)', 'Your next paydays, the minimum wage rise, the end of the tax year and the P60 deadline, for any calendar app.') +
      fileItem('print-messages', 'Print the messages with the details', 'Each message with the shifts and working behind it, one to a page: take it to a meeting with your manager.') +
      fileItem('print', 'Printable summary', 'A clean copy of every check and message, for your records.') +

      '</ul><div class="done-stamp" id="done-stamp" aria-hidden="true">CHECKED</div><p class="done-note" id="done-note" role="status" aria-live="polite"></p></div>';
    return out;
  };
  function fileItem(kind, title, text) { return '<li><button type="button" class="btn btn-line" data-act="file" data-kind="' + kind + '">' + esc(title) + '</button><span class="small muted">' + esc(text) + '</span></li>'; }

  if (typeof module !== 'undefined' && module.exports) module.exports = V;
  else root.PaidRightView = V;
})(typeof window !== 'undefined' ? window : this);
/* VIEW END */
