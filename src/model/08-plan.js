// The pack: which page goes where, what gets printed on it, what the file is called, and whether
// the finished thing is what they asked for. Pure decisions on plain data, no PDF bytes, so the
// Python companion can make exactly the same ones (tests compare the two).

const Plan = (() => {
  const PAPER = { A4: [595.28, 841.89], Letter: [612, 792] };
  const BAND = 34;                                        // room kept clear for a page number or header
  const KINDS = { picture: 'photo', pdf: 'PDF', text: 'text file', tiff: 'scan' };

  // ---- first pass: sort the files out and say what was decided ---------------------------------
  function start(askText, files, old = {}) {
    const ask = Ask.read(askText);
    const job = {
      ask: askText, rules: ask.rules, items: ask.items, files, sections: [], aside: [], said: [],
      marks: marksFrom(ask.rules, old.marks), fields: { ...(old.fields || {}) },
      size: { mode: 'limit', keep: [], mono: false, limit: limitFrom(ask.rules), ...(old.size || {}), colour: ask.rules.some((r) => r.kind === 'colour'), grey: ask.rules.some((r) => r.kind === 'grey') },
      split: ask.rules.some((r) => r.kind === 'separate') ? 'sections' : 'one',
    };
    if (old.size) job.size.limit = limitFrom(ask.rules) || old.size.limit || 0;
    const name = ask.rules.find((r) => r.kind === 'name');
    job.name = name ? name.value : old.name || '';
    sort(job);
    return job;
  }

  const limitFrom = (rules) => { const r = rules.filter((x) => x.kind === 'size'); return r.length ? Math.min(...r.map((x) => x.value)) : 0; };

  function marksFrom(rules, old) {
    const has = (k) => rules.find((r) => r.kind === k && r.value), n = has('numbers'), h = has('header');
    const marks = {
      numbers: { on: Boolean(n), pos: (n && n.corner) || 'bottom-centre', style: (n && n.style) || 'plain', start: 1 },
      header: { on: Boolean(h), text: (h && h.given) || '', pos: n && n.corner === 'top-right' ? 'top-left' : 'top-right' },
      labels: { on: Boolean(has('labels')), word: '', kind: 'A', ...((has('labels') || {}).value || {}) },
      contents: Boolean(has('contents')), titles: Boolean(has('titles')), bookmarks: true, paper: (has('paper') || {}).value || 'keep', comments: 'keep',
    };
    if (old) { marks.header.text = (old.header && old.header.text) || marks.header.text; if (!h && old.header && old.header.on) marks.header = { ...old.header }; }
    return marks;
  }

  const natural = (a, b) => a.localeCompare(b, 'en', { numeric: true, sensitivity: 'base' });

  function sort(job) {
    const { files, items } = job, said = [];
    job.sections = []; job.aside = []; job.said = said;
    const good = files.filter((f) => f.pages && f.pages.length), seen = new Map(), use = [];
    for (const f of good) {
      const twin = seen.get(f.hash);
      if (twin) {
        said.push({ kind: 'twin', file: f.id, says: `${f.name} is the same file as ${twin.name}, so it is set aside.` });
        f.pages.forEach((_, index) => job.aside.push({ file: f.id, index, turn: 0, why: 'twin' }));
      } else { seen.set(f.hash, f); use.push(f); }
    }
    const pagesOf = (f, only) => {
      const out = [];
      f.pages.forEach((p, index) => {
        if (only && !only.includes(index)) return;
        if (p.blank && f.pages.length > 1) {
          job.aside.push({ file: f.id, index, turn: 0, why: 'blank' });
          said.push({ kind: 'blank', file: f.id, index, says: `Page ${index + 1} of ${f.name} is blank, so it is left out.` });
          return;
        }
        if (p.turn) said.push({ kind: 'turn', file: f.id, index, sure: p.sure !== false, says: `${f.pages.length > 1 ? `Page ${index + 1} of ${f.name}` : f.name} was lying on its side, so it has been turned${p.sure === false ? '. Check it is the right way up' : ' upright'}.` });
        if (p.spread) said.push({ kind: 'spread', file: f.id, index, says: `${f.pages.length > 1 ? `Page ${index + 1} of ${f.name}` : f.name} looks like two pages side by side. You can cut it down the middle under Pages.` });
        out.push({ file: f.id, index, turn: p.turn || 0 });
      });
      return out;
    };
    const byName = (ids) => ids.map((id) => files.find((f) => f.id === id));
    let serial = 1;
    if (items.length) {
      const runs = new Map();                             // files that hold several of the documents
      if (items.length > 1) for (const f of use) if (f.pages.length > 1) { const r = Ask.divide(f, items, use.length === 1); if (r) runs.set(f.id, r); }
      const whole = use.filter((f) => !runs.has(f.id)), m = Ask.match(items, whole.map((f) => ({ id: f.id, name: f.name, text: f.text || '', picture: f.picture })));
      const loose = [...runs].flatMap(([id, r]) => r.filter((x) => x.item === undefined).map((x) => ({ id, x }))), gaps = items.map((_, i) => i).filter((i) => !m.items[i].length && ![...runs.values()].some((r) => r.some((x) => x.item === i)));
      if (loose.length === 1 && gaps.length === 1) loose[0].x.item = gaps[0];         // one stretch of pages, one gap
      items.forEach((it, i) => {
        const list = byName(m.items[i]).sort((a, b) => natural(a.name, b.name)), pages = list.flatMap((f) => pagesOf(f));
        for (const [id, r] of runs) for (const x of r) if (x.item === i) pages.push(...pagesOf(files.find((f) => f.id === id), x.pages));
        // "Appendices" in three files are three appendices, each with its own label and bookmark.
        const each = list.length > 1 && it.n === 1 && Ask.typesIn(` ${Ask.plain(it.label)} `).appendix;
        if (each) {
          for (const f of list) job.sections.push({ id: `s${serial++}`, title: titleOf(f), item: i, pages: pages.filter((p) => p.file === f.id) });
          const rest = pages.filter((p) => !list.some((f) => f.id === p.file));       // an appendix found inside a longer file
          if (rest.length) job.sections.push({ id: `s${serial++}`, title: it.label, item: i, pages: rest });
        } else job.sections.push({ id: `s${serial++}`, title: it.label, item: i, pages });
      });
      for (const [id, r] of runs) {
        const f = files.find((x) => x.id === id), say = r.filter((x) => x.item !== undefined).map((x) => `${Core.range(x.pages[0] + 1, x.pages[x.pages.length - 1] + 1)} as ${items[x.item].label}`);
        said.unshift({ kind: 'split', file: id, says: `${f.name} holds several documents, so it has been divided: ${Core.listOf(say)}.` });
        for (const x of r) if (x.item === undefined) {
          const many = x.pages.length > 1, where = Core.range(x.pages[0] + 1, x.pages[x.pages.length - 1] + 1);
          said.push({ kind: 'spare', file: id, says: `P${where.slice(1)} of ${f.name} ${many ? 'match' : 'matches'} nothing they asked for, so ${many ? 'they are' : 'it is'} set aside.` });
          pagesOf(f, x.pages).forEach((p) => job.aside.push({ ...p, why: 'spare' }));
        }
      }
      for (const f of byName(m.spare)) {
        said.push({ kind: 'spare', file: f.id, says: `${f.name} does not match anything they asked for, so it is set aside.` });
        pagesOf(f).forEach((p) => job.aside.push({ ...p, why: 'spare' }));
      }
    } else {
      for (const f of use) job.sections.push({ id: `s${serial++}`, title: titleOf(f), item: null, pages: pagesOf(f) });
    }
    job.serial = serial;
    return job;
  }

  function titleOf(f) {
    const base = f.name.replace(/\.[A-Za-z0-9]{2,5}$/, '');
    if (/^(?:img|dsc|dscn|pxl|scan|photo|image|p|screenshot)?[ _-]?\d[\d _.-]*$/i.test(base)) {
      const line = (f.text || '').split('\n').map((s) => s.trim()).find((s) => s.length > 3 && s.length < 60);
      return line || base.replace(/_+/g, ' ');
    }
    const t = (/[ _]/.test(base) ? base : base.replace(/([A-Za-z])-(?=[A-Za-z])/g, '$1 ')).replace(/_+/g, ' ').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/\s+/g, ' ').trim();
    return t ? t[0].toUpperCase() + t.slice(1) : 'Document';
  }

  const factsOf = (job, p) => { const f = job.files.find((x) => x.id === p.file); return f ? f.pages[p.index] : null; };

  // ---- laying the pack out ---------------------------------------------------------------------
  function numberText(marks, n, total) {
    const last = marks.numbers.start + total - 1;
    return { plain: `${n}`, of: `${n} of ${last}`, page: `Page ${n}`, 'page-of': `Page ${n} of ${last}` }[marks.numbers.style] || `${n}`;
  }

  // Scale and position that fits a page onto the paper and leaves room for what is printed on it.
  function placePage(facts, turn, marks, need, crop) {
    const k = turn / 90, fw = crop ? facts.w * (crop[2] - crop[0]) : facts.w, fh = crop ? facts.h * (crop[3] - crop[1]) : facts.h;
    const w = turn % 180 ? fh : fw, h = turn % 180 ? fw : fh;
    const cut = crop ? [crop[1] * facts.h, (1 - crop[2]) * facts.w, (1 - crop[3]) * facts.h, crop[0] * facts.w] : [0, 0, 0, 0];
    const clear = facts.clear.map((_, i) => Math.max(0, facts.clear[(i - k + 4) % 4] - cut[(i - k + 4) % 4]));
    let W = w, H = h;
    if (marks.paper !== 'keep') { const [a, b] = PAPER[marks.paper]; if (w > h) { W = b; H = a; } else { W = a; H = b; } }
    let s = Math.min(W / w, H / h);
    if (!facts.picture) s = Math.min(1, s);
    if (Math.abs(W - w) < 3 && Math.abs(H - h) < 3) { W = w; H = h; s = 1; }
    let y = (H - h * s) / 2;
    const tight = (need.bottom && y + clear[2] * s < need.bottom) || (need.top && y + clear[0] * s < need.top);
    if (tight) {
      s = Math.min(s, (H - need.top - need.bottom) / h);
      y = need.bottom + (H - need.top - need.bottom - h * s) / 2;
    }
    const same = s === 1 && W === w && H === h;
    return { size: [r2(W), r2(H)], place: same && !need.top && !need.bottom ? null : { scale: Core.round(s, 5), x: r2((W - w * s) / 2), y: r2(y) }, squeezed: Boolean(tight) };
  }
  const r2 = (v) => Core.round(v, 2);

  function stamps(marks, size, text, header) {
    const out = [], [W, H] = size, at = (pos, t) => {
      const [v, h] = pos.split('-');
      return { text: t, size: 9.5, x: h === 'left' ? 36 : h === 'right' ? r2(W - 36) : r2(W / 2), y: v === 'top' ? r2(H - 25) : 18, align: h };
    };
    if (marks.numbers.on && text) out.push(at(marks.numbers.pos, text));
    if (header) out.push(at(marks.header.pos, header));
    return out;
  }

  function layout(job, only) {                            // only: build one section, or a run of pages
    const { marks } = job, pages = [], outline = [];
    const sections = job.sections.filter((s) => s.pages.length && (!only || !only.section || s.id === only.section));
    const wants = marks.contents && !(only && only.section) && sections.length > 0, rowsPerPage = 26;
    const contentsPages = wants ? Math.ceil(sections.length / rowsPerPage) : 0;
    const titled = marks.titles && !(only && only.section);
    const total = contentsPages + sections.reduce((n, s) => n + s.pages.length + (titled ? 1 : 0), 0);
    const start = marks.numbers.start, paper = PAPER[marks.paper] || PAPER.A4, header = marks.header.on ? marks.header.text.trim() : '';
    const need = { top: 0, bottom: 0 };
    if (marks.numbers.on) need[marks.numbers.pos.startsWith('top') ? 'top' : 'bottom'] = BAND;
    if (header) need[marks.header.pos.startsWith('top') ? 'top' : 'bottom'] = BAND;
    let short = '', inside = 0;                           // for numbering each document on its own
    const mark = (size) => stamps(marks, size, marks.numbers.style === 'each' ? (inside ? `${short}${inside}` : '') : numberText(marks, start + pages.length, total), header);
    for (let i = 0; i < contentsPages; i++) pages.push({ kind: 'contents', section: null, size: paper.slice(), stamps: mark(paper), links: [] });
    const rows = [];
    const all = job.sections.filter((s) => s.pages.length), tags = marks.labels.on ? tagsOf(job) : new Map();
    sections.forEach((s) => {
      const i = all.indexOf(s), mine = tags.get(s.id), first = pages.length, tag = mine ? labelText(marks, mine) : '';
      short = mine || `${i + 1}.`; inside = 0;
      if (titled) pages.push({ kind: 'title', section: s.id, size: paper.slice(), stamps: [...mark(paper), ...titleSheet(paper, tag || `${i + 1}`, s.title)], links: [] });
      for (const p of s.pages) {
        inside++;
        if (p.file === null) { pages.push({ kind: 'blank', section: s.id, size: paper.slice(), stamps: mark(paper), links: [] }); continue; }
        const opens = pages.length === first + (titled ? 1 : 0), at = placePage(factsOf(job, p), p.turn, marks, opens && tag ? { ...need, top: BAND } : need, p.crop);
        const page = { kind: 'page', section: s.id, file: p.file, index: p.index, turn: p.turn, size: at.size, place: at.place, squeezed: at.squeezed, stamps: mark(at.size) };
        if (p.crop) page.crop = p.crop;
        if (opens && tag) page.stamps.push(labelStamp(marks, at.size, tag));
        pages.push(page);
      }
      rows.push({ title: s.title, page: first, number: start + first, shown: marks.numbers.style === 'each' ? `${short}1` : `${start + first}`, mark: mine || (marks.labels.on ? '' : `${i + 1}`) });
      outline.push({ title: tag ? `${tag}: ${s.title}` : s.title, page: first, files: [...new Set(s.pages.filter((p) => p.file).map((p) => p.file))] });
    });
    if (wants) rows.forEach((row, i) => {
      const sheet = pages[Math.floor(i / rowsPerPage)], k = i % rowsPerPage, [W, H] = paper, y = r2(H - 138 - k * 24);
      if (!k) sheet.stamps.push({ text: i ? 'Contents, continued' : 'Contents', bold: true, size: 22, x: 64, y: r2(H - 92), align: 'left' });
      sheet.stamps.push({ text: row.mark, size: 11, x: 64, y, align: 'left' }, { text: row.title, size: 11, x: 92, y, align: 'left', room: r2(W - 64 - 92 - 44) }, { text: row.shown, bold: true, size: 11, x: r2(W - 64), y, align: 'right' }, { rule: r2(W - 128), x: 64, y: r2(y - 8) });
      sheet.links.push({ rect: [64, r2(y - 8), r2(W - 64), r2(y + 14)], to: row.page });
    });
    if (wants) outline.unshift({ title: 'Contents', page: 0, files: [] });
    return { pages, outline: marks.bookmarks ? outline : [], labels: start !== 1 ? [{ from: 0, style: 'D', start }] : [], rows, total };
  }

  // "Appendices lettered A, B, C" does not mean the cover sheet. `plain` on a section is the
  // person's own choice; without one, label what the request gave a letter ("Appendix B:
  // transcript"), or the appendices if it names them, and otherwise everything but cover
  // sheets and the work itself.
  function labelled(job) {
    const list = job.sections.filter((s) => s.pages.length), kinds = list.map((s) => Object.keys(Ask.typesIn(` ${Ask.plain(s.title)} `)));
    const behind = /^(?:Appendix|Annex)$/.test(job.marks.labels.word), from = behind ? kinds.findIndex((k) => k.includes('appendix')) : -1, given = (s) => (job.items[s.item] || {}).mark, some = job.items.some((i) => i.mark);
    return list.filter((s, i) => (s.plain !== undefined ? !s.plain : some ? given(s) : from >= 0 ? i >= from : !kinds[i].includes('cover-sheet') && !(behind && kinds[i].includes('report') && list.length > 1)));
  }

  // "Appendix B" in a free top corner of the page a document opens on.
  const letter = (marks, i) => (marks.labels.kind === 'A' ? (i > 25 ? String.fromCharCode(64 + Math.floor(i / 26)) : '') + String.fromCharCode(65 + (i % 26)) : `${i + 1}`);
  const labelText = (marks, tag) => `${marks.labels.word} ${tag}`.trim();
  // The letter each labelled document carries: the one they gave it, or the next one free.
  function tagsOf(job) {
    const named = labelled(job), given = new Map(named.map((s) => [s.id, (job.items[s.item] || {}).mark])), taken = new Set(given.values()), out = new Map();
    let n = 0;
    for (const s of named) { let t = given.get(s.id); if (!t) { do t = letter(job.marks, n++); while (taken.has(t)); } out.set(s.id, t); }
    return out;
  }
  function labelStamp(marks, [W, H], text) {
    const taken = [marks.numbers.on ? marks.numbers.pos : '', marks.header.on && marks.header.text.trim() ? marks.header.pos : ''], pos = ['top-right', 'top-left', 'top-centre'].find((p) => !taken.includes(p));
    return { text, bold: true, size: 12, x: pos === 'top-left' ? 36 : pos === 'top-right' ? r2(W - 36) : r2(W / 2), y: r2(H - 26), align: pos.slice(4) };
  }

  function titleSheet([W, H], n, title) {
    return [{ text: n, size: 13, x: 64, y: r2(H / 2 + 46), align: 'left' }, { rule: r2(W - 128), x: 64, y: r2(H / 2 + 34), weight: 1.2, ink: true }, { text: title, bold: true, size: 26, x: 64, y: r2(H / 2), align: 'left', wrap: r2(W - 128) }];
  }

  // ---- the file name ---------------------------------------------------------------------------
  const FIELDS = [
    ['surname', /^(?:your )?(?:surname|last ?name|family ?name)$/, 'Surname'],
    ['firstname', /^(?:your )?(?:first ?names?|forenames?|given ?names?)$/, 'First name'],
    ['initials', /^initials?$/, 'Initials'],
    ['name', /^(?:your )?(?:full ?)?name$/, 'Full name'],
    ['id', /^(?:your )?(?:(?:application|applicant|candidate|student|exam|registration|case|claim|reference|membership|order|ucas|matriculation)[ _-]?(?:number|no|id|ref|num)|id|number|reference|ref)$/, 'Number'],
    ['module', /^(?:module|course|unit|subject)(?:[ _-]?(?:code|name|title))?$/, 'Module code'],
    ['date', /^(?:today'?s ?)?(?:date|yyyy-?mm-?dd|dd-?mm-?yy(?:yy)?|yyyymmdd|ddmmyy(?:yy)?)$/, 'Date'],
    ['title', /^(?:document|doc|file|assignment|essay)?[ _-]?(?:title|type|name)$/, 'Document title'],
  ];
  const fieldFor = (word) => FIELDS.find(([, re]) => re.test(word.replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase().trim()) || re.test(word.toLowerCase().trim()));

  function nameParts(pattern) {                           // split a pattern into fields and fixed text
    const out = [];
    const re = /\[([^\]]+)\]|<([^>]+)>|\{([^}]+)\}|([\p{L}\p{N}]+(?: (?:name|number|code|id|no))?)|([^\p{L}\p{N}[<{]+)/giu;
    for (const m of pattern.matchAll(re)) {
      const inner = m[1] || m[2] || m[3], word = inner || m[4];
      const f = word ? fieldFor(word) : null;
      if (!f && !inner && word && word.includes(' ')) { const [a, b] = word.split(' '); out.push(...nameParts(a), { text: ' ' }, ...nameParts(b)); continue; }
      if (f) out.push({ field: f[0], label: f[0] === 'id' ? sayLabel(word) : f[2], as: word }); else out.push({ text: inner || m[4] || m[5] || m[0] });
    }
    return joinUp(out.reduce((list, p) => { const last = list[list.length - 1]; if (p.text !== undefined && last && last.text !== undefined) last.text += p.text; else list.push(p); return list; }, []));
  }
  const joinUp = (parts) => parts.map((p, i) => (p.text && /^ *(?:and|&|,) *$/i.test(p.text) && i && parts[i - 1].field && parts[i + 1] && parts[i + 1].field ? { text: ' ' } : p));
  const sayLabel = (w) => { const s = w.replace(/([a-z])([A-Z])/g, '$1 $2').replace(/[_-]/g, ' ').toLowerCase(); return s[0].toUpperCase() + s.slice(1); };

  // File names travel badly with accents and punctuation, so both are flattened.
  function safeName(s) {
    const special = { 'ß': 'ss', 'ø': 'o', 'Ø': 'O', 'ł': 'l', 'Ł': 'L', 'đ': 'd', 'Đ': 'D', 'æ': 'ae', 'Æ': 'AE', 'œ': 'oe' };
    return s.normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[ßøØłŁđĐæÆœ]/g, (c) => special[c]).replace(/[\\/:*?"<>|\x00-\x1f]/g, '-').replace(/\s+/g, ' ').replace(/^[ .]+|[ .]+$/g, '');
  }

  function fileName(pattern, fields, today, title) {
    const missing = [], parts = nameParts(pattern || '');
    let name = '';
    for (const p of parts) {
      if (p.text) { name += p.text; continue; }
      let v = p.field === 'date' ? dateAs(today, p.as) : p.field === 'title' ? title || fields.title || '' : p.field === 'name' ? [fields.firstname, fields.surname].filter(Boolean).join(' ') : p.field === 'initials' ? (fields.initials || [fields.firstname, fields.surname].filter(Boolean).map((s) => s[0]).join('')) : fields[p.field] || '';
      v = v.trim();
      if (!v) { missing.push(p); name += p.as; continue; }
      if (p.field !== 'date' && p.as.length > 2 && p.as === p.as.toUpperCase() && /[A-Z]/.test(p.as)) v = v.toUpperCase();
      if (/_/.test(pattern)) v = v.replace(/\s+/g, '-');
      name += v;
    }
    name = safeName(name);
    return { name: `${name || safeName(title || '') || 'Documents'}.pdf`, missing };
  }
  function dateAs(iso, as) {
    const [y, m, d] = iso.split('-'), a = as.toLowerCase().replace(/[^a-z]/g, '');
    if (a === 'ddmmyy') return d + m + y.slice(2);
    if (a === 'ddmmyyyy') return /-/.test(as) ? `${d}-${m}-${y}` : d + m + y;
    if (a === 'yyyymmdd' && !/-/.test(as)) return y + m + d;
    return iso;
  }

  // ---- does it do what they asked? --------------------------------------------------------------
  // result: { files: [{ name, bytes, pages, sizes: [[w, h]], title }], dpi, grey, lossy, nameHits: [], found: {} }
  function checks(job, result) {
    const { rules, marks } = job, out = [], files = result.files, total = files.reduce((n, f) => n + f.pages, 0);
    const pagesIn = (s) => s.pages.length, biggest = Math.max(0, ...files.map((f) => f.bytes)), all = files.reduce((n, f) => n + f.bytes, 0);
    const put = (rule, state, short, says, view) => out.push({ kind: rule.kind, from: rule.from, to: rule.to, quote: rule.quote, state, short, says, view });
    const many = files.length > 1, apart = many && job.split === 'sections';   // separate files share no contents page and no running numbers
    for (const r of rules) {
      if (r.kind === 'single') put(r, many ? 'broken' : 'met', many ? `${files.length} files` : `${Core.plural(total, 'page')}, one file`, many ? `You have chosen to save ${files.length} files. They asked for one.` : `Everything is in one file of ${Core.plural(total, 'page')}.`, 'give');
      else if (r.kind === 'separate') put(r, many || job.sections.filter(pagesIn).length < 2 ? 'met' : 'broken', many ? `${files.length} files` : 'one file', many ? `${files.length} separate files, one for each document.` : 'You have chosen one file. They asked for separate ones.', 'give');
      else if (r.kind === 'size') {
        const v = r.per === 'total' ? all : biggest, ok = v <= r.value;
        put(r, ok ? 'met' : 'broken', Core.size(v), ok ? `${many && r.per !== 'total' ? 'The largest file is' : 'It comes to'} ${Core.size(v)}. The limit is ${Core.size(r.value)}.` : `It comes to ${Core.size(v)}, which is ${Core.size(v - r.value)} over their limit.`, 'size');
      } else if (r.kind === 'pages') {
        const n = r.per === 'file' || apart ? Math.max(0, ...files.map((f) => f.pages)) : total, long = n !== total ? 'The longest file is ' : '';
        put(r, n <= r.value ? 'met' : 'broken', Core.plural(n, 'page'), n <= r.value ? `${long}${Core.plural(n, 'page')}. The most they will take is ${r.value}.` : `${long}${n} pages, which is ${n - r.value} too many.`, 'pages');
      }
      else if (r.kind === 'paper') {
        const [a, b] = PAPER[r.value], odd = files.flatMap((f) => f.sizes).filter(([w, h]) => !(near(w, a) && near(h, b)) && !(near(w, b) && near(h, a))).length;
        put(r, odd ? 'broken' : 'met', odd ? `${odd} not ${r.value}` : `all ${r.value}`, odd ? `${Core.plural(odd, 'page is', 'pages are')} another size. Choose ${r.value} under Numbers to fit them.` : `Every page is ${r.value}.`, 'marks');
      } else if (r.kind === 'numbers') {
        const moved = r.value && r.corner && marks.numbers.on && marks.numbers.pos !== r.corner, ok = r.value === marks.numbers.on && !moved, last = marks.numbers.start + total - 1;
        put(r, ok ? 'met' : 'broken', moved ? `${marks.numbers.pos.replace('-', ' ')}` : r.value ? (ok ? (apart ? 'each file' : `${marks.numbers.start} to ${last}`) : 'not numbered') : ok ? 'none added' : 'numbered', ok ? (r.value ? `${apart ? `Each file is numbered from ${marks.numbers.start}` : marks.numbers.style === 'each' ? 'Each document is numbered on its own' : `Numbered ${marks.numbers.start} to ${last}`}, ${marks.numbers.pos.replace('-', ' ')}.` : 'No page numbers have been added.') : moved ? `The numbers are ${marks.numbers.pos.replace('-', ' ')}. They asked for ${r.corner.replace('-', ' ')}.` : 'Page numbers are switched the other way from what they asked.', 'marks');
      } else if (job.split === 'sections' && (r.kind === 'contents' || r.kind === 'titles')) put(r, 'broken', 'separate files', `Separate files have no ${r.kind === 'contents' ? 'contents page' : 'title sheets'}. Choose one PDF under Hand in to get ${r.kind === 'contents' ? 'it' : 'them'}.`, 'give');
      else if (r.kind === 'labels') { const named = tagsOf(job), all = [...named.values()], n = all.length, first = labelText(marks, all[0]); put(r, marks.labels.on && n ? 'met' : 'broken', marks.labels.on && n ? (n > 1 ? `${first} to ${all[n - 1]}` : first) : 'not labelled', marks.labels.on && n ? `${Core.listOf(labelled(job).slice(0, 8).map((s) => `${s.title} is ${labelText(marks, named.get(s.id))}`))}.` : marks.labels.on ? 'No document has been picked to carry a label. Pick them under Numbers.' : 'Labels are switched off under Numbers.', 'marks'); }
      else if (r.kind === 'order') { const run = job.sections.filter((s) => s.pages.length && s.item !== null).map((s) => s.item), k = run.findIndex((x, i) => i && x < run[i - 1]); put(r, k < 0 ? 'met' : 'broken', k < 0 ? 'in order' : 'out of order', k < 0 ? 'The documents are in the order they gave.' : `They asked for ${job.items[run[k]].label} before ${job.items[run[k - 1]].label}.`, 'pages'); }
      else if (r.kind === 'itempages') { const n = job.sections.reduce((k, s) => k + (s.item === r.item ? s.pages.length : 0), 0), ok = n <= r.value; put(r, ok ? 'met' : 'broken', Core.plural(n, 'page'), ok ? `${job.items[r.item].label} is ${Core.plural(n, 'page')}.` : `${job.items[r.item].label} is ${n} pages and they will take ${r.value}.`, 'pages'); }
      else if (r.kind === 'contents') put(r, marks.contents ? 'met' : 'broken', marks.contents ? 'page 1' : 'none', marks.contents ? 'A contents page comes first, and its lines are links.' : 'There is no contents page. Switch it on under Numbers.', 'marks');
      else if (r.kind === 'bookmarks') put(r, marks.bookmarks ? 'met' : 'broken', marks.bookmarks ? Core.plural(job.sections.filter(pagesIn).length, 'bookmark') : 'none', marks.bookmarks ? 'Each document has a bookmark.' : 'Bookmarks are switched off.', 'marks');
      else if (r.kind === 'titles') put(r, marks.titles ? 'met' : 'broken', marks.titles ? 'added' : 'none', marks.titles ? 'A title sheet comes before each document.' : 'Title sheets are switched off.', 'marks');
      else if (r.kind === 'header') { const text = marks.header.text.trim(), odd = (result.lost || []).filter((c) => text.includes(c)), ok = marks.header.on && text && !odd.length; put(r, ok ? 'met' : 'broken', ok ? text : odd.length ? 'cannot print it' : 'fill it in', odd.length && marks.header.on ? `The tool has no typeface for ${Core.listOf(odd.slice(0, 5))}, so this line would print with question marks.` : ok ? `"${text}" is printed on every page.` : `Type your ${r.value} under Numbers and it goes on every page.`, 'marks'); }
      else if (r.kind === 'anonymous') {
        const hits = result.nameHits, where = hits && hits.length ? (typeof hits[0] === 'string' ? Core.listOf(hits) : `${hits.length === 1 ? 'page' : 'pages'} ${Core.listOf(hits.map(String))}`) : '';
        if (hits === null) put(r, 'you', 'your name?', 'Type your name under Hand in and every page is searched for it.', 'give');
        else if (result.nameOwn) put(r, 'broken', 'in your labels', hits.length ? `Your name is in ${result.nameOwn}, and on ${where}.` : `Your name is in ${result.nameOwn}, which goes into the file. Change it and it is gone.`, 'marks');
        else put(r, hits.length ? 'broken' : result.unread ? 'you' : 'met', hits.length ? `on ${Core.plural(hits.length, 'page')}` : result.unread ? 'check scans' : 'not found', hits.length ? `Your name is on ${where}.` : result.unread ? `Your name is not in any text it can read, but ${Core.plural(result.unread, 'page is a picture', 'pages are pictures')}, so look at those yourself.` : 'Your name is not on any page or in the file\'s details.', 'pages');
      } else if (r.kind === 'open') put(r, 'met', 'no password', 'The finished file opens without a password.', 'give');
      else if (r.kind === 'grey') put(r, result.grey && !result.inColour ? 'met' : 'you', result.grey && !result.inColour ? 'no colour' : result.grey ? 'some coloured print' : 'has colour', result.grey && result.inColour ? 'Every picture is in greys, but some typed words or drawings are in colour and stay that way. Print it in greys to a new PDF if that matters.' : result.grey ? 'Every picture is stored in greys.' : 'Some pages still have colour in them. Choose greys under Size.', 'size');
      else if (r.kind === 'colour') put(r, result.mono || job.size.grey ? 'broken' : 'met', result.mono ? 'black and white' : job.size.grey ? 'no colour' : 'colour kept', result.mono || job.size.grey ? `Scans are being made ${result.mono ? 'black and white' : 'grey'}. Switch that off under Size.` : 'Pages scanned in colour stay in colour.', 'size');
      else if (r.kind === 'dpi') { const ok = !result.dpi || result.dpi >= r.value * 0.95; put(r, ok ? 'met' : 'broken', result.dpi ? `${result.dpi} dpi` : 'no scans', ok ? (result.dpi ? `The coarsest scan is ${result.dpi} dpi.` : 'There are no scans, so print is sharp at any size.') : `At least one scan is down to ${result.dpi} dpi. Raise it under Size, or scan it again.`, 'size'); }
      else if (r.kind === 'pdfa') put(r, 'broken', 'not PDF/A', 'PDF/A is an archive format this tool does not make. Open the finished file in LibreOffice Draw or Acrobat and export it as PDF/A.', 'give');
      else if (r.kind === 'other-format') put(r, 'you', 'this makes PDFs', `They may want ${r.quote}, and this tool only makes PDFs. Check before you send it.`, 'give');
      else if (r.kind === 'name') { const miss = result.missing || []; put(r, miss.length ? 'broken' : 'met', miss.length ? 'fill it in' : files[0] ? files[0].name : '', miss.length ? `Fill in ${Core.listOf(miss.map((m) => m.label.toLowerCase()))} under Hand in.` : `Saved as ${files[0] ? files[0].name : ''}.`, 'give'); }
      else if (r.kind === 'yours') put(r, 'you', { deadline: 'yours to meet' }[r.value] || 'for you to check', YOURS[r.value] || 'Only you can check this.', r.value === 'deadline' ? '' : 'pages');
    }
    job.items.forEach((it, i) => {
      const mine = job.sections.filter((x) => x.item === i), n = mine.reduce((t, s) => t + s.pages.length, 0), spans = mine.map((s) => (result.found || {})[s.id]).filter(Boolean);
      const range = spans.length ? [Math.min(...spans.map((x) => x[0])), Math.max(...spans.map((x) => x[1]))] : null, sources = new Set(mine.flatMap((s) => s.pages.map((p) => p.file))).size, rule = { kind: 'item', from: it.from, to: it.to, quote: it.label };
      const where = range ? Core.range(...range) : Core.plural(n, 'page');
      if (!n) put(rule, it.optional ? 'you' : 'broken', it.optional ? 'none, optional' : 'missing', it.optional ? `No ${it.label}. They said it is optional.` : `Nothing here for ${it.label} yet.`, 'pages');
      else if (it.max && n > it.max * it.n) put(rule, 'broken', `${n} pages, not ${it.max}`, `${it.label} is ${n} pages and they will take ${it.max}.`, 'pages');
      else if (it.n > 1 && sources < it.n) put(rule, 'you', `${sources} of ${it.n}?`, `They asked for ${it.n} and this comes from ${Core.plural(sources, 'file')}. Check both are in it.`, 'pages');
      else put(rule, 'met', where, `${it.label}: ${where}.`, 'pages');
    });
    out.sort((a, b) => a.from - b.from);
    return out;
  }
  const near = (a, b) => Math.abs(a - b) < 3;
  const YOURS = {
    certified: 'Certified copies need a stamp or signature from whoever certified them. Check it shows on the page.', notarised: 'Check the notary\'s stamp shows on the page.', signed: 'Check the signature is there before you send it.',
    translated: 'Check the translation is in the pack next to the original.', recent: 'Check the date on the page is recent enough.', legible: 'Look through the pages once at full size before you send them.', deadline: 'The tool cannot send it for you. Put it in your calendar.',
  };

  // ---- splitting into several files that each fit ------------------------------------------------
  // weights: one number of bytes per page of the layout. Splits between documents where it can.
  function parts(pages, weights, limit, spare = 4000) {
    const out = [];
    let cur = null, size = 0;
    const open = (i) => { cur = { from: i, to: i }; size = spare; out.push(cur); };
    for (let i = 0; i < pages.length;) {
      let j = i, w = 0;
      while (j < pages.length && pages[j].section === pages[i].section) w += weights[j++];
      if (cur && size + w <= limit) { cur.to = j; size += w; i = j; continue; }
      if (w + spare <= limit) { open(i); cur.to = j; size += w; i = j; continue; }
      if (!cur || size > spare) open(i);
      for (; i < j; i++) { if (cur.to > cur.from && size + weights[i] > limit) open(i); cur.to = i + 1; size += weights[i]; }
    }
    return out;
  }

  return { start, sort, layout, labelled, tagsOf, letter, labelText, checks, fileName, nameParts, safeName, parts, placePage, titleOf, factsOf, PAPER, KINDS, natural };
})();
