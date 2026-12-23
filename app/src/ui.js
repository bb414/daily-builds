/* Háček interface. Everything the page does happens here, in this browser: no requests are made. */
(function () {
  'use strict';
  const H = Hacek;
  const doc = document.documentElement;
  doc.classList.add('js');
  // The page itself never moves: no transitions, no entrances, no parallax. The class only records
  // the reader's motion setting, for anything outside the page that wants to know it.
  const reduce = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  if (!reduce) doc.classList.add('motion');

  const $ = (s, el) => (el || document).querySelector(s);
  const $$ = (s, el) => Array.from((el || document).querySelectorAll(s));
  const esc = s => String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  const plural = (n, one, many) => n + ' ' + (n === 1 ? one : (many || one + 's'));
  const pct = (a, b) => (b ? Math.round(100 * a / b) : 0);
  const CJK = /[㐀-鿿豈-﫿]/;

  function localToday() {
    const d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  }
  let TODAY = localToday();
  const LONG = iso => { const [y, m, d] = iso.split('-').map(Number); return d + ' ' + ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'][m - 1] + ' ' + y; };

  // ---------------------------------------------------------------- state
  const SAMPLE = JSON.parse($('#sample-data').textContent);
  let project = null;
  let isSample = true;
  let deckName = 'Sample deck (invented learner)';
  let view = 'drill';
  let session = null;
  const raw = new Map();
  let cache = null;
  const FRAMED = (() => { try { return window.self !== window.top; } catch (e) { return true; } })();
  const ui = { confirm: null, plan: null, planForm: null, reading: null, search: '', lang: '', tag: '', sort: 'alpha', showAll: false, editing: null, sheetLang: '', sheetTag: '', outTime: '', showNotes: false, lastOut: {} };

  // Checks depend only on the words; the analysis also on the answers. Each is worked out when it is needed.
  let issuesCache = null;
  function derived() {
    if (!issuesCache) issuesCache = H.runChecks(project);
    if (!cache) cache = { analysis: H.analyse(project, TODAY) };
    cache.issues = issuesCache;
    return cache;
  }
  function changed() { cache = null; issuesCache = null; persist(); }

  function persist() {
    try {
      if (isSample) { localStorage.removeItem('hacek-deck'); return; }
      localStorage.setItem('hacek-deck', H.serialiseProject(project));
      localStorage.setItem('hacek-name', deckName);
    } catch (e) { /* storage can be unavailable inside a frame; saving to a file still works */ }
  }
  function loadSample() {
    project = H.rebaseProject(H.parseProject(JSON.stringify(SAMPLE.deck)), TODAY);
    isSample = true; deckName = 'Sample deck (invented learner)'; raw.clear(); session = null; cache = null; issuesCache = null;
  }
  function boot() {
    let restored = null;
    try {
      const t = localStorage.getItem('hacek-deck');
      if (t) { restored = H.parseProject(t); deckName = localStorage.getItem('hacek-name') || 'Your deck'; }
    } catch (e) { restored = null; }
    if (restored) { project = restored; isSample = false; view = 'drill'; } else loadSample();
  }

  // ---------------------------------------------------------------- small helpers
  function toast(msg) {
    const t = $('#toast');
    t.textContent = msg;
    t.classList.add('show');
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => t.classList.remove('show'), 4200);
  }
  function download(name, text, type) {
    const blob = new Blob([text], { type: type || 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = name; a.rel = 'noopener';
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
  }
  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (e) {
      const ta = document.createElement('textarea');
      ta.value = text; ta.setAttribute('readonly', ''); ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      let ok = false;
      try { ok = document.execCommand('copy'); } catch (e2) { ok = false; }
      ta.remove();
      return ok;
    }
  }
  function fileStem() {
    if (isSample) return 'hacek-sample';
    const base = H.stripMarks(deckName).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').replace(/^hacek-/, '').slice(0, 30);
    return 'hacek-' + (base || 'deck');
  }
  function langTag(code) { return '<span class="lang-tag ' + esc(code) + '">' + esc(H.langName(code)) + '</span>'; }
  function isZh(card) { return card.lang === 'zh'; }
  function termHtml(card) { return CJK.test(card.term) ? '<span class="zh" lang="zh">' + esc(card.term) + '</span>' : esc(card.term); }
  function intervalText(days) {
    if (days <= 0) return 'later today';
    if (days === 1) return 'tomorrow';
    if (days < 31) return 'in ' + days + ' days';
    if (days < 365) return 'in ' + plural(Math.round(days / 30), 'month');
    return 'in ' + (days / 365).toFixed(1) + ' years';
  }
  function shortInterval(days) { return days <= 0 ? 'today' : days < 31 ? days + 'd' : days < 365 ? Math.round(days / 30) + 'mo' : (days / 365).toFixed(1) + 'y'; }
  function stateText(card) {
    const s = project.states[card.id] || {};
    const parts = [];
    ['recall', 'produce'].forEach(d => {
      const st = s[d];
      if (!st || st.st === 'new') return;
      const gap = H.dayNum(st.due) - H.dayNum(TODAY);
      parts.push((d === 'recall' ? 'read ' : 'write ') + (gap <= 0 ? 'due' : intervalText(gap)));
    });
    return parts.length ? parts.join(', ') : (card.suspended ? 'suspended' : 'new');
  }
  function cardById(id) { return project.cards.find(c => c.id === id); }

  // ---------------------------------------------------------------- route and header
  const VIEWS = ['in', 'check', 'drill', 'patterns', 'out'];
  function updateChrome() {
    const d = derived();
    const a = d.analysis;
    $('#deck-name').textContent = deckName + (isSample ? '' : ', ' + plural(project.cards.length, 'word'));
    const fixes = d.issues.filter(i => i.severity === 'fix').length;
    const checks = d.issues.filter(i => i.severity === 'check').length;
    const notes = {
      in: plural(project.sources.length, 'file') + ', ' + plural(project.cards.length, 'word'),
      check: fixes ? plural(fixes, 'fix', 'fixes') + ' to look at' : checks ? plural(checks, 'card') + ' to check' : 'All tidy',
      drill: session && !session.finished ? (session.queue.length - session.pos) + ' left in this drill' : (a.dueToday + a.newToday ? (a.dueToday + a.newToday) + ' waiting today' : 'Done for today'),
      patterns: a.top ? a.top.letter + ' slips most' : (a.tones.slips.length ? 'Tones to watch' : 'After a few drills'),
      out: 'Anki, Quizlet, print'
    };
    VIEWS.forEach(v => { const el = $('[data-note="' + v + '"]'); if (el) el.textContent = notes[v]; });
    $('#tab-check').classList.toggle('alert', fixes > 0);
    $$('.stop').forEach(b => {
      const on = b.dataset.view === view;
      b.setAttribute('aria-selected', on ? 'true' : 'false');
      b.tabIndex = on ? 0 : -1;
      // Contents entries you have already opened turn purple, like visited links.
      b.classList.toggle('seen', !on && seen.has(b.dataset.view));
    });
    // The marked word at the top belongs to the sample; a drill under way, or a deck of your own, has the page to itself.
    doc.classList.toggle('own', !isSample);
    doc.classList.toggle('drilling', view === 'drill' && !!session);
    const last = [a.lastDay].concat(project.sources.map(s => s.at)).filter(Boolean).sort().pop();
    const upd = $('#last-updated'); if (upd) upd.textContent = last ? LONG(last) : 'not yet';
    // The hero's one concrete detail, from whichever deck is open.
    const fact = $('#hero-fact');
    if (a.top) {
      const who = isSample ? 'the sample learner' : 'you';
      const span = a.daysActive;
      const what = a.top.dropped >= a.top.swapped ? 'left the ' + esc(a.top.mark) + ' off' : 'mixed up the ' + esc(a.top.mark) + ' on';
      fact.innerHTML = (span === 1 ? 'On your first day of drills, ' : 'Over ' + plural(span, 'day') + ' of drills, ') + who + ' ' + what + ' <b class="hl">' + esc(a.top.letter) + '</b> in <b>' + a.top.slips + ' of ' + a.top.opp + '</b> answers that needed one.';
    } else if (!isSample) {
      fact.innerHTML = 'Your deck has <b>' + plural(a.cards, 'word') + '</b>. Drill a few days and the letters and tones you slip on will show up here.';
    }
  }
  // How much room a word needs, for type that fills the width: the longest line, in letters.
  function lettersWide(text) {
    const w = s => Array.from(s).reduce((n, ch) => n + (CJK.test(ch) ? 1.5 : /[mwMW]/.test(ch) ? 1.4 : /[iljtI.,'()\/\- ]/.test(ch) ? .6 : 1), 0);
    const parts = String(text).split(/\s+/).filter(Boolean);
    const total = w(String(text)), lines = total > 34 ? 3 : total > 13 ? 2 : 1;
    return Math.max(3.2, ...parts.map(w), total / lines * (lines > 1 ? 1.12 : 1)).toFixed(1);
  }

  // ---------------------------------------------------------------- the first screen: one word, marked as you type
  const TRY_CARD = SAMPLE.deck.cards.find(c => c.lang === 'cs' && c.term === 'večeře');
  let tryDeck = null;
  function tryMark() {
    const inp = $('#try-in');
    if (!inp || !TRY_CARD) return;
    if (!tryDeck) tryDeck = H.parseProject(JSON.stringify(SAMPLE.deck));
    const typed = inp.value;
    const out = $('#try-word'), tag = $('#try-mark'), say = $('#try-say');
    tag.hidden = !typed.trim();
    if (!typed.trim()) { say.textContent = 'Type it as you remember it, accents or not.'; out.textContent = TRY_CARD.term; return; }
    const mark = H.markAnswer(tryDeck, TRY_CARD, 'produce', typed, {});
    const [label, cls] = VERDICT[mark.verdict] || ['Checked', 'near'];
    tag.textContent = label; tag.className = 'tag ' + cls;
    out.innerHTML = diffHtml(TRY_CARD, { dir: 'produce' }, mark, typed);
    const notes = (mark.slips || []).map(s => H.slipLabel(s));
    say.textContent = notes.length ? notes.join(', ') + '. The word itself was right.' : mark.verdict === 'right' ? 'Every accent in place.' : (mark.notes || []).join(' ') || 'This is the word.';
  }

  function setView(v, opts) {
    if (!VIEWS.includes(v)) return;
    view = v;
    render();
    const panel = $('#view-' + v);
    if (opts && opts.focus) panel.focus({ preventScroll: true });
    // The new view starts under the contents bar. If you were further down, jump back to its top.
    // The page has no motion of its own, so the jump is immediate, like following an anchor.
    const viewsTop = $('#views').getBoundingClientRect().top + window.scrollY - $('.route').offsetHeight;
    if ((opts && opts.scroll && Math.abs(window.scrollY - viewsTop) > 4) || window.scrollY > viewsTop) window.scrollTo({ top: Math.max(0, viewsTop), behavior: 'auto' });
  }

  const seen = new Set();
  // A press or a Tab that ends a change is allowed to finish before the page is drawn again under it.
  let pressing = false;
  function settle(fn) { if (pressing) { document.addEventListener('pointerup', () => setTimeout(fn, 60), { once: true, capture: true }); } else setTimeout(fn, 0); }
  // A page left open overnight moves on to the new day (not in the middle of a drill).
  function newDay() {
    if (localToday() === TODAY || (session && !session.finished)) return;
    TODAY = localToday(); session = null; cache = null; ui.plan = null;
    render();
  }
  let drawn = '';
  const foldName = d => { const m = d.querySelector('summary'); return m ? m.textContent.replace(/\d+/g, '#') : ''; };
  function render() {
    const now = view + (session && !session.finished ? ' drilling' : '');
    const same = now === drawn;
    drawn = now;
    VIEWS.forEach(v => $('#view-' + v).classList.toggle('active', v === view));
    seen.add(view);
    const panel = $('#view-' + view);
    // Folds you opened, and the setting you are on, are still there after the page is drawn again.
    const folds = same ? $$('details[open]', panel).map(foldName) : [];
    const at = same && panel.contains(document.activeElement) ? document.activeElement : null;
    const back = at && (at.dataset.set ? '[data-set="' + at.dataset.set + '"]' : at.dataset.setLang ? '[data-set-lang="' + at.dataset.setLang + '"]' : at.id && at.id !== 'answer' ? '#' + at.id : '');
    if (view === 'in') panel.innerHTML = renderIn();
    if (view === 'check') panel.innerHTML = renderCheck();
    if (view === 'drill') panel.innerHTML = renderDrill();
    if (view === 'patterns') panel.innerHTML = renderPatterns();
    if (view === 'out') panel.innerHTML = renderOut();
    if (folds.length) $$('details:not([open])', panel).forEach(d => { if (folds.includes(foldName(d))) d.open = true; });
    if (back) { const el = $(back, panel); if (el) el.focus({ preventScroll: true }); }
    updateChrome();
    if (view === 'drill' && session && !session.finished && !session.answered) { const inp = $('#answer'); if (inp && !session.noFocus) inp.focus({ preventScroll: true }); }
  }

  // ---------------------------------------------------------------- 1. words in
  const CHANGE_TEXT = {
    swapped: () => 'The second column held the words, so I used it as the word column.',
    swappedRows: n => plural(n, 'line') + ' written meaning first, turned round',
    langSplit: n => plural(n, 'word') + ' filed under another language because of their letters',
    grammar: n => plural(n, 'grammar note') + ' (gender, aspect) moved out of the word into its notes',
    pinyin: n => plural(n, 'pinyin reading') + ' changed from tone numbers to tone marks',
    trad: n => plural(n, 'traditional form') + ' kept in the notes',
    html: n => plural(n, 'row') + ' with formatting, line breaks or sound tags cleaned',
    numbering: n => plural(n, 'numbered or bulleted line') + ' tidied',
    duplicates: n => plural(n, 'repeated row') + ' in the file counted once',
    readingSplit: n => plural(n, 'pinyin line') + ' split off from the meaning',
    notesSplit: n => plural(n, 'extra line') + ' on the back kept as notes, not as meanings',
    mojibake: () => 'Accents garbled by the wrong text encoding were repaired',
    joinedCells: n => plural(n, 'row') + ' had a comma inside the meaning without quotes; I kept the meaning whole'
  };
  const ROLE_NAMES = { term: 'Word', reading: 'Pinyin', meaning: 'Meaning', notes: 'Notes', tags: 'Tags', lang: 'Language', ignore: 'Ignore' };

  function renderIn() {
    const words = project.cards.length;
    const problems = project.sources.reduce((n, s) => n + (s.problems ? s.problems.length : 0), 0);
    const langs = derived().analysis.langs;
    const langLine = Object.keys(langs).sort((a, b) => langs[b] - langs[a]).map(k => langs[k] + ' ' + H.langName(k)).join(', ');
    let h = '<div class="view-head"><div><h2>Words in</h2><p class="result">' + (words ? plural(words, 'word') + ' from ' + plural(project.sources.length, 'file') + (problems ? ', <em>' + plural(problems, 'row') + '</em> I could not read' : '') : 'Bring in your first list') + '</p>'
      + (langLine ? '<p class="subtle">' + esc(langLine) + '. Each file below says what I decided while reading it.</p>' : '') + (words && !isSample ? '<p class="row"><button type="button" class="btn primary" data-act="go" data-view="drill">Drill these words</button></p>' : '') + '</div></div>';
    h += '<div class="cols">';
    h += '<div class="stack">';
    h += '<div class="drop" id="drop" tabindex="-1"><h3>Drop your word lists here</h3>'
      + '<p>' + (isSample ? 'Your first file starts a deck of your own; the sample is put away (you can bring it back from Take away).' : 'New words are added to your deck. Words you already have keep their progress.') + '</p>'
      + '<ul class="formats"><li>Quizlet export</li><li>Anki notes (.txt)</li><li>Pleco flashcards</li><li>Google Translate saved phrases</li><li>Excel, LibreOffice or Google Sheets (.xlsx, .ods, .csv)</li><li>Pleco XML</li><li>Typed lists</li></ul>'
      + '<div class="row"><button type="button" class="btn primary" data-act="choose">Choose files</button><button type="button" class="btn quiet" data-act="template">Download a template</button></div></div>';
    h += '<div><label class="field" for="paste"><span>Or paste a list, one word per line: <span class="muted">slovo - meaning</span></span></label><textarea id="paste" placeholder="řeka - river&#10;čtvrtek = Thursday&#10;谢谢	xie4xie5	thank you"></textarea>'
      + '<div class="row" style="margin-top:10px"><label class="field" style="flex:1;min-width:160px"><span class="sr">Language of the pasted words</span><select id="paste-lang"><option value="">Any language</option>' + ['cs', 'sk', 'zh', 'de', 'fr', 'es', 'pl', 'xx'].map(c => '<option value="' + c + '">' + H.langName(c) + '</option>').join('') + '</select></label><button type="button" class="btn" data-act="paste">Add these words</button></div></div>';
    h += '<details class="more"><summary>Try it with a messy file</summary><p class="subtle">These are the sample files, made to look like real exports, mess included. Loading one starts a fresh deck so you can see what the import decides.</p><div class="row">'
      + Object.keys(SAMPLE.files).map(n => '<button type="button" class="btn small quiet" data-act="try" data-name="' + esc(n) + '">' + esc(n) + '</button>').join('') + '</div></details>';
    h += '</div>';
    h += '<div><h3 class="group-title">Files read <span class="count">' + project.sources.length + '</span></h3><div id="sources">';
    if (!project.sources.length) h += '<p class="muted">Nothing yet. Files you bring in are listed here with what I made of each one.</p>';
    project.sources.slice().reverse().forEach((s, i) => { h += renderSource(s, i); });
    h += '</div></div></div>';
    h += renderReading();
    return h;
  }

  // ---------------------------------------------------------------- new words from something you are reading
  function renderReading() {
    const r = ui.reading;
    let h = '<hr class="rule"><section class="reading" id="reading" aria-labelledby="reading-title"><div class="view-head"><div><h2 id="reading-title">New words from a text</h2>'
      + '<p>Paste an article, an email from your tutor, a menu or a page of your course book. Háček finds the words you are not drilling yet, so you can learn them before you read.</p></div></div>';
    h += '<div class="cols"><div><label class="field" for="reading-text"><span>Text to read</span></label><textarea id="reading-text" style="min-height:150px" placeholder="Paste Czech, Slovak or Chinese text here">' + esc(r ? r.text : '') + '</textarea>'
      + '<div class="row" style="margin-top:10px"><label class="field" style="flex:1;min-width:160px"><span class="sr">Language of the text</span><select id="reading-lang"><option value="">Any language</option>' + ['cs', 'sk', 'zh'].map(c => '<option value="' + c + '"' + (r && r.forced === c ? ' selected' : '') + '>' + H.langName(c) + '</option>').join('') + '</select></label>'
      + '<button type="button" class="btn primary" data-act="reading-find">Find new words</button></div></div>';
    h += '<div>';
    if (!r || !r.result) h += '<p class="muted" style="margin-top:28px">The words you pick come into your deck with the sentence you met them in as a note.</p>';
    else {
      const res = r.result;
      h += '<p class="result">' + (res.tokens ? '<em>' + Math.round(100 * res.share) + '%</em> of the ' + plural(res.tokens, 'word') + ' are in your deck' : 'No words found in that text') + '</p>'
        + '<p class="subtle">' + esc(H.langName(res.lang)) + (res.lang !== 'zh' ? '. Endings are allowed for (vlakem counts as vlak), so treat it as a guide.' : '. Split into the longest words your deck knows.') + ' ' + plural(res.unknown.length, 'word') + ' to consider, most frequent first.</p>';
    }
    h += '</div></div>';
    if (r && r.result && r.result.unknown.length) {
      const res = r.result;
      const zh = res.lang === 'zh';
      const list = res.unknown.slice(0, 40);
      const picked = list.filter(u => r.picks[u.word] && r.picks[u.word].on).length;
      h += '<div class="pick-list" role="list">' + list.map((u, i) => {
        const p = r.picks[u.word] || {};
        const ctx = esc(u.sentence).replace(new RegExp(esc(u.word).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'i'), m => '<mark>' + m + '</mark>');
        return '<div class="pick' + (p.on ? ' on' : '') + '" role="listitem"><label class="check-row pick-word"><input type="checkbox" data-act="reading-pick" data-word="' + esc(u.word) + '"' + (p.on ? ' checked' : '') + '><span' + (zh ? ' class="zh" lang="zh"' : '') + '>' + esc(u.word) + '</span><span class="muted">' + (u.n > 1 ? u.n + '\u00d7' : '') + '</span></label>'
          + '<div class="pick-fields"><label class="field"><span class="sr">Dictionary form of ' + esc(u.word) + '</span><input type="text" data-pick="term" data-word="' + esc(u.word) + '" value="' + esc(p.term != null ? p.term : u.word) + '" aria-label="Word to learn"></label>'
          + (zh ? '<label class="field"><span class="sr">Pinyin</span><input type="text" data-pick="reading" data-word="' + esc(u.word) + '" value="' + esc(p.reading || '') + '" placeholder="pinyin, e.g. yu4bao4"></label>' : '')
          + '<label class="field"><span class="sr">Meaning</span><input type="text" data-pick="meaning" data-word="' + esc(u.word) + '" value="' + esc(p.meaning || '') + '" placeholder="meaning"></label></div>'
          + '<p class="pick-ctx">' + ctx + '</p></div>';
      }).join('') + '</div>';
      h += '<div class="row" style="margin-top:16px"><label class="field" style="min-width:220px"><span>Tag for these words</span><input type="text" id="reading-tag" value="' + esc(r.tag) + '"></label>'
        + '<button type="button" class="btn primary big" data-act="reading-add"' + (picked ? '' : ' disabled') + '>Add ' + plural(picked, 'word') + ' to the deck</button></div>';
    }
    h += '</section>';
    return h;
  }
  function readingFind() {
    const text = $('#reading-text').value;
    const forced = $('#reading-lang').value;
    if (!text.trim()) { toast('Paste some text first.'); $('#reading-text').focus(); return; }
    const result = H.wordsInText(project, text, forced || undefined);
    const words = H.squash(text).split(/\s+/).slice(0, 4).join(' ');
    ui.reading = { text, forced, result, picks: {}, tag: 'Reading: ' + (result.lang === 'zh' ? H.squash(text).slice(0, 8) : words).replace(/[.,!?;:]+$/, '') };
    render();
  }
  function readingAdd() {
    const r = ui.reading;
    if (!r || !r.result) return;
    r.tag = ($('#reading-tag') || { value: r.tag }).value.trim() || r.tag;
    const picked = r.result.unknown.filter(u => r.picks[u.word] && r.picks[u.word].on);
    const missing = picked.filter(u => !(r.picks[u.word].meaning || '').trim());
    if (missing.length) { toast(plural(missing.length, 'picked word') + ' still need' + (missing.length === 1 ? 's' : '') + ' a meaning: ' + missing.slice(0, 3).map(u => u.word).join(', ') + '.'); const f = $('[data-pick=meaning][data-word="' + missing[0].word.replace(/"/g, '\\"') + '"]'); if (f) f.focus(); return; }
    const clean = v => String(v || '').replace(/[\t\r\n]+/g, ' ').trim();
    const lines = ['word\tpinyin\tmeaning\tnotes\ttags'].concat(picked.map(u => { const p = r.picks[u.word]; return [clean(p.term || u.word), clean(p.reading), clean(p.meaning), 'Seen in: ' + clean(u.sentence), clean(r.tag)].join('\t'); }));
    const name = r.tag;
    const res = H.importText(project, name, lines.join('\n'), { today: TODAY, lang: r.result.lang });
    raw.set(name, { kind: 'text', text: lines.join('\n'), encoding: 'UTF-8' });
    ui.reading = null;
    changed(); render();
    toast('Added ' + plural(res.report.added, 'word') + ' tagged \u201c' + name + '\u201d. They come up as new words in your next drill.');
  }

  function renderSource(s, i) {
    let h = '<article class="source" data-source="' + esc(s.name) + '">';
    h += '<div><div class="source-name">' + esc(s.name) + '</div><div class="source-meta">' + esc(s.label || s.format) + ' &middot; ' + esc(H.langName(s.lang)) + (s.encoding && !['UTF-8', 'Excel workbook', 'OpenDocument spreadsheet'].includes(s.encoding) ? ' &middot; read as ' + esc(s.encoding) : '') + (s.at ? ' &middot; ' + esc(LONG(s.at)) : '') + '</div></div>';
    h += '<div class="source-figs"><b>' + s.added + '</b>new of ' + s.read + ' read' + (s.known ? ', ' + s.known + ' already in deck' : '') + '</div>';
    h += '<div class="source-body">';
    const start = h.length;
    const ch = s.changes || {};
    const decided = Object.keys(ch).filter(k => CHANGE_TEXT[k]).map(k => {
      const ex = s.examples && s.examples[k] ? ' (' + s.examples[k].slice(0, 2).map(esc).join('; ') + ')' : '';
      return '<li>' + esc(CHANGE_TEXT[k](ch[k])) + ex + '</li>';
    });
    if (s.sheets && s.sheets.length > 1) decided.push('<li>Read ' + s.sheets.length + ' sheets; sheet names became tags</li>');
    (s.notes || []).forEach(n => decided.push('<li>' + esc(n) + '</li>'));
    if (decided.length) h += '<ul class="decided">' + decided.join('') + '</ul>';
    if (s.columns && s.columns.length) {
      const canRemap = raw.has(s.name);
      h += '<div class="colmap">' + s.columns.map(c => {
        const label = c.header ? esc(c.header) : 'Column ' + (c.index + 1);
        if (!canRemap) return '<label>' + label + '<b class="role">' + esc(ROLE_NAMES[c.role] || c.role) + '</b></label>';
        return '<label>' + label + '<select data-act="remap" data-source="' + esc(s.name) + '" data-col="' + c.index + '">' + Object.keys(ROLE_NAMES).map(r => '<option value="' + r + '"' + (r === c.role ? ' selected' : '') + '>' + ROLE_NAMES[r] + '</option>').join('') + '</select></label>';
      }).join('') + '</div>';
      if (!canRemap) h += '<p class="subtle" style="margin-top:6px">Columns can be changed until the page is reloaded; bring the file in again to change them later.</p>';
    }
    // What was decided folds away, except for the newest file; rows that could not be read always show.
    if (h.length > start) h = h.slice(0, start) + '<details class="more"' + (i === 0 ? ' open' : '') + '><summary>What I decided while reading it</summary>' + h.slice(start) + '</details>';
    if (s.problems && s.problems.length) {
      h += '<ul class="decided skipped">' + s.problems.slice(0, 6).map(p => '<li>Line ' + p.line + (p.sheet ? ' of ' + esc(p.sheet) : '') + ': ' + esc(p.reason) + (p.text ? ' <span class="muted">' + esc(p.text.slice(0, 60)) + '</span>' : '') + '</li>').join('')
        + (s.problems.length > 6 ? '<li>and ' + (s.problems.length - 6) + ' more</li>' : '') + '</ul>';
    }
    h += '</div></article>';
    return h;
  }

  async function readFile(file) {
    const buf = new Uint8Array(await file.arrayBuffer());
    if (/\.(apkg|colpkg)$/i.test(file.name)) throw new Error('Anki packages (.apkg) hold a database the browser cannot read. In Anki choose File, Export, Notes in Plain Text, or use the Python companion, which reads .apkg files with their history.');
    if (/\.(xlsx|ods)$/i.test(file.name) || (buf[0] === 0x50 && buf[1] === 0x4b)) {
      if (!/\.(xlsx|ods)$/i.test(file.name)) throw new Error(file.name + ' is a zip file. Háček reads .xlsx and .ods spreadsheets inside zips; unzip it and bring in the files inside.');
      const entries = H.zipEntries(buf);
      const parts = {};
      for (const e of entries) {
        if (!/^(xl\/(workbook\.xml|sharedStrings\.xml|_rels\/workbook\.xml\.rels|worksheets\/sheet\d+\.xml)|content\.xml)$/.test(e.name)) continue;
        let data = e.data;
        if (e.method === 8) {
          if (typeof DecompressionStream === 'undefined') throw new Error('This browser cannot unpack .xlsx files. Save the sheet as CSV and bring that in instead.');
          const ds = new DecompressionStream('deflate-raw');
          data = new Uint8Array(await new Response(new Blob([data]).stream().pipeThrough(ds)).arrayBuffer());
        }
        parts[e.name] = new TextDecoder('utf-8').decode(data);
      }
      if (parts['content.xml']) return { kind: 'sheets', sheets: H.odsSheets(parts['content.xml']), encoding: 'OpenDocument spreadsheet', format: 'ods' };
      if (!parts['xl/workbook.xml']) throw new Error(file.name + ' is not a spreadsheet I can read.');
      return { kind: 'sheets', sheets: H.xlsxSheets(parts), encoding: 'Excel workbook' };
    }
    if (/\.(docx|pdf|numbers|xls)$/i.test(file.name)) {
      const ext = file.name.split('.').pop().toLowerCase();
      const hint = ext === 'xls' || ext === 'numbers' ? 'Save it as .xlsx or CSV first.' : 'Copy the list out and paste it into the box.';
      throw new Error(file.name + ': Háček cannot read .' + ext + ' files. ' + hint);
    }
    const dec = H.decodeBytes(buf);
    return { kind: 'text', text: dec.text, encoding: dec.encoding };
  }

  async function importFiles(files, origin) {
    const list = Array.from(files);
    if (!list.length) return;
    let added = 0, read = 0, problems = 0, known = 0;
    const errors = [];
    const t0 = performance.now();
    const bytes = list.reduce((n, f) => n + (f.size || 0), 0);
    if (bytes > 300 * 1024) { toast('Reading ' + (list.length === 1 ? list[0].name : plural(list.length, 'file')) + '\u2026'); await new Promise(r => setTimeout(r, 30)); }
    for (const f of list) {
      try {
        if (f.size > 25 * 1024 * 1024) throw new Error(f.name + ' is over 25 MB, which is far more than a word list. Is it the right file?');
        const r = await readFile(f);
        if (r.kind === 'text' && /"format"\s*:\s*"hacek-project"/.test(r.text.slice(0, 4000))) { openDeckText(r.text, f.name); return; }
        if (isSample) startOwn();
        const res = r.kind === 'sheets'
          ? H.importSheets(project, f.name, r.sheets, { today: TODAY, format: r.format })
          : H.importText(project, f.name, r.text, { today: TODAY, encoding: r.encoding });
        if (r.kind === 'sheets') res.report.encoding = r.encoding;
        raw.set(f.name, r);
        added += res.report.added; read += res.report.read; problems += res.report.problems.length;
        known += res.report.known;
        if (!res.report.read) errors.push(f.name + ': no words found. ' + (res.report.problems[0] ? res.report.problems[0].reason : 'Is it a word list?'));
      } catch (e) { errors.push(e.message); }
    }
    changed();
    if (view !== 'in') view = 'in';
    render();
    const ms = Math.round(performance.now() - t0);
    if (errors.length) toast(errors[0]);
    else if (!added && read) toast((read === known ? 'All ' + plural(read, 'word') : plural(known, 'word') + ' of ' + read) + ' were already in your deck; nothing new to add.')
    else toast('Added ' + plural(added, 'new word') + ' from ' + plural(read, 'row') + (problems ? '; ' + plural(problems, 'row') + ' could not be read (see below)' : '') + '.' + (ms > 1500 ? ' (' + (ms / 1000).toFixed(1) + ' s)' : ''));
  }
  function startOwn() {
    project = H.emptyProject(TODAY);
    isSample = false; deckName = 'Your deck'; raw.clear(); session = null; cache = null; issuesCache = null;
  }
  function openDeckText(text, name) {
    try {
      const p = H.parseProject(text);
      project = p; isSample = false; session = null; raw.clear(); cache = null; issuesCache = null;
      deckName = (name || 'Your deck').replace(/\.hacek\.json$|\.json$/i, '').replace(/^hacek-/i, '') || 'Your deck';
      changed();
      view = 'drill';
      render();
      toast('Opened ' + deckName + ': ' + plural(p.cards.length, 'word') + ', ' + plural(p.log.length, 'answer') + ' so far.');
    } catch (e) { toast(e.message); }
  }

  function remap(sourceName, col, role) {
    const r = raw.get(sourceName);
    const s = project.sources.find(x => x.name === sourceName);
    if (!r || !s) return;
    const roles = s.columns.map(c => ({ role: c.role, lang: c.lang }));
    roles[col] = { role, lang: role === 'term' ? (roles[col].lang || null) : null };
    // Cards from this file with no answers yet are read again with the new columns.
    const keep = new Set(Object.keys(project.states));
    project.cards = project.cards.filter(c => c.source !== sourceName || keep.has(c.id));
    const res = r.kind === 'sheets' ? H.importSheets(project, sourceName, r.sheets, { today: TODAY, roles, format: r.format }) : H.importText(project, sourceName, r.text, { today: TODAY, encoding: r.encoding, roles });
    if (r.kind === 'sheets') res.report.encoding = r.encoding;
    changed(); render();
    toast('Read ' + sourceName + ' again: ' + plural(res.report.read, 'word') + '.');
  }

  // ---------------------------------------------------------------- 2. check
  function renderCheck() {
    const d = derived();
    const fixes = d.issues.filter(i => i.severity === 'fix'), checks = d.issues.filter(i => i.severity === 'check'), infos = d.issues.filter(i => i.severity === 'info');
    let h = '<div class="view-head"><div><h2>Check</h2><p class="result">' + (fixes.length ? '<em>' + plural(fixes.length, 'fix', 'fixes') + '</em> worth making' + (checks.length ? ', ' + plural(checks.length, 'card') + ' to look at' : '') : checks.length ? plural(checks.length, 'card') + ' to look at' : 'Your deck looks tidy') + '</p>'
      + '<p>Duplicates, words typed without their accents, Czech and Slovak mixed up, pinyin that is not Mandarin. Fixes keep every answer you have given.</p></div>'
      + (fixes.length ? '<button type="button" class="btn primary" data-act="fix-all">' + (fixes.length === 1 ? 'Make the fix' : 'Make the ' + fixes.length + ' fixes') + '</button>' : '') + '</div>';
    h += '<div class="cols">';
    h += '<div>';
    const sev = { fix: '!', check: '?', info: 'i' };
    const issueRow = i => '<div class="issue"><span class="sev ' + i.severity + '" aria-hidden="true">' + sev[i.severity] + '</span><p>' + esc(i.message) + '</p>'
      + (i.fix ? '<button type="button" class="btn small" data-act="fix" data-id="' + esc(i.id) + '">' + fixLabel(i) + '</button>' : (i.severity === 'check' ? '<button type="button" class="btn small quiet" data-act="edit" data-id="' + esc(i.cards[0]) + '">Edit card</button>' : '<span></span>')) + '</div>';
    if (fixes.length || checks.length) h += '<div>' + fixes.concat(checks).map(issueRow).join('') + '</div>';
    else h += '<p class="muted">Nothing to fix. New files are checked as they come in.</p>';
    if (infos.length) h += '<details class="more"' + (ui.showNotes ? ' open' : '') + ' data-act="notes"><summary>' + plural(infos.length, 'note') + ' worth knowing (look-alike words, synonyms)</summary>' + infos.map(issueRow).join('') + '</details>';
    h += '</div>';
    h += '<div>' + renderDeckTable() + '</div>';
    h += '</div>';
    return h;
  }
  function fixLabel(i) {
    return { merge: 'Merge', combine: 'Combine meanings', lang: 'File as ' + H.langName(i.fix.lang), swap: 'Turn round' }[i.fix.type] || 'Fix';
  }

  function deckRows() {
    const q = H.stripMarks(ui.search.trim().toLowerCase());
    let rows = project.cards.filter(c => (!ui.lang || c.lang === ui.lang) && (!ui.tag || c.tags.includes(ui.tag))
      && (!q || H.stripMarks((c.term + ' ' + c.reading + ' ' + c.meaning + ' ' + c.notes).toLowerCase()).includes(q)));
    if (ui.sort === 'alpha') {
      const keys = new Map(rows.map(c => [c.id, c.lang + '\u0000' + H.collationKey(c.term, c.lang)]));
      rows = rows.slice().sort((a, b) => { const x = keys.get(a.id), y = keys.get(b.id); return x < y ? -1 : x > y ? 1 : 0; });
    }
    if (ui.sort === 'recent') rows = rows.slice().reverse();
    if (ui.sort === 'weak') {
      const lapses = c => { const s = project.states[c.id] || {}; return Math.max(s.recall ? s.recall.lapses || 0 : 0, s.produce ? s.produce.lapses || 0 : 0); };
      rows = rows.slice().sort((a, b) => lapses(b) - lapses(a));
    }
    return rows;
  }
  function renderDeckTable() {
    const tags = Array.from(new Set(project.cards.flatMap(c => c.tags))).sort();
    const langs = Array.from(new Set(project.cards.map(c => c.lang))).sort();
    const rows = deckRows();
    const shown = ui.showAll ? rows : rows.slice(0, 120);
    let h = '<h3 class="group-title">Your deck <span class="count">' + plural(rows.length, 'word') + (rows.length !== project.cards.length ? ' of ' + project.cards.length : '') + '</span></h3>';
    h += '<div class="deck-tools"><label class="field"><span class="sr">Search the deck</span><input type="search" id="deck-search" placeholder="Search words, pinyin or meanings" value="' + esc(ui.search) + '"></label>'
      + '<label class="field"><span class="sr">Language</span><select id="deck-lang"><option value="">All languages</option>' + langs.map(l => '<option value="' + l + '"' + (l === ui.lang ? ' selected' : '') + '>' + H.langName(l) + '</option>').join('') + '</select></label>'
      + '<label class="field"><span class="sr">Tag</span><select id="deck-tag"><option value="">All tags</option>' + tags.map(t => '<option value="' + esc(t) + '"' + (t === ui.tag ? ' selected' : '') + '>' + esc(t) + '</option>').join('') + '</select></label>'
      + '<label class="field"><span class="sr">Order</span><select id="deck-sort"><option value="alpha"' + (ui.sort === 'alpha' ? ' selected' : '') + '>A to Z</option><option value="recent"' + (ui.sort === 'recent' ? ' selected' : '') + '>Newest first</option><option value="weak"' + (ui.sort === 'weak' ? ' selected' : '') + '>Most forgotten first</option></select></label></div>';
    h += '<div class="deck-scroll"><table class="deck"><thead><tr><th>Word</th><th>Meaning</th><th>Next</th><th>Tags</th><th><span class="sr">Edit</span></th></tr></thead><tbody>';
    shown.forEach(c => {
      if (ui.editing === c.id) { h += '<tr><td colspan="5">' + renderEdit(c) + '</td></tr>'; return; }
      h += '<tr' + (c.suspended ? ' style="opacity:.55"' : '') + '><td>' + langTag(c.lang) + '<span class="term">' + termHtml(c) + '</span>' + (c.reading ? '<div class="reading">' + esc(c.reading) + '</div>' : '') + '</td><td>' + esc(c.meaning) + (c.notes ? '<div class="tags">' + esc(c.notes) + '</div>' : '') + '</td><td class="state">' + esc(stateText(c)) + '</td><td class="tags">' + esc(c.tags.join(', ')) + '</td><td><button type="button" class="btn small quiet" data-act="edit" data-id="' + c.id + '" aria-label="Edit ' + esc(c.term) + '">Edit</button></td></tr>';
    });
    h += '</tbody></table></div>';
    if (rows.length > shown.length) h += '<p style="margin-top:12px"><button type="button" class="btn small" data-act="show-all">Show all ' + rows.length + '</button></p>';
    return h;
  }
  function renderEdit(c) {
    return '<form class="edit-card" data-act="save-card" data-id="' + c.id + '" id="edit-form">'
      + '<label class="field">Word<input type="text" name="term" value="' + esc(c.term) + '" required></label>'
      + '<label class="field">Meaning<input type="text" name="meaning" value="' + esc(c.meaning) + '" required></label>'
      + '<label class="field">Pinyin<input type="text" name="reading" value="' + esc(c.reading) + '" placeholder="Tone numbers become marks"></label>'
      + '<label class="field">Language<select name="lang">' + Object.keys(H.LANGS).filter(k => k !== 'en').map(k => '<option value="' + k + '"' + (k === c.lang ? ' selected' : '') + '>' + H.langName(k) + '</option>').join('') + '</select></label>'
      + '<label class="field">Notes<input type="text" name="notes" value="' + esc(c.notes) + '"></label>'
      + '<label class="field">Tags (comma separated)<input type="text" name="tags" value="' + esc(c.tags.join(', ')) + '"></label>'
      + '<div class="row wide"><button type="submit" class="btn primary small">Save card</button><button type="button" class="btn small quiet" data-act="cancel-edit">Cancel</button><span style="flex:1"></span>'
      + '<button type="button" class="btn small quiet" data-act="suspend" data-id="' + c.id + '">' + (c.suspended ? 'Bring back into drills' : 'Leave out of drills') + '</button><button type="button" class="btn small danger" data-act="delete" data-id="' + c.id + '">' + (ui.confirm === 'delete:' + c.id ? 'Press again to delete it and its answers' : 'Delete') + '</button></div></form>';
  }
  function saveCard(form) {
    const c = cardById(form.dataset.id);
    if (!c) return;
    const f = new FormData(form);
    const term = H.squash(f.get('term')), meaning = H.squash(f.get('meaning'));
    if (!term || !meaning) { toast('A card needs a word and a meaning.'); return; }
    H.aliasCard(project, c);
    c.term = term; c.meaning = meaning; c.notes = H.squash(f.get('notes'));
    c.lang = f.get('lang');
    const reading = H.squash(f.get('reading'));
    c.reading = reading && /\d/.test(reading) && H.parsePinyin(reading).ok ? H.pinyinMarks(reading) : reading;
    c.tags = String(f.get('tags')).split(',').map(t => H.squash(t)).filter(Boolean);
    ui.editing = null;
    changed(); render();
    toast('Saved ' + c.term + '.');
  }

  // ---------------------------------------------------------------- listening: the browser's own voices, offline on most systems
  const SPEECH = typeof window.speechSynthesis !== 'undefined' && typeof window.SpeechSynthesisUtterance !== 'undefined';
  const VOICE_LANG = { cs: 'cs', sk: 'sk', zh: 'zh', de: 'de', fr: 'fr', es: 'es', pl: 'pl', it: 'it', ru: 'ru', uk: 'uk', hu: 'hu', pt: 'pt', ja: 'ja' };
  let voices = [];
  function loadVoices() { if (!SPEECH) return; try { voices = window.speechSynthesis.getVoices() || []; } catch (e) { voices = []; } }
  function voiceFor(lang) {
    const want = VOICE_LANG[lang];
    if (!want) return null;
    const list = voices.filter(v => String(v.lang || '').toLowerCase().replace('_', '-').split('-')[0] === want);
    if (lang === 'zh') return list.find(v => /cn|hans/i.test(v.lang)) || list[0] || null;
    return list.find(v => v.localService) || list[0] || null;
  }
  function speak(text, lang) {
    const v = voiceFor(lang);
    if (!v) return false;
    try {
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.voice = v; u.lang = v.lang; u.rate = 0.85;
      window.speechSynthesis.speak(u);
      return true;
    } catch (e) { return false; }
  }
  function sayable(card) { return H.termAlts(card.term)[0] || card.term; }
  function speakableLangs() { return Array.from(new Set(project.cards.map(c => c.lang))).filter(l => voiceFor(l)); }
  const SPEAKER = '<svg viewBox="0 0 24 24" aria-hidden="true" width="22" height="22"><path d="M4 9h4l5-4v14l-5-4H4z" fill="currentColor"/><path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';
  function hearButton(card, label) {
    if (!voiceFor(card.lang)) return '';
    return '<button type="button" class="hear" data-act="hear" data-id="' + card.id + '" aria-label="' + esc(label || 'Hear it') + '" title="' + esc(label || 'Hear it') + '">' + SPEAKER + '</button>';
  }
  if (SPEECH) {
    loadVoices();
    try { window.speechSynthesis.addEventListener('voiceschanged', () => { const had = voices.length; loadVoices(); if (voices.length !== had && !(session && !session.finished)) render(); }); } catch (e) { /* older browsers */ }
  }

  // ---------------------------------------------------------------- 3. drill
  function askFor(card, dir) {
    if (dir === 'recall') return 'What does it mean?';
    if (isZh(card)) return project.settings.zhAnswer === 'hanzi' || !card.reading ? 'Write it in characters' : 'Write it in pinyin, with tones (numbers are fine: ni3 hao3)';
    return 'Write it in ' + H.langName(card.lang);
  }
  const KEYS = {
    cs: ['á', 'č', 'ď', 'é', 'ě', 'í', 'ň', 'ó', 'ř', 'š', 'ť', 'ú', 'ů', 'ý', 'ž'],
    sk: ['á', 'ä', 'č', 'ď', 'é', 'í', 'ĺ', 'ľ', 'ň', 'ó', 'ô', 'ŕ', 'š', 'ť', 'ú', 'ý', 'ž'],
    de: ['ä', 'ö', 'ü', 'ß'], fr: ['é', 'è', 'ê', 'à', 'ç', 'ô', 'û', 'ï'], es: ['á', 'é', 'í', 'ñ', 'ó', 'ú', 'ü', '¿', '¡'], pl: ['ą', 'ć', 'ę', 'ł', 'ń', 'ó', 'ś', 'ź', 'ż']
  };

  function startSession(kind) {
    let queue;
    if (kind === 'write-new') {
      const ids = Array.from(new Set(project.log.filter(e => e.t === TODAY && e.st === 'n' && e.d === 'r').map(e => e.c)));
      queue = ids.filter(cid => { const c = cardById(cid); const st = H.getState(project, cid, 'produce'); return c && !c.suspended && (!st || st.st === 'new'); })
        .map(cid => ({ id: cid, dir: 'produce', kind: 'practice' }));
    } else if (kind === 'listen') {
      const langs = speakableLangs();
      if (!langs.length) { toast('This device has no voice for ' + Array.from(new Set(project.cards.map(c => H.langName(c.lang)))).join(', ') + '. Add one in your system\u2019s speech settings, then reload.'); return; }
      const a = derived().analysis;
      const weak = a.letters.filter(L => L.slips > 0).slice(0, 4).map(L => L.letter);
      const pool = project.cards.filter(c => !c.suspended && langs.includes(c.lang) && (c.lang !== 'zh' || c.reading));
      const score = c => (weak.some(w => H.clusters(c.term.toLowerCase()).includes(w)) ? 0 : 1) + ((project.states[c.id] || {}).recall ? 0 : 2);
      const picked = pool.slice().sort((x, y) => score(x) - score(y) || (H.fnv1a(x.id + TODAY) < H.fnv1a(y.id + TODAY) ? -1 : 1)).slice(0, 20);
      queue = picked.map(c => ({ id: c.id, dir: 'produce', kind: 'practice', mode: 'listen' }));
    } else if (kind === 'letters' || kind === 'leeches') {
      const a = derived().analysis;
      let ids = [];
      if (kind === 'letters') H.practiceSets(project, a, 3).forEach(s => s.words.forEach(w => { const c = project.cards.find(x => x.term === w && !x.suspended); if (c && !ids.includes(c.id)) ids.push(c.id); }));
      else ids = a.leeches.filter(l => !l.suspended).map(l => l.id);
      queue = ids.slice(0, 20).map(id => ({ id, dir: kind === 'letters' ? 'produce' : 'recall', kind: 'practice' }));
      if (kind === 'leeches') queue = queue.concat(ids.slice(0, 20).map(id => ({ id, dir: 'produce', kind: 'practice' })));
    } else queue = H.buildQueue(project, TODAY);
    if (!queue.length) { toast(kind ? 'Nothing to practise yet.' : 'Nothing waiting today. Come back tomorrow, or practise your weak letters.'); return; }
    session = { kind: kind || 'due', queue, pos: 0, shown: {}, results: [], answered: false, finished: false, startLog: project.log.length };
    nextCard();
  }
  function nextCard() {
    if (session.pos >= session.queue.length) { session.finished = true; session.cur = null; changed(); render(); return; }
    const item = session.queue[session.pos];
    const card = cardById(item.id);
    if (!card) { session.pos++; nextCard(); return; }
    const key = item.id + item.dir;
    session.shown[key] = (session.shown[key] || 0) + 1;
    session.cur = { item, card, typed: '', mark: null, hinted: false, retried: false };
    session.answered = false;
    render();
    if (item.mode === 'listen') speak(sayable(card), card.lang);
  }
  function renderDrill() {
    const a = derived().analysis;
    const running = session && !session.finished;
    let h = '<div class="view-head' + (running ? ' slim' : '') + '"><div><h2>Drill</h2>';
    if (!session) h += '<p>Type each answer. Missing háčky, mixed-up tones and small typos are marked as slips, not as wrong, and Patterns keeps count of them.</p>';
    else if (session.finished) h += '<p class="result">Drill finished</p>';
    else h += '<p class="result">' + esc(session.kind === 'due' ? 'Today’s drill' : session.kind === 'letters' ? 'Practising your weak letters' : session.kind === 'listen' ? 'Dictation: hear it, write it' : session.kind === 'write-new' ? 'Writing today\u2019s new words' : 'Practising stubborn words') + '</p>';
    h += '</div></div>';
    h += '<div class="drill-wrap' + (running ? ' running' : '') + '"><div>';
    if (!session) h += renderDrillStart(a);
    else if (session.finished) h += renderDone();
    else h += renderCard();
    h += '</div>' + renderDrillSide(a) + '</div>';
    if (!session || session.finished) h += renderPlan();
    return h;
  }

  // ---------------------------------------------------------------- ready by a date
  function renderPlan() {
    const f = ui.planForm || { target: H.addDays(TODAY, 56), lang: '', tag: '', minutes: 20 };
    const tags = Array.from(new Set(project.cards.flatMap(c => c.tags))).sort();
    const langs = Array.from(new Set(project.cards.map(c => c.lang))).sort();
    let h = '<hr class="rule"><section id="plan" aria-labelledby="plan-title"><div class="view-head"><div><h2 id="plan-title">Ready by a date</h2>'
      + '<p>An exam, a trip, the end of a course: choose the date and the words, and see how many new words a day it takes and what that does to your daily drill.</p></div></div>';
    h += '<form class="plan-form" data-act="plan"><label class="field">Ready by<input type="date" name="target" min="' + H.addDays(TODAY, 1) + '" value="' + esc(f.target) + '" required></label>'
      + '<label class="field">Words<select name="tag"><option value="">All tags</option>' + tags.map(t => '<option value="' + esc(t) + '"' + (t === f.tag ? ' selected' : '') + '>' + esc(t) + '</option>').join('') + '</select></label>'
      + '<label class="field">Language<select name="lang"><option value="">All languages</option>' + langs.map(l => '<option value="' + l + '"' + (l === f.lang ? ' selected' : '') + '>' + H.langName(l) + '</option>').join('') + '</select></label>'
      + '<label class="field">Minutes a day<input type="number" name="minutes" min="5" max="180" value="' + f.minutes + '"></label>'
      + '<button type="submit" class="btn primary">Plan it</button></form>';
    const p = ui.plan;
    if (p && p.error) h += '<p class="result" style="margin-top:18px">' + esc(p.error) + '</p>';
    else if (p) {
      const what = p.tag ? '\u201c' + esc(p.tag) + '\u201d' : p.lang ? 'your ' + esc(H.langName(p.lang)) + ' words' : 'your words';
      const lead = p.newWords
        ? '<em>' + plural(p.perDay, 'new word') + '</em> a day until ' + esc(LONG(p.lastNewDate)) + ', then ' + plural(p.spareDays, 'day') + ' of revision'
        : 'All ' + plural(p.words, 'word') + ' are started: keep up the daily drill';
      h += '<div class="plan-out"><p class="result" style="margin-top:22px">' + lead + '</p>';
      h += '<div class="figs"><div class="fig"><b>' + (p.avgMinutes < 1 ? 'under 1' : Math.round(p.avgMinutes)) + ' min</b><span>a day on average (' + (p.fits ? 'fits your ' : 'more than your ') + p.budget + ')</span></div>'
        + '<div class="fig"><b>' + p.peakMinutes + ' min</b><span>on the busiest day, ' + esc(LONG(p.peakDate)) + '</span></div>'
        + '<div class="fig"><b>' + Math.round(100 * p.readiness) + '%</b><span>of ' + what + ' recalled on ' + esc(LONG(p.target)) + ' (estimate)</span></div>'
        + '<div class="fig"><b>' + p.words + '</b><span>words, ' + p.newWords + ' not started</span></div></div>';
      if (!p.fits) h += '<p class="subtle">To fit ' + p.budget + ' minutes a day, start sooner than ' + esc(LONG(TODAY)) + ' would allow, choose fewer words (one tag at a time), or move the date.</p>';
      h += planChart(p);
      h += '<div class="row" style="margin-top:14px">' + (p.newWords ? '<button type="button" class="btn primary" data-act="plan-use">Use ' + plural(p.perDay, 'new word') + ' a day' + (p.tag ? ' from \u201c' + esc(p.tag) + '\u201d' : '') + '</button>' : '')
        + '<button type="button" class="btn" data-act="plan-ics">Download the plan as a calendar</button></div>'
        + '<p class="subtle" style="margin-top:8px">Played forward 16 times from your answers so far, at about 8 seconds an answer. A guide, not a promise.</p></div>';
    }
    h += '</section>';
    return h;
  }
  function planChart(p) {
    const W = chartWidth(1), Hh = 200, pad = 34, n = p.daily.length, bw = (W - pad) / n;
    const max = Math.max(5, ...p.daily.map(d => d.minutes), p.budget);
    const y = v => 16 + (Hh - 46) * (1 - v / max);
    let s = '<svg class="chart" viewBox="0 0 ' + W + ' ' + Hh + '" role="img" aria-label="Minutes a day from ' + esc(LONG(p.today)) + ' to ' + esc(LONG(p.target)) + ': average ' + Math.round(p.avgMinutes) + ', busiest ' + p.peakMinutes + '">';
    [0, .5, 1].forEach(k => { s += '<line x1="' + pad + '" x2="' + W + '" y1="' + y(max * k).toFixed(1) + '" y2="' + y(max * k).toFixed(1) + '" stroke="#808080"/><text x="' + (pad - 6) + '" y="' + (y(max * k) + 4).toFixed(1) + '" text-anchor="end">' + Math.round(max * k) + '</text>'; });
    p.daily.forEach((d, i) => {
      const x = pad + i * bw;
      s += '<rect x="' + (x + 0.5).toFixed(1) + '" y="' + y(d.minutes).toFixed(1) + '" width="' + Math.max(1, bw - 1.5).toFixed(1) + '" height="' + (y(0) - y(d.minutes)).toFixed(1) + '" fill="' + (d.new ? '#000080' : '#993366') + '"' + (bw > 7 && d.minutes > 0 ? ' stroke="#000"' : '') + '><title>' + esc(LONG(d.date)) + ': ' + (d.new ? d.new + ' new, ' : '') + d.reviews + ' reviews, ' + d.minutes + ' min</title></rect>';
    });
    s += '<line x1="' + pad + '" x2="' + W + '" y1="' + y(p.budget).toFixed(1) + '" y2="' + y(p.budget).toFixed(1) + '" stroke="#000" stroke-dasharray="6 4" stroke-width="1.5"/><text x="' + (W - 4) + '" y="' + (y(p.budget) - 6).toFixed(1) + '" text-anchor="end" class="val">your ' + p.budget + ' min</text>';
    s += '<text x="' + pad + '" y="' + (Hh - 8) + '">' + esc(LONG(p.today)) + '</text><text x="' + (W - 3) + '" y="' + (Hh - 8) + '" text-anchor="end">' + esc(LONG(p.target)) + '</text></svg>';
    return s + '<p class="legend"><span><i style="background:#000080"></i>days with new words</span><span><i style="background:#993366"></i>revision only</span></p>';
  }
  function renderDrillStart(a) {
    const total = a.dueToday + a.newToday;
    let h = '<div class="flash start"><div class="flash-top"><span>' + esc(LONG(TODAY)) + '</span><span>' + plural(a.cards, 'word') + ' in the deck</span></div>';
    if (total) {
      h += '<p class="word count" style="--n:' + Math.max(3.2, String(total).length) + '">' + total + '</p><p class="prompt meaning">waiting today: ' + plural(a.dueToday, 'word') + ' to review, ' + a.newToday + ' new</p>'
        + '<p class="prompt-note">About ' + plural(Math.max(1, Math.round(total * 9 / 60)), 'minute') + '.' + (project.settings.directions === 'both' ? ' Writing a word comes the day after you first read it.' : '') + '</p>'
        + '<div class="row"><button type="button" class="btn primary big huge" data-act="start">Start the drill</button></div>';
    } else {
      const next = a.forecast.find(f => f.due > 0 && f.date > TODAY);
      h += '<p class="flash-ask">All done for today</p><p class="prompt meaning big-line">' + (next ? plural(next.due, 'word') + ' come back ' + (H.dayNum(next.date) - H.dayNum(TODAY) === 1 ? 'tomorrow' : 'on ' + LONG(next.date)) : 'Bring in some words to start') + '</p>';
    }
    const can = speakableLangs();
    h += '<div class="flash-foot"><span>Want more?</span><span class="row" style="gap:4px 16px">'
      + (a.letters.some(L => L.slips > 0) ? '<button type="button" class="btn link" data-act="practice" data-kind="letters">Practise your weak letters</button>' : '')
      + (can.length ? '<button type="button" class="btn link" data-act="practice" data-kind="listen">Dictation: hear a word, write it</button>' : '') + '</span></div>';
    if (!can.length) h += '<p class="prompt-note" style="margin-top:6px">' + (SPEECH ? 'Dictation needs a Czech, Slovak or Chinese voice on this device. Add one in your system\u2019s speech settings and reload to hear words aloud.' : 'This browser cannot speak, so dictation is not available here.') + '</p>';
    h += '</div>';
    return h;
  }
  function promptHtml(card, dir) {
    if (dir === 'recall') {
      const zh = CJK.test(card.term);
      return '<p class="prompt word' + (zh ? ' zh' : '') + '" style="--n:' + lettersWide(card.term) + '"' + (zh ? ' lang="zh"' : ' lang="' + esc(card.lang) + '"') + '>' + esc(card.term) + '</p>'
        + '<p class="prompt-sub">' + (isZh(card) && project.settings.showPinyin && card.reading && zh ? esc(card.reading) : '') + '</p>';
    }
    return '<p class="prompt word meaning" style="--n:' + lettersWide(card.meaning) + '">' + esc(card.meaning) + '</p><p class="prompt-sub"></p>';
  }
  function renderCard() {
    const { item, card, mark } = session.cur;
    const left = session.queue.length - session.pos;
    let h = '<div class="journey" aria-live="polite"><span>' + (session.pos + 1) + ' of ' + session.queue.length + '</span><div class="track" aria-hidden="true"><span style="width:' + pct(session.pos, session.queue.length) + '%"></span></div><span>' + left + ' left</span></div>';
    h += '<div class="flash' + (session.answered ? ' answered ' + item.dir : '') + '" id="flash"><div class="flash-top"><span>' + langTag(card.lang) + (item.kind === 'new' ? 'New word' : item.kind === 'practice' ? 'Practice' : item.kind === 'review' ? 'Review' : 'Still learning') + '</span><span>' + esc(card.tags.slice(0, 2).join(', ')) + '</span></div>';
    if (item.mode === 'listen') h += '<p class="flash-ask">Write what you hear' + (isZh(card) ? ', in pinyin with tones' : '') + '</p><div class="listen-row"><button type="button" class="hear big-hear" data-act="hear" data-id="' + card.id + '" aria-label="Play the word again">' + SPEAKER + '<span>Play it again</span></button></div>';
    else h += '<p class="flash-ask">' + esc(askFor(card, item.dir)) + '</p>' + promptHtml(card, item.dir).replace('</p>', (item.dir === 'recall' ? hearButton(card) : '') + '</p>');
    const hint = session.cur.hinted ? hintText(card, item.dir) : '';
    h += '<p class="prompt-note">' + esc([item.dir === 'produce' && card.notes && item.mode !== 'listen' ? card.notes : '', hint].filter(Boolean).join(' \u00b7 ')) + '</p>';
    if (!session.answered) {
      const ph = item.dir === 'recall' ? 'Type the meaning' : (isZh(card) && project.settings.zhAnswer !== 'hanzi' && card.reading ? 'e.g. xie4xie5 or xièxie' : 'Type it in ' + H.langName(card.lang));
      h += '<form class="answer-row" data-act="answer"><label class="sr" for="answer">Your answer</label><input class="answer" id="answer" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" enterkeyhint="done" lang="' + (item.dir === 'recall' ? 'en' : esc(card.lang)) + '" placeholder="' + esc(ph) + '" value="' + esc(session.cur.typed) + '"><button type="submit" class="btn primary big">Check</button></form>';
      if (item.dir === 'produce') {
        if (isZh(card) && project.settings.zhAnswer !== 'hanzi' && card.reading) h += '<div class="keys" aria-label="Tone marks">' + [1, 2, 3, 4].map(t => '<button type="button" class="key tone" data-act="tone" data-tone="' + t + '" aria-label="Tone ' + t + ' on the last syllable">' + ['ā', 'á', 'ǎ', 'à'][t - 1] + ' ' + t + '</button>').join('') + '<button type="button" class="key" data-act="key" data-ch="ü">ü</button></div>';
        else if (KEYS[card.lang]) h += '<div class="keys" aria-label="Accented letters">' + KEYS[card.lang].map(k => '<button type="button" class="key" data-act="key" data-ch="' + k + '" aria-label="Insert ' + k + '">' + k + '</button>').join('') + '</div>';
      }
      h += '<div class="flash-foot"><button type="button" class="btn link" data-act="hint">' + (session.cur.hinted ? 'Hint shown' : 'Show the first letter') + '</button><button type="button" class="btn link" data-act="dontknow">I don’t know</button></div>';
      h += '<p class="key-tips"><kbd>Enter</kbd> checks it.' + (item.dir === 'produce' && (KEYS[card.lang] || isZh(card)) ? ' <kbd>\u2191</kbd> changes the ' + (isZh(card) ? 'tone of the last syllable.' : 'accent on the letter you just typed.') : '') + '</p>';
    } else h += renderVerdict(card, item, mark);
    h += '</div>';
    return h;
  }
  function hintText(card, dir) {
    const ans = dir === 'recall' ? H.meaningAlts(card.meaning, card.term)[0] || card.meaning : (isZh(card) && card.reading ? card.reading : H.termAlts(card.term)[0]);
    const first = Array.from(ans.replace(/^(to|a|an|the)\s+/i, ''))[0] || '';
    return 'Starts with “' + first + '”';
  }
  const VERDICT = {
    right: ['Right', 'right'], override: ['Right', 'right'], accent: ['Nearly: accents', 'near'], spelling: ['Nearly: i or y', 'near'],
    tone: ['Nearly: tones', 'near'], typo: ['Nearly: a typo', 'near'], close: ['Close', 'near'], wrong: ['Not this time', 'wrong'], blank: ['Here it is', 'wrong'],
    synonym: ['Another word', 'retry'], 'other-language': ['Other language', 'retry']
  };
  function diffHtml(card, item, mark, typed) {
    if (typed === undefined) typed = session.cur.typed;
    if (item.dir === 'recall') return '<span class="ok">' + esc(card.meaning) + '</span>';
    if (isZh(card)) {
      const p = H.parsePinyin(card.reading || '');
      const bad = (mark.slips || []).map(s => s[3]);
      const sy = p.ok ? p.syllables.map(s => { const txt = H.syllableWithMark(s.base, s.tone); const i = bad.indexOf(s.base); if (i >= 0) { bad.splice(i, 1); return '<span class="x">' + esc(txt) + '</span>'; } return esc(txt); }).join(' ') : esc(card.reading);
      return (card.reading ? sy + ' ' : '') + '<span class="zh" lang="zh">' + esc(card.term) + '</span>';
    }
    if ((mark.verdict === 'accent' || mark.verdict === 'spelling') && mark.matched) {
      const e = H.clusters(mark.matched), t = H.clusters(H.normTarget(typed));
      return e.map((c, i) => (t[i] !== undefined && t[i] !== c ? '<span class="x">' + esc(c) + '</span>' : esc(c))).join('');
    }
    return esc(card.term);
  }
  function renderVerdict(card, item, mark) {
    const [label, cls] = VERDICT[mark.verdict] || ['Checked', 'near'];
    let h = '<div class="verdict" aria-live="assertive"><span class="stamp ' + cls + '">' + esc(label) + '</span><div class="answer-out"><div class="diff" style="--n:' + lettersWide(item.dir === 'recall' ? card.meaning : isZh(card) ? (card.reading || '') + ' ' + card.term : card.term) + '" lang="' + (item.dir === 'recall' ? 'en' : esc(card.lang)) + '">' + diffHtml(card, item, mark) + (item.dir === 'produce' ? hearButton(card, 'Hear it said') : '') + '</div>';
    if (item.mode === 'listen') h += '<div class="typed">It means: ' + esc(card.meaning) + '</div>';
    if (session.cur.typed && mark.verdict !== 'right') h += '<div class="typed">You wrote: <s>' + esc(session.cur.typed) + '</s></div>';
    h += '</div>';
    const notes = (mark.notes || []).slice();
    (mark.slips || []).forEach(s => notes.push(H.slipLabel(s)));
    if (mark.retry && mark.other) notes.unshift('“' + mark.other.term + '” is your ' + (mark.verdict === 'other-language' ? H.langName(mark.other.lang) + ' ' : '') + 'word for this too. This card wants a different one: try again.');
    if (notes.length) h += '<ul class="vnotes">' + notes.map(n => '<li>' + esc(n) + '</li>').join('') + '</ul>';
    h += '</div>';
    if (mark.retry) {
      h += '<div class="row" style="margin-top:16px"><button type="button" class="btn primary big" data-act="retry">Try again</button></div>';
      return h;
    }
    const iv = item.kind === 'practice' ? null : H.previewIntervals(project, card.id, item.dir, TODAY);
    const names = ['Again', 'Hard', 'Good', 'Easy'];
    h += '<div class="grades" role="group" aria-label="How well did you know it?">' + names.map((n, i) => {
      const g = i + 1;
      return '<button type="button" class="grade' + (g === mark.grade ? ' suggest' : '') + '" data-act="grade" data-g="' + g + '"' + (g === mark.grade ? ' id="suggested"' : '') + '>' + n + '<small>' + (iv ? esc(shortInterval(iv[g])) : 'practice') + '</small><kbd>' + g + '</kbd></button>';
    }).join('') + '</div>';
    h += '<div class="flash-foot"><span>' + (mark.grade ? '<kbd>Enter</kbd> takes the suggestion, ' + names[mark.grade - 1] + '. <kbd>1</kbd> to <kbd>4</kbd> choose another.' : '') + '</span>' + (['right', 'override'].includes(mark.verdict) ? '' : '<button type="button" class="btn link" data-act="override">I was right</button>') + '</div>';
    return h;
  }
  function quietToast() { clearTimeout(toast.timer); $('#toast').classList.remove('show'); }
  function announce(text) { const l = $('#live'); if (l) { l.textContent = ''; setTimeout(() => { l.textContent = text; }, 30); } }
  function checkAnswer(typed) {
    quietToast();
    const { item, card } = session.cur;
    session.cur.typed = typed;
    let mark = H.markAnswer(project, card, item.dir, typed, { hinted: session.cur.hinted });
    if (mark.retry && session.cur.retried) mark = Object.assign({}, mark, { retry: false, verdict: 'wrong', grade: 1, notes: ['Still another card’s word. This one is below.'] });
    session.cur.mark = mark;
    session.answered = true;
    render();
    announce((VERDICT[mark.verdict] || ['Checked'])[0] + '. ' + (mark.expected || '') + '. ' + (mark.slips || []).map(H.slipLabel).join('. '));
    const s = $('#suggested') || $('[data-act="retry"]');
    if (s) s.focus({ preventScroll: true });
  }
  function grade(g) {
    const { item, mark, typed } = session.cur;
    session.undo = { pos: session.pos, queue: session.queue.slice(), shown: Object.assign({}, session.shown), results: session.results.length, log: project.log.length, id: item.id, states: JSON.stringify(project.states[item.id] || null) };
    const res = H.gradeItem(project, item, g, TODAY, mark, typed, item.kind === 'practice', item.mode);
    session.results.push({ item, g, verdict: mark ? mark.verdict : 'self' });
    session.pos++;
    const key = item.id + item.dir;
    // A word you are still learning comes back a few cards later, at most three times in one sitting.
    if (res.requeue && session.shown[key] < 3) session.queue.splice(Math.min(session.queue.length, session.pos + 4), 0, Object.assign({}, item, { kind: 'learning' }));
    cache = null;
    persist();
    nextCard();
  }
  // Take the last answer back, schedule and all, and ask that card again.
  function undoGrade() {
    const u = session && session.undo;
    if (!u) return;
    const states = JSON.parse(u.states);
    if (states) project.states[u.id] = states; else delete project.states[u.id];
    project.log.length = u.log;
    Object.assign(session, { pos: u.pos, queue: u.queue, shown: u.shown, finished: false, undo: null });
    session.results.length = u.results;
    session.shown[u.queue[u.pos].id + u.queue[u.pos].dir]--;
    cache = null;
    persist();
    nextCard();
    announce('Last answer taken back.');
  }
  function renderDone() {
    const r = session.results;
    const firsts = new Map();
    r.forEach(x => { const k = x.item.id + x.item.dir; if (!firsts.has(k)) firsts.set(k, x); });
    const f = Array.from(firsts.values());
    const ok = f.filter(x => x.g >= 3).length;
    const summary = H.sessionSummary(project, TODAY);
    let h = '<div class="flash done-card"><div class="flash-top"><span>' + esc(LONG(TODAY)) + '</span><span>' + plural(r.length, 'answer') + '</span></div>';
    h += '<p class="score"><b>Result:</b> ' + ok + ' of ' + f.length + ' right first time</p>';
    h += '<p class="prompt meaning done-line">' + (session.kind === 'due' ? 'That is today’s drill done.' : 'Practice done.') + '</p>';
    h += '<p class="prompt-note">Today so far, ready to send to a tutor or study partner:</p><div class="summary-text" id="summary-text">' + esc(summary) + '</div>';
    const firstReads = new Set(project.log.filter(e => e.t === TODAY && e.st === 'n' && e.d === 'r').map(e => e.c).filter(cid => { const st = H.getState(project, cid, 'produce'); return !st || st.st === 'new'; }));
    if (firstReads.size && session.kind !== 'write-new') h += '<p class="prompt-note">Writing today\u2019s new words starts tomorrow, so the schedule is not rushed. <button type="button" class="btn link" data-act="practice" data-kind="write-new">Try writing the ' + plural(firstReads.size, 'new word') + ' now</button> (practice only).</p>';
    h += '<div class="row"><button type="button" class="btn primary" data-act="copy-summary">Copy the summary</button><button type="button" class="btn" data-act="go" data-view="patterns">See your patterns</button>' + (isSample ? '' : '<button type="button" class="btn" data-act="save">Save the deck</button>') + '<button type="button" class="btn link" data-act="end">Close</button>' + (session.undo ? '<button type="button" class="btn link" data-act="undo-grade">Take back the last answer</button>' : '') + '</div>';
    h += '</div>';
    return h;
  }
  function renderDrillSide(a) {
    const s = project.settings;
    const langs = Array.from(new Set(project.cards.map(c => c.lang))).sort();
    let h = '<aside class="side">';
    if (session && !session.finished) {
      const done = session.results.length;
      const right = session.results.filter(x => x.g >= 3).length;
      h += '<p class="run-line">' + (done ? '<b>' + right + '</b> of <b>' + done + '</b> right so far. ' : '') + (session.kind !== 'due' ? 'Practice answers count in Patterns but do not move the schedule.' : 'Stop whenever you like: your answers are kept.') + ' <button type="button" class="btn link" data-act="end">Stop here</button>' + (session.undo ? ' <button type="button" class="btn link" data-act="undo-grade">Take back the last answer</button>' : '') + '</p>';
    } else {
      h += '<p class="run-line"><b>' + a.started + '</b> of ' + plural(a.cards, 'word') + ' started so far.</p>';
    }
    h += '<details class="more"><summary>Drill settings</summary><div class="settings-grid" style="grid-template-columns:1fr">'
      + '<label class="field">Directions<select data-set="directions"><option value="both"' + (s.directions === 'both' ? ' selected' : '') + '>Read and write</option><option value="recall"' + (s.directions === 'recall' ? ' selected' : '') + '>Read only (word to meaning)</option><option value="produce"' + (s.directions === 'produce' ? ' selected' : '') + '>Write only (meaning to word)</option></select></label>'
      + '<label class="field">New words a day<input type="number" min="0" max="100" data-set="newPerDay" value="' + s.newPerDay + '"></label>'
      + '<label class="field">Accent and tone slips count as<select data-set="slipGrade"><option value="2"' + (s.slipGrade === 2 ? ' selected' : '') + '>Hard (recommended)</option><option value="1"' + (s.slipGrade === 1 ? ' selected' : '') + '>Again: be strict</option><option value="3"' + (s.slipGrade === 3 ? ' selected' : '') + '>Good: be lenient</option></select></label>'
      + (langs.includes('zh') ? '<label class="field">Mandarin answers<select data-set="zhAnswer"><option value="pinyin"' + (s.zhAnswer === 'pinyin' ? ' selected' : '') + '>Pinyin (characters also accepted)</option><option value="hanzi"' + (s.zhAnswer === 'hanzi' ? ' selected' : '') + '>Characters</option></select></label>'
        + '<label class="check-row"><input type="checkbox" data-set="showPinyin"' + (s.showPinyin ? ' checked' : '') + '> Show pinyin under characters</label><label class="check-row"><input type="checkbox" data-set="markTones"' + (s.markTones ? ' checked' : '') + '> Mark tones</label>' : '')
      + (langs.length > 1 ? '<fieldset style="border:0;padding:0;margin:0"><legend class="subtle">Languages in the drill</legend>' + langs.map(l => '<label class="check-row"><input type="checkbox" data-set-lang="' + l + '"' + (!s.langs.length || s.langs.includes(l) ? ' checked' : '') + '> ' + H.langName(l) + '</label>').join('') + '</fieldset>' : '')
      + '</div></details></aside>';
    return h;
  }

  // ---------------------------------------------------------------- 4. patterns
  function renderPatterns() {
    const a = derived().analysis;
    const t = a.tones;
    const topTone = t.slips[0];
    let lead;
    if (a.top) lead = '<em>' + esc(a.top.letter) + '</em> is your slipperiest letter: ' + (a.top.dropped >= a.top.swapped ? 'its ' + esc(a.top.mark) + ' went missing' : 'it was mixed up') + ' in ' + a.top.slips + ' of ' + a.top.opp + ' answers';
    else if (topTone) lead = 'Tone ' + topTone.e + ' written as ' + (topTone.t ? 'tone ' + topTone.t : 'no tone') + ', ' + plural(topTone.n, 'time');
    else lead = a.answers ? 'No slips worth showing yet' : 'Drill a few days and your patterns appear here';
    let h = '<div class="view-head"><div><h2>Patterns</h2><p class="result">' + lead + '</p><p>Counted from the words you wrote yourself, against how often each letter or tone came up. Practising the few that slip most fixes most of the marks you lose.</p></div>'
      + (a.letters.some(L => L.slips > 0) ? '<button type="button" class="btn primary" data-act="practice" data-kind="letters">Practise these letters</button>' : '') + '</div>';
    h += '<div class="cols even">';
    h += '<div><h3 class="group-title">Accented letters <span class="count">' + (a.letters.length ? 'slips out of answers that needed the letter' : '') + '</span></h3>';
    const letters = a.letters.filter(L => L.opp >= 3);
    if (!letters.length) h += '<p class="muted">Write some words in Czech or Slovak in a drill and each accented letter is counted here.</p>';
    else {
      const max = Math.max(...letters.map(L => L.rate), 0.01);
      h += '<div class="letters">' + letters.slice(0, 8).map((L, i) => '<div class="letter-row"><span class="glyph' + (a.top && L.letter === a.top.letter ? ' top' : '') + '" lang="cs">' + esc(L.letter) + '</span><div class="bar-line" role="img" aria-label="' + pct(L.slips, L.opp) + ' percent"><span style="width:' + (L.slips ? Math.max(2, Math.round(100 * L.rate / max)) : 0) + '%"></span></div>'
        + '<div class="letter-meta"><b>' + L.slips + ' of ' + L.opp + '</b> (' + pct(L.slips, L.opp) + '%)' + (L.dropped ? ', ' + esc(L.mark) + ' left off ' + L.dropped + '×' : '') + (L.swapped ? ', written as ' + esc(L.swapTo) + ' ' + L.swapped + '×' : '') + (L.words.length ? '<br><span class="muted">' + L.words.slice(0, 3).map(esc).join(' \u00b7 ') + '</span>' : '') + '</div></div>').join('') + '</div>';
      if (a.iy.slips) h += '<p class="subtle" style="margin-top:12px">i and y mixed up ' + plural(a.iy.slips, 'time') + ' in ' + a.iy.opp + ' answers with an i or y.</p>';
      if (a.added.length) h += '<p class="subtle">Accents added where there are none: ' + a.added.map(x => esc(x.letter) + ' ' + x.n + '×').join(', ') + '.</p>';
    }
    const hasZh = project.cards.some(c => c.lang === 'zh');
    if (hasZh) h += '</div><div><h3 class="group-title">Mandarin tones <span class="count">' + (t.total ? t.total + ' toned syllables written' : '') + '</span></h3>';
    if (!hasZh) h += '';
    else if (!t.total) h += '<p class="muted">Write some pinyin in a drill and every tone you meant and wrote is counted here.</p>';
    else {
      h += '<table class="tone-table"><caption class="sr">Tone you needed against tone you wrote</caption><thead><tr><th></th><th colspan="5" style="text-align:left;padding-left:8px">tone you wrote</th></tr><tr><th></th><th scope="col">1</th><th scope="col">2</th><th scope="col">3</th><th scope="col">4</th><th scope="col">none</th></tr></thead><tbody>';
      [1, 2, 3, 4].forEach(e => {
        const row = t.matrix[e];
        const wrong = [0, 1, 2, 3, 4, 5].reduce((n, k) => n + (k === e ? 0 : row[k] || 0), 0);
        h += '<tr><th scope="row" class="rowh">needed ' + e + ' <span class="zh">' + ['mā', 'má', 'mǎ', 'mà'][e - 1] + '</span></th>' + [1, 2, 3, 4, 0].map(k => {
          if (k === e) return '<td class="diag" title="right">' + Math.max(0, (t.opp[e] || 0) - wrong) + '</td>';
          const v = row[k] || 0;
          const alpha = v ? Math.min(.85, .18 + v / Math.max(1, t.total) * 6) : 0;
          return '<td style="' + (v ? 'background:rgba(0,0,128,' + alpha.toFixed(2) + ');color:' + (alpha > .45 ? '#fff' : '#000') : '') + '">' + (v || '') + '</td>';
        }).join('') + '</tr>';
      });
      h += '</tbody></table>';
      if (topTone) h += '<p class="subtle" style="margin-top:10px">Most common: needed tone ' + topTone.e + ', wrote ' + (topTone.t ? 'tone ' + topTone.t : 'no mark') + ' (' + plural(topTone.n, 'time') + '). ' + (topTone.e === 3 && topTone.t === 2 ? 'Two third tones in a row are spoken as a second then a third, but they are still written as third tones.' : '') + '</p>';
    }
    h += '</div></div>';
    h += '<hr class="rule">';
    h += '<div class="cols even"><div><h3 class="group-title">Coming up <span class="count">reviews due each day, next 30 days</span></h3>' + forecastChart(a.forecast) + '</div>';
    h += '<div><h3 class="group-title">Last four weeks <span class="count">answers a day</span></h3>' + activityChart(a.activity) + '</div></div>';
    const ret = a.retention;
    h += '<div class="figs"><div class="fig"><b>' + a.started + '</b><span>words started of ' + a.cards + '</span></div>' + [[ret.recall, 'reading'], [ret.produce, 'writing']].map(([x, how]) => x[0] ? '<div class="fig"><b>' + pct(x[1], x[0]) + '%</b><span>remembered when ' + how + ' (' + plural(x[0], 'review') + ')</span></div>' : '<div class="fig"><b>\u2013</b><span>remembered when ' + how + ': no reviews yet</span></div>').join('') + '<div class="fig"><b>' + a.daysActive + '</b><span>' + (a.daysActive === 1 ? 'day' : 'days') + ' drilled' + (a.streak > 1 ? ', ' + a.streak + ' in a row' : '') + '</span></div></div>';
    h += '<hr class="rule"><div class="view-head" style="margin-bottom:6px"><div><h3 class="group-title" style="margin:0">Stubborn words <span class="count">' + plural(a.leeches.length, 'word') + ' forgotten again and again</span></h3><p class="subtle">Often two words that look alike, or a meaning that is too vague. Edit the card, add a note, or leave it out for now.</p></div>'
      + (a.leeches.length ? '<button type="button" class="btn" data-act="practice" data-kind="leeches">Practise these</button>' : '') + '</div>';
    if (!a.leeches.length) h += '<p class="muted">None yet.</p>';
    else h += '<div class="cols even"><div>' + a.leeches.slice(0, Math.ceil(Math.min(10, a.leeches.length) / 2)).map(leechRow).join('') + '</div><div>' + a.leeches.slice(Math.ceil(Math.min(10, a.leeches.length) / 2), 10).map(leechRow).join('') + '</div></div>';
    return h;
  }
  function leechRow(l) {
    return '<div class="leech"><div>' + langTag(l.lang) + '<span class="term">' + (CJK.test(l.term) ? '<span class="zh" lang="zh">' + esc(l.term) + '</span>' : esc(l.term)) + '</span> <span class="muted">' + esc(l.meaning) + '</span><div class="subtle">' + plural(l.fails, 'miss', 'misses') + ' in ' + plural(l.reviews, 'answer') + '</div></div><div class="row"><button type="button" class="btn small quiet" data-act="edit-from-patterns" data-id="' + l.id + '">Edit</button><button type="button" class="btn small quiet" data-act="suspend" data-id="' + l.id + '">' + (l.suspended ? 'Bring back' : 'Leave out') + '</button></div></div>';
  }
  // Charts are drawn at the width they will be shown, so their labels stay a readable size on a phone.
  function chartWidth(share) {
    const vw = Math.max(320, Math.min(window.innerWidth || 1280, 1280));
    const content = Math.min(1240, vw) - (vw <= 640 ? 32 : 48);
    return Math.round(vw <= 980 ? content : (content - 40) * share);
  }
  function forecastChart(fc) {
    const W = chartWidth(0.5), Hh = 190, pad = 28, bw = (W - pad) / fc.length;
    const max = Math.max(5, ...fc.map(f => f.due));
    let s = '<svg class="chart" viewBox="0 0 ' + W + ' ' + Hh + '" role="img" aria-label="Reviews due over the next 30 days: ' + fc.slice(0, 7).map(f => f.due).join(', ') + ' in the first week">';
    [0, .5, 1].forEach(k => { const y = 20 + (Hh - 50) * (1 - k); s += '<line x1="' + pad + '" x2="' + W + '" y1="' + y + '" y2="' + y + '" stroke="#808080" stroke-width="1"/><text x="' + (pad - 6) + '" y="' + (y + 4) + '" text-anchor="end">' + Math.round(max * k) + '</text>'; });
    fc.forEach((f, i) => {
      const h = (Hh - 50) * f.due / max, x = pad + i * bw + 2, y = 20 + (Hh - 50) - h;
      s += '<rect x="' + x.toFixed(1) + '" y="' + y.toFixed(1) + '" width="' + Math.max(2, bw - 4).toFixed(1) + '" height="' + h.toFixed(1) + '" fill="' + (i === 0 ? '#993366' : '#000080') + '"' + (bw > 8 && h > 0 ? ' stroke="#000"' : '') + '><title>' + LONG(f.date) + ': ' + f.due + '</title></rect>';
      if (i === 0 || (i % 7 === 0 && W > 420) || (i % 14 === 0 && W <= 420)) s += '<text x="' + (x + bw / 2 - 2).toFixed(1) + '" y="' + (Hh - 10) + '" text-anchor="middle">' + (i === 0 ? 'today' : '+' + i + 'd') + '</text>';
    });
    s += '<text class="val" x="' + (pad + bw / 2) + '" y="' + Math.max(14, 20 + (Hh - 50) * (1 - fc[0].due / max) - 6) + '" text-anchor="start">' + fc[0].due + '</text>';
    return s + '</svg>';
  }
  function activityChart(act) {
    const W = chartWidth(0.5), Hh = 190, pad = 28, bw = (W - pad) / act.length;
    const max = Math.max(5, ...act.map(d => d.reviews));
    let s = '<svg class="chart" viewBox="0 0 ' + W + ' ' + Hh + '" role="img" aria-label="Answers a day over the last 28 days; ' + act.filter(d => d.reviews).length + ' days with drills">';
    [0, .5, 1].forEach(k => { const y = 20 + (Hh - 50) * (1 - k); s += '<line x1="' + pad + '" x2="' + W + '" y1="' + y + '" y2="' + y + '" stroke="#808080" stroke-width="1"/><text x="' + (pad - 6) + '" y="' + (y + 4) + '" text-anchor="end">' + Math.round(max * k) + '</text>'; });
    act.forEach((d, i) => {
      const h = (Hh - 50) * d.reviews / max, hr = (Hh - 50) * d.right / max, x = pad + i * bw + 2, base = 20 + (Hh - 50);
      s += '<rect x="' + x.toFixed(1) + '" y="' + (base - h).toFixed(1) + '" width="' + Math.max(2, bw - 4).toFixed(1) + '" height="' + h.toFixed(1) + '" fill="#993366"' + (bw > 8 && h > 0 ? ' stroke="#000"' : '') + '><title>' + LONG(d.date) + ': ' + d.reviews + ' answers, ' + d.right + ' right</title></rect>';
      s += '<rect x="' + x.toFixed(1) + '" y="' + (base - hr).toFixed(1) + '" width="' + Math.max(2, bw - 4).toFixed(1) + '" height="' + hr.toFixed(1) + '" fill="#000080"' + (bw > 8 && hr > 0 ? ' stroke="#000"' : '') + '/>';
      if (i % 7 === 6 && (W > 420 || i % 14 === 13)) s += i === 27 ? '<text x="' + (W - 2) + '" y="' + (Hh - 10) + '" text-anchor="end">today</text>' : '<text x="' + (x + bw / 2 - 2).toFixed(1) + '" y="' + (Hh - 10) + '" text-anchor="middle">-' + (27 - i) + 'd</text>';
    });
    return s + '</svg><p class="legend"><span><i style="background:#000080"></i>right (Good or Easy)</span><span><i style="background:#993366"></i>other answers</span></p>';
  }

  // ---------------------------------------------------------------- 5. take away
  function renderOut() {
    const tags = Array.from(new Set(project.cards.flatMap(c => c.tags))).sort();
    const langs = Array.from(new Set(project.cards.map(c => c.lang))).sort();
    const n = H.sheetRows(project, filterOut()).length;
    const filters = '<div class="row" style="gap:10px"><label class="field" style="min-width:150px"><span class="sr">Language</span><select id="out-lang"><option value="">All languages</option>' + langs.map(l => '<option value="' + l + '"' + (ui.sheetLang === l ? ' selected' : '') + '>' + H.langName(l) + '</option>').join('') + '</select></label>'
      + '<label class="field" style="min-width:150px"><span class="sr">Tag</span><select id="out-tag"><option value="">All tags</option>' + tags.map(t => '<option value="' + esc(t) + '"' + (ui.sheetTag === t ? ' selected' : '') + '>' + esc(t) + '</option>').join('') + '</select></label><span class="subtle">' + plural(n, 'word') + ' chosen</span></div>';
    if (!project.cards.length) return '<div class="view-head"><div><h2>Take away</h2><p class="result">Nothing to take away yet</p><p>Bring in a word list first; then it can go to Anki or Quizlet, onto paper or into your calendar.</p><div class="row" style="margin-top:14px"><button type="button" class="btn primary" data-act="go" data-view="in">Bring in words</button><button type="button" class="btn quiet" data-act="open">Open a saved deck</button></div></div></div>';
    let h = '<div class="view-head"><div><h2>Take away</h2><p class="result">Take your ' + plural(project.cards.length, 'word') + ' with you</p><p>To Anki or Quizlet, onto paper, into your calendar, or saved as a deck to reopen on another device. Choose which words first:</p>' + filters + '</div></div>';
    const item = (id, icon, title, desc, buttons) => '<div class="out" id="out-' + id + '"><span class="out-icon" aria-hidden="true">' + icon + '</span><div><h3>' + title + '</h3><p>' + desc + '</p><div class="row">' + buttons + '</div></div>' + (ui.lastOut[id] ? '<p class="next-step">' + ui.lastOut[id] + '</p>' : '') + '</div>';
    h += '<div class="outs">';
    h += item('anki', '.txt', 'Anki deck', 'A notes file with both directions, a deck per language and your tags.' + (project.cards.some(c => c.lang === 'zh') ? ' Pinyin sits under the characters.' : ''), '<button type="button" class="btn primary" data-act="out-anki">Download for Anki</button>');
    h += item('quizlet', 'Q', 'Quizlet set', 'Word and meaning separated by a tab, one per line, ready to paste into a new set.', '<button type="button" class="btn" data-act="out-quizlet-copy">Copy for Quizlet</button><button type="button" class="btn quiet" data-act="out-quizlet">Download</button>');
    h += item('csv', '.csv', 'Spreadsheet', 'Every word with its pinyin, notes, tags and when each direction is next due. Opens in Excel, Numbers or Google Sheets.', '<button type="button" class="btn" data-act="out-csv">Download CSV</button>');
    const saveLink = k => '<button type="button" class="btn link" data-act="save-sheet" data-sheet="' + k + '">' + (FRAMED ? 'Printing blocked here? Save it as a page' : 'or save it as a page') + '</button>';
    h += item('fold', 'A4', 'Fold-over revision sheet', 'Word on the left, meaning on the right, in Czech alphabetical order. Fold down the dashed line and test yourself.', '<button type="button" class="btn" data-act="print" data-sheet="fold">Print the sheet</button>' + saveLink('fold'));
    h += item('cards', '3\u00d78', 'Cut-out flashcards', 'Fronts on one page and backs on the next, mirrored so they line up when printed on both sides.', '<button type="button" class="btn" data-act="print" data-sheet="cards">Print the cards</button>' + saveLink('cards'));
    h += item('letters', '\u0159', 'Weak-letter practice sheet', 'Your slipperiest letters, each with words from your deck to copy out by hand.', '<button type="button" class="btn" data-act="print" data-sheet="practice">Print practice sheet</button>' + saveLink('practice'));
    h += item('ics', '.ics', 'Calendar reminders', 'One reminder a day for the next two weeks, each saying how many reviews are due.', '<label class="field" style="width:130px"><span class="sr">Reminder time</span><input type="time" id="out-time" value="' + esc(ui.outTime || project.settings.reminderTime) + '"></label><button type="button" class="btn" data-act="out-ics">Download calendar</button>');
    h += item('summary', 'TXT', 'Today\u2019s summary', 'Answers, new words, slips and shaky words from today, as text for a tutor or study partner.', '<button type="button" class="btn" data-act="copy-summary">Copy the summary</button>');
    h += item('save', '{ }', 'Save the deck', 'One file with your words, answers and schedule. Open it here again later, on another device, or with the Python companion.', '<button type="button" class="btn" data-act="save">Save deck file</button><button type="button" class="btn quiet" data-act="open">Open a deck</button>');
    h += item('reset', '↺', isSample ? 'Start your own deck' : 'Start again', isSample ? 'Clear the sample and bring in your own lists.' : 'Put your deck away (save it first) and look at the sample again.', isSample ? '<button type="button" class="btn" data-act="start-own">Start an empty deck</button>' : '<button type="button" class="btn danger" data-act="back-to-sample">' + (ui.confirm === 'back' ? 'Press again: this browser forgets your deck' : 'Close my deck and show the sample') + '</button>');
    h += '</div>';
    return h;
  }
  function filterOut() { return { lang: ui.sheetLang || undefined, tag: ui.sheetTag || undefined }; }
  function finishOut(id, msg) { ui.lastOut[id] = msg; render(); }

  function sheetInner(kind) {
    const rows = H.sheetRows(project, filterOut());
    const title = (ui.sheetTag || (ui.sheetLang ? H.langName(ui.sheetLang) : 'All words'));
    let h = '';
    if (kind === 'fold') {
      h = '<h1>' + esc(title) + '</h1><p class="meta">' + plural(rows.length, 'word') + ' from ' + esc(deckName) + ', printed ' + esc(LONG(TODAY)) + '. Fold along the dashed line.</p><table class="fold">' + rows.map(r => '<tr><td>' + esc(r.term) + (r.reading ? ' <span class="r">' + esc(r.reading) + '</span>' : '') + '</td><td>' + esc(r.meaning) + '</td></tr>').join('') + '</table>';
    } else if (kind === 'cards') {
      const pages = [];
      for (let i = 0; i < rows.length; i += 24) pages.push(rows.slice(i, i + 24));
      h = pages.map(p => '<div class="cut">' + p.map(r => '<div><span class="w">' + esc(r.term) + '</span></div>').join('') + '</div><div class="cut backs">' + p.map(r => '<div>' + esc(r.meaning) + (r.reading ? '<br>' + esc(r.reading) : '') + '</div>').join('') + '</div>').join('');
    } else {
      const sets = H.practiceSets(project, derived().analysis, 4);
      h = '<div class="practice"><h1>Your weak letters</h1><p class="meta">From ' + plural(derived().analysis.answers, 'answer') + ' in ' + esc(deckName) + ', ' + esc(LONG(TODAY)) + '. Copy each word out, saying it aloud.</p>'
        + (sets.length ? sets.map(s => '<h2>' + esc(s.letter) + ' (' + esc(s.mark) + '): ' + s.slips + ' slips in ' + s.opp + ' answers</h2><p>' + s.words.map(esc).join(', ') + '</p>' + s.words.slice(0, 6).map(() => '<div class="lines"></div>').join('')).join('') : '<p>No slips recorded yet.</p>') + '</div>';
    }
    return h;
  }
  function printSheet(kind) {
    const area = document.getElementById('print-area') || Object.assign(document.createElement('div'), { id: 'print-area', className: 'print-area' });
    document.body.appendChild(area);
    area.innerHTML = sheetInner(kind);
    try { window.print(); } catch (e) { saveSheet(kind); }
  }
  // The rules inside @media print, so a saved sheet looks on screen as it will on paper.
  function printRules(css) {
    const at = css.indexOf('@media print');
    if (at < 0) return '';
    let i = css.indexOf('{', at) + 1, depth = 1;
    const start = i;
    for (; i < css.length && depth; i++) { if (css[i] === '{') depth++; else if (css[i] === '}') depth--; }
    return css.slice(start, i - 1).replace(/\.page, \.toast, \.skip \{[^}]*\}/, '');
  }
  // The same sheet as a page of its own, for when printing is blocked (inside a frame) or for later.
  function saveSheet(kind) {
    const all = Array.from(document.querySelectorAll('style')).map(st => st.textContent).join('\n');
    const css = all.replace(/@font-face\{[^}]*\}/g, '') + '\n' + printRules(all);
    const html = '<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><title>H\u00e1\u010dek ' + kind + ' sheet</title><style>' + css + '\nbody{background:#fff;color:#111}.print-area{display:block!important}@media screen{body{padding:16px}}</style></head><body><div class="print-area">' + sheetInner(kind) + '</div></body></html>';
    download(fileStem() + '-' + kind + '-sheet.html', html, 'text/html;charset=utf-8');
    toast('Saved the sheet as a page: open it and print it from your browser.');
  }

  // ---------------------------------------------------------------- events
  document.addEventListener('click', async e => {
    const el = e.target.closest('[data-act], .stop');
    if (!el) return;
    if (el.classList.contains('stop')) { setView(el.dataset.view, { scroll: true }); return; }
    const act = el.dataset.act;
    const id = el.dataset.id;
    if (ui.confirm && act !== 'delete' && act !== 'back-to-sample') ui.confirm = null;
    switch (act) {
      case 'choose': $('#file-input').click(); break;
      case 'template': download('hacek-template.csv', H.templateCsv(), 'text/csv;charset=utf-8'); toast('Template saved: one word per row; only the word and meaning columns are needed.'); break;
      case 'paste': {
        const text = $('#paste').value;
        if (!text.trim()) { toast('Paste some words first, one per line.'); $('#paste').focus(); break; }
        if (isSample) startOwn();
        const n = project.sources.filter(s => /^Pasted list/.test(s.name)).length + 1;
        const name = 'Pasted list ' + n;
        const res = H.importText(project, name, text, { today: TODAY, lang: $('#paste-lang').value || undefined });
        raw.set(name, { kind: 'text', text, encoding: 'UTF-8' });
        changed(); render();
        toast('Added ' + plural(res.report.added, 'new word') + (res.report.problems.length ? '; ' + plural(res.report.problems.length, 'line') + ' could not be read' : '') + '.');
        break;
      }
      case 'try': {
        const name = el.dataset.name;
        const bin = atob(SAMPLE.files[name]);
        const bytes = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
        startOwn(); deckName = 'Trying ' + name;
        await importFiles([new File([bytes], name)], el);
        break;
      }
      case 'fix': {
        const i = derived().issues.find(x => x.id === id);
        if (!i) break;
        const names = i.cards.map(cid => (cardById(cid) || {}).term).filter(Boolean);
        const keep = i.fix.keep ? (cardById(i.fix.keep) || {}).term : names[0];
        H.applyFix(project, i); changed(); render();
        const done = { merge: 'Merged ' + names.filter(n => n !== keep).map(n => '\u201c' + n + '\u201d').join(', ') + ' into \u201c' + keep + '\u201d; answers kept.',
          combine: 'Combined the meanings of \u201c' + keep + '\u201d into one card; answers kept.', lang: 'Filed \u201c' + names[0] + '\u201d as ' + H.langName(i.fix.lang) + '.', swap: 'Turned \u201c' + names[0] + '\u201d round.' }[i.fix.type];
        toast(done || 'Fixed.');
        break;
      }
      case 'fix-all': { const n = H.applySafeFixes(project); changed(); render(); toast('Made ' + plural(n, 'fix', 'fixes') + '. Answers already given were kept on the merged cards.'); break; }
      case 'edit': ui.editing = id; if (view !== 'check') view = 'check'; render(); { const f = $('#edit-form'); if (f) { f.scrollIntoView({ block: 'center' }); const first = f.querySelector('input'); if (first) first.focus({ preventScroll: true }); } } break;
      case 'edit-from-patterns': ui.editing = id; ui.search = ''; ui.lang = ''; ui.tag = ''; ui.showAll = true; setView('check'); { const f = $('#edit-form'); if (f) { f.scrollIntoView({ block: 'center' }); f.querySelector('input').focus({ preventScroll: true }); } } break;
      case 'cancel-edit': ui.editing = null; render(); break;
      case 'suspend': { const c = cardById(id); if (c) { c.suspended = !c.suspended; ui.editing = null; changed(); render(); toast(c.suspended ? c.term + ' is left out of drills for now.' : c.term + ' is back in your drills.'); } break; }
      case 'delete': {
        const c = cardById(id);
        if (!c) break;
        // Two presses instead of a pop-up: pop-ups are blocked when the app is shown inside another page.
        if (ui.confirm !== 'delete:' + id) { ui.confirm = 'delete:' + id; el.textContent = 'Press again to delete it and its answers'; break; }
        ui.confirm = null;
        project.cards = project.cards.filter(x => x.id !== id); delete project.states[id]; project.log = project.log.filter(x => x.c !== id); ui.editing = null; changed(); render(); toast('Deleted ' + c.term + '.');
        break;
      }
      case 'show-all': ui.showAll = true; render(); break;
      case 'hear': { const c = cardById(id); if (c && !speak(sayable(c), c.lang)) toast('No ' + H.langName(c.lang) + ' voice on this device.'); if (session && session.cur && session.cur.item.mode === 'listen') { const a = $('#answer'); if (a) a.focus({ preventScroll: true }); } break; }
      case 'reading-find': readingFind(); break;
      case 'reading-add': readingAdd(); break;
      case 'plan-use': if (ui.plan && !ui.plan.error) { project.settings.newPerDay = ui.plan.perDay; project.settings.tags = ui.plan.tag ? [ui.plan.tag] : []; project.settings.langs = ui.plan.lang ? [ui.plan.lang] : []; changed(); render(); toast('Drills now bring in ' + plural(ui.plan.perDay, 'new word') + ' a day' + (ui.plan.tag ? ' from \u201c' + ui.plan.tag + '\u201d' : '') + '. Change it any time under Drill settings.'); } break;
      case 'plan-ics': if (ui.plan && !ui.plan.error) { download(fileStem() + '-plan.ics', H.planIcs(ui.plan, { time: project.settings.reminderTime }), 'text/calendar;charset=utf-8'); toast('Saved the plan: open the file to add one entry a day to your calendar.'); } break;
      case 'start': startDrill(); break;
      case 'practice': startSession(el.dataset.kind); setView('drill', { scroll: true }); break;
      case 'key': insertAtCursor(el.dataset.ch); break;
      case 'tone': addTone(+el.dataset.tone); break;
      case 'hint': session.cur.hinted = true; session.cur.typed = $('#answer') ? $('#answer').value : ''; render(); break;
      case 'dontknow': checkAnswer(''); break;
      case 'retry': session.cur.retried = true; session.cur.hinted = true; session.cur.typed = ''; session.answered = false; render(); break;
      case 'grade': grade(+el.dataset.g); break;
      case 'override': session.cur.mark = Object.assign({}, session.cur.mark, { verdict: 'override', grade: 3, slips: [], notes: ['Marked right by you.'] }); render(); { const s = $('#suggested'); if (s) s.focus(); } break;
      case 'undo-grade': undoGrade(); break;
      case 'end': session = null; cache = null; render(); break;
      case 'go': setView(el.dataset.view, { scroll: true }); break;
      case 'copy-summary': { const ok = await copyText(H.sessionSummary(project, TODAY)); if (view === 'out') finishOut('summary', ok ? 'Copied. Paste it into a message to your tutor or study partner.' : 'Your browser blocked copying here; the summary is shown under Drill when you finish a drill.'); else toast(ok ? 'Summary copied: paste it into a message.' : 'Copying is blocked here; select the text and copy it instead.'); break; }
      case 'out-anki': download(fileStem() + '-anki.txt', H.toAnki(project, filterOut())); finishOut('anki', 'Saved ' + fileStem() + '-anki.txt. In Anki choose File, then Import, and pick it: the note type, decks and tags are already set in the file.'); break;
      case 'out-quizlet': download(fileStem() + '-quizlet.txt', H.toQuizlet(project, filterOut())); finishOut('quizlet', 'Saved ' + fileStem() + '-quizlet.txt. In Quizlet create a set, choose Import, and paste the file’s contents (Tab between word and meaning, new line between rows).'); break;
      case 'out-quizlet-copy': { const ok = await copyText(H.toQuizlet(project, filterOut())); finishOut('quizlet', ok ? 'Copied ' + plural(H.sheetRows(project, filterOut()).length, 'word') + '. In Quizlet create a set, choose Import and paste.' : 'Copying is blocked in this frame. Use Download instead.'); break; }
      case 'out-csv': download(fileStem() + '.csv', H.toCsv(project, filterOut()), 'text/csv;charset=utf-8'); finishOut('csv', 'Saved ' + fileStem() + '.csv with ' + plural(H.sheetRows(project, filterOut()).length, 'word') + '. It opens straight into Excel, Numbers or Google Sheets.'); break;
      case 'out-ics': { const time = $('#out-time').value || project.settings.reminderTime; ui.outTime = time; project.settings.reminderTime = time; const r = H.toIcs(project, TODAY, { time }); download(fileStem() + '-reminders.ics', r.text, 'text/calendar;charset=utf-8'); persist(); finishOut('ics', 'Saved ' + plural(r.events, 'reminder') + ' at ' + time + '. Open the file to add them to your calendar; download a fresh one each fortnight as the counts change.'); break; }
      case 'print': printSheet(el.dataset.sheet); break;
      case 'save': download(fileStem() + '.hacek.json', H.serialiseProject(project), 'application/json'); if (view === 'out') finishOut('save', 'Saved ' + fileStem() + '.hacek.json. Next time, choose Open a deck and pick this file to carry on where you left off.'); else toast('Deck saved as ' + fileStem() + '.hacek.json.'); break;
      case 'open': $('#deck-input').click(); break;
      case 'start-own': startOwn(); changed(); setView('in', { scroll: true }); toast('Started an empty deck. Bring in your first list.'); break;
      case 'back-to-sample':
        if (ui.confirm !== 'back') { ui.confirm = 'back'; el.textContent = 'Press again: this browser forgets your deck'; toast('Save your deck first if you want to come back to it.'); break; }
        ui.confirm = null;
        try { localStorage.removeItem('hacek-deck'); } catch (err) { /* nothing stored */ }
        loadSample(); view = 'drill'; render(); toast('Showing the sample deck again.');
        break;
      case 'save-sheet': saveSheet(el.dataset.sheet); break;
      default: break;
    }
  });
  document.addEventListener('submit', e => {
    const f = e.target;
    if (f.dataset.act === 'answer') { e.preventDefault(); checkAnswer($('#answer').value); }
    if (f.dataset.act === 'save-card') { e.preventDefault(); saveCard(f); }
    if (f.dataset.act === 'plan') {
      e.preventDefault();
      const d = new FormData(f);
      ui.planForm = { target: d.get('target'), tag: d.get('tag'), lang: d.get('lang'), minutes: Math.max(5, Math.min(180, parseInt(d.get('minutes'), 10) || 20)) };
      ui.plan = H.planForDate(project, TODAY, ui.planForm);
      render();
    }
  });
  document.addEventListener('change', e => {
    const t = e.target;
    if (t.dataset.act === 'remap') { remap(t.dataset.source, +t.dataset.col, t.value); return; }
    if (t.dataset.act === 'reading-pick' && ui.reading) {
      const w = t.dataset.word;
      ui.reading.picks[w] = Object.assign({}, ui.reading.picks[w], { on: t.checked });
      const row = t.closest('.pick'); if (row) row.classList.toggle('on', t.checked);
      const n = Object.values(ui.reading.picks).filter(p => p.on).length;
      const b = $('[data-act=reading-add]'); if (b) { b.disabled = !n; b.textContent = 'Add ' + plural(n, 'word') + ' to the deck'; }
      if (t.checked) { const m = row && row.querySelector('[data-pick=meaning]'); if (m && !m.value) m.focus(); }
      return;
    }
    if (t.id === 'deck-lang') { ui.lang = t.value; render(); }
    if (t.id === 'deck-sort') { ui.sort = t.value; render(); }
    if (t.id === 'deck-tag') { ui.tag = t.value; ui.showAll = false; render(); }
    if (t.id === 'out-lang') { ui.sheetLang = t.value; render(); }
    if (t.id === 'out-tag') { ui.sheetTag = t.value; render(); }
    if (t.dataset.set) {
      const k = t.dataset.set;
      let v = t.type === 'checkbox' ? t.checked : t.value;
      if (k === 'newPerDay') v = Math.max(0, Math.min(100, parseInt(v, 10) || 0));
      if (k === 'slipGrade') v = +v;
      project.settings[k] = v;
      changed(); settle(() => { if (!session) render(); else updateChrome(); });
    }
    if (t.dataset.setLang) {
      const all = Array.from(new Set(project.cards.map(c => c.lang))).sort();
      const on = $$('[data-set-lang]').filter(x => x.checked).map(x => x.dataset.setLang);
      project.settings.langs = on.length === all.length ? [] : on;
      changed(); settle(() => { if (!session) render(); else updateChrome(); });
    }
  });
  document.addEventListener('toggle', e => { if (e.target.dataset && e.target.dataset.act === 'notes') ui.showNotes = e.target.open; }, true);
  document.addEventListener('input', e => {
    if (e.target.dataset && e.target.dataset.pick && ui.reading) {
      const w = e.target.dataset.word;
      const p = ui.reading.picks[w] = Object.assign({ on: false }, ui.reading.picks[w]);
      p[e.target.dataset.pick] = e.target.value;
      // Typing a meaning picks the word.
      if (e.target.dataset.pick === 'meaning' && e.target.value.trim() && !p.on) {
        p.on = true;
        const row = e.target.closest('.pick'); if (row) { row.classList.add('on'); row.querySelector('[data-act=reading-pick]').checked = true; }
        const n = Object.values(ui.reading.picks).filter(x => x.on).length;
        const b = $('[data-act=reading-add]'); if (b) { b.disabled = !n; b.textContent = 'Add ' + plural(n, 'word') + ' to the deck'; }
      }
      return;
    }
    if (e.target.id === 'reading-tag' && ui.reading) { ui.reading.tag = e.target.value; return; }
    if (e.target.id === 'deck-search') {
      ui.search = e.target.value;
      const pos = e.target.selectionStart;
      render();
      const s = $('#deck-search'); if (s) { s.focus(); s.setSelectionRange(pos, pos); }
    }
  });
  document.addEventListener('keydown', e => {
    if (e.target.closest && e.target.closest('#route') && (e.key === 'ArrowRight' || e.key === 'ArrowLeft')) {
      const i = VIEWS.indexOf(view) + (e.key === 'ArrowRight' ? 1 : -1);
      if (i >= 0 && i < VIEWS.length) { setView(VIEWS[i]); $('#tab-' + VIEWS[i]).focus(); }
      e.preventDefault();
      return;
    }
    if (e.key === 'ArrowUp' && (e.target.id === 'answer' || e.target.id === 'try-in') && !e.altKey && !e.ctrlKey && !e.metaKey) {
      const lang = e.target.id === 'try-in' ? 'cs' : session && session.cur && session.cur.item.dir === 'produce' ? session.cur.card.lang : '';
      if (lang && turnAccent(e.target, lang)) { e.preventDefault(); if (e.target.id === 'try-in') tryMark(); }
      return;
    }
    // Enter starts the day's drill when nothing else has the focus.
    if (e.key === 'Enter' && view === 'drill' && !session && (e.target === document.body || e.target.id === 'view-drill')) { const b = $('[data-act=start]'); if (b) { e.preventDefault(); b.click(); } return; }
    if (view !== 'drill' || !session || session.finished || !session.answered || !session.cur.mark || session.cur.mark.retry) return;
    if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return;
    if (/^[1-4]$/.test(e.key)) { e.preventDefault(); grade(+e.key); }
    if (e.key === 'h' || e.key === 'H') { const c = session.cur.card; speak(sayable(c), c.lang); }
  });

  // The up arrow steps the letter before the cursor through its accents (e, é, ě), or the last syllable through its tones.
  function turnAccent(inp, lang) {
    if (lang === 'zh') {
      const m = /([a-zA-ZüÜāáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ:]+)$/.exec(inp.value.replace(/\s+$/, ''));
      const p = m && H.parsePinyin(m[1]);
      if (!p || !p.ok) return false;
      addTone(((p.syllables[p.syllables.length - 1].tone || 0) % 4) + 1);
      return true;
    }
    const at = inp.selectionStart, before = Array.from(inp.value.slice(0, at)), ch = before.pop();
    if (!ch || !KEYS[lang]) return false;
    const low = ch.toLowerCase(), base = H.stripMarks(low);
    const ring = [base].concat(KEYS[lang].filter(k => k !== base && H.stripMarks(k) === base));
    if (ring.length < 2) return false;
    let next = ring[(ring.indexOf(low) + 1) % ring.length];
    if (ch !== low) next = next.toUpperCase();
    inp.value = before.join('') + next + inp.value.slice(at);
    inp.setSelectionRange(at - ch.length + next.length, at - ch.length + next.length);
    return true;
  }

  function insertAtCursor(ch, field) {
    const inp = field || $('#answer');
    if (!inp) return;
    const s = inp.selectionStart == null ? inp.value.length : inp.selectionStart, en = inp.selectionEnd == null ? s : inp.selectionEnd;
    inp.value = inp.value.slice(0, s) + ch + inp.value.slice(en);
    inp.focus();
    inp.setSelectionRange(s + ch.length, s + ch.length);
  }
  // Tone buttons put the mark on the last syllable typed, wherever the rules say it goes.
  function addTone(t) {
    const inp = $('#answer');
    if (!inp) return;
    const v = inp.value.replace(/\s+$/, '');
    const m = /([a-zA-ZüÜāáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ:]+)([1-5]?)$/.exec(v);
    if (!m) { inp.focus(); return; }
    const word = m[1];
    const p = H.parsePinyin(word);
    if (!p.ok) { inp.value = v + t; inp.focus(); return; }
    const last = p.syllables[p.syllables.length - 1];
    const before = p.syllables.slice(0, -1).map(s => H.syllableWithMark(s.base, s.tone)).join('');
    inp.value = v.slice(0, v.length - m[0].length) + before + H.syllableWithMark(last.base, t);
    inp.focus();
  }

  // ---------------------------------------------------------------- files: picker, drop, open
  $('#file-input').addEventListener('change', e => { importFiles(e.target.files, $('#drop')); e.target.value = ''; });
  $('#deck-input').addEventListener('change', async e => {
    const f = e.target.files[0]; e.target.value = '';
    if (!f) return;
    const dec = H.decodeBytes(new Uint8Array(await f.arrayBuffer()));
    openDeckText(dec.text, f.name);
  });
  let dragDepth = 0;
  document.addEventListener('dragenter', e => { if (!e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes('Files')) return; dragDepth++; if (view !== 'in') setView('in'); const d = $('#drop'); if (d) d.classList.add('over'); });
  document.addEventListener('dragleave', () => { dragDepth = Math.max(0, dragDepth - 1); if (!dragDepth) { const d = $('#drop'); if (d) d.classList.remove('over'); } });
  document.addEventListener('dragover', e => { if (e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files')) e.preventDefault(); });
  document.addEventListener('drop', e => {
    if (!e.dataTransfer || !e.dataTransfer.files.length) return;
    e.preventDefault(); dragDepth = 0;
    const d = $('#drop'); if (d) d.classList.remove('over');
    importFiles(e.dataTransfer.files, d);
  });
  $('#open-deck').addEventListener('click', () => $('#deck-input').click());
  $('#cta-open').addEventListener('click', () => $('#deck-input').click());
  $('#save-deck').addEventListener('click', () => { download(fileStem() + '.hacek.json', H.serialiseProject(project), 'application/json'); toast('Deck saved as ' + fileStem() + '.hacek.json. Open it here next time to carry on.'); });
  const startDrill = () => { if (!session) startSession(); setView('drill', { scroll: true }); const inp = $('#answer'); if (inp) inp.focus({ preventScroll: true }); };
  $('#cta-sample').addEventListener('click', startDrill);
  $('#try-in').addEventListener('input', tryMark);
  $('#try').addEventListener('submit', e => { e.preventDefault(); tryMark(); });
  $$('[data-try]').forEach(b => b.addEventListener('click', () => {
    // On the ready-made answer the button mends that letter; otherwise it types it.
    const inp = $('#try-in'), ch = b.dataset.try, at = inp.value.lastIndexOf(H.stripMarks(ch));
    if (/^ve[cč]e[rř]e$/.test(inp.value)) { if (at >= 0) inp.value = inp.value.slice(0, at) + ch + inp.value.slice(at + 1); inp.focus(); }
    else insertAtCursor(ch, inp);
    tryMark();
  }));
  $('#cta-own').addEventListener('click', () => { setView('in', { scroll: true }); $('#file-input').click(); });

  let resizeTimer = null, lastWidth = window.innerWidth;
  window.addEventListener('resize', () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => { if (Math.abs(window.innerWidth - lastWidth) > 40 && (view === 'patterns' || view === 'drill') && !(session && !session.finished)) { lastWidth = window.innerWidth; render(); } }, 200);
  });

  document.addEventListener('pointerdown', () => { pressing = true; }, true);
  ['pointerup', 'pointercancel'].forEach(n => document.addEventListener(n, () => { pressing = false; }, true));
  document.addEventListener('visibilitychange', () => { if (!document.hidden) newDay(); });
  window.addEventListener('focus', newDay);

  boot();
  render();
  tryMark();
  window.HacekApp = { get project() { return project; }, setView, get session() { return session; } };
})();
