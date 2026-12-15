// Reading the request itself: "a single PDF, no larger than 2 MB, in this order...". Every rule
// found keeps the place it was found (from, to), so the page can show its working on their words.
// The companion's ask.py follows this file line for line; tests hold the two together.

const Ask = (() => {
  const NUMBER = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, twelve: 12, fifteen: 15, twenty: 20, thirty: 30, fifty: 50, a: 1, an: 1, both: 2 };
  const NUM = '(\\d{1,4}|one|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty|thirty|fifty)';
  const toNumber = (s) => (/^\d/.test(s) ? Number(s) : NUMBER[s]);

  // Kinds of document people get asked for, with the words that give each away.
  const TYPES = [
    ['passport', 'passport'],
    ['id', 'photo id|proof of identity|identity card|id card|driving licen[cs]e|student card|\\bid\\b'],
    ['transcript', 'transcripts?|academic record|record of marks|module marks|grade report'],
    ['certificate', 'degree certificate|certificates?|diploma|award letter'],
    ['cv', '\\bcv\\b|curriculum vitae|\\bresume\\b|\\brésumé\\b'],
    ['statement', 'personal statement|statement of purpose|motivation(?: letter| statement)?|supporting statement|\\bsop\\b'],
    ['cover-letter', 'cover(?:ing)? letter'],
    ['reference', 'references?|referees?|recommendations?|testimonials?'],
    ['english', 'ielts|toefl|english (?:language|test|certificate|qualification|proficiency)[a-z ]*|language certificate|duolingo'],
    ['proposal', 'research proposal|proposal'],
    ['bank', 'bank statements?'],
    ['payslip', 'pay ?slips?|wage slips?'],
    ['address', 'proof of address|utility bill|council tax(?: bill)?'],
    ['tenancy', 'tenancy agreement|rental agreement|lease'],
    ['invoice', 'invoices?'],
    ['receipt', 'receipts?|till roll'],
    ['cover-sheet', 'cover ?sheet|submission form|front sheet'],
    ['form', 'application form|claim form|consent form|expenses? form|registration form|order form|\\bform\\b'],
    ['report', 'report|essay|dissertation|assignment|coursework'],
    ['appendix', 'appendix|appendices|annex(?:es)?'],
    ['insurance', 'insurance(?: certificate| policy| document)?|public liability'],
    ['photo', 'photographs?|photos?|headshot'],
    ['offer', 'offer letter|letter of offer|employment contract'],
    ['quote', 'quotations?|quotes?|estimates?'],
    ['portfolio', 'portfolio|work samples?|writing samples?'],
    ['visa', 'visa|share code|residence permit'],
    ['minutes', 'minutes|agenda'],
    ['accounts', 'accounts|balance sheet|budget'],
    ['risk', 'risk assessment|method statement'],
  ].map(([id, words]) => ({ id, re: new RegExp(`(?:^|[^a-z])(${words})(?=$|[^a-z])`, 'g') }));

  function typesIn(text) {                                // id -> length of the longest phrase that matched
    const out = {};
    for (const t of TYPES) {
      t.re.lastIndex = 0;
      for (let m = t.re.exec(text); m; m = t.re.exec(text)) { out[t.id] = Math.max(out[t.id] || 0, m[1].length); if (m.index === t.re.lastIndex) t.re.lastIndex++; }
    }
    if (out.english && out.certificate) delete out.certificate;       // "English language certificate"
    if (out.insurance && out.certificate) delete out.certificate;
    if (out.photo && (out.id || out.passport)) delete out.photo;
    return out;
  }

  // Same length as the original, so positions still point at the right words.
  function plain(text) {
    return text.replace(/[A-Z]/g, (c) => c.toLowerCase()).replace(/[‘’ʼ]/g, "'").replace(/[“”]/g, '"')
      .replace(/[‐-―]/g, '-').replace(/[ \t]/g, ' ').replace(/\r/g, ' ');
  }

  const MOST = 'no (?:larger|bigger|more|longer|greater) than|not (?:be )?(?:larger|bigger|more|longer|greater) than|(?:must|should|can|may|do) ?not (?:exceed|be (?:larger|bigger|more|longer|greater) than|be over|go over)|cannot (?:exceed|be (?:larger|bigger|more|longer) than|be over)|not exceed(?:ing)?|(?:a |the )?max(?:imum)?\\.?(?: file)?(?: size| length)?(?: of| is|:)?|up to|under|below|less than|fewer than|smaller than|within|(?:file )?(?:size )?limit(?:ed)?(?: of| is| to|:)?|at most|(?:file )?size:?';
  const AFTER = 'or (?:less|smaller|under|fewer)|max(?:imum)?|limit|at most|or below';
  const SIZE = new RegExp(`(?:(${MOST}|at least|minimum(?: of)?|more than|over) )?(?:a )?(\\d{1,3}(?:,\\d{3})+|\\d+(?:[.,]\\d+)?) ?-?(mb|mib|megabytes?|megs?|kb|kib|kilobytes?|gb|gigabytes?)\\b(?:[ ,(]{1,2}(${AFTER}))?`, 'g');
  const PAGES = new RegExp(`(?:(${MOST}|at least|minimum(?: of)?|exactly) )?(?:a )?(?:total of )?${NUM}(?: \\(\\d+\\))?[ -](?:single[- ]sided |a4 |printed )?(pages?|sides?|pp)\\b(?: of a4)?(?: in (?:total|length))?(?:[ ,(]{1,2}(${AFTER}))?`, 'g');

  // The sentence around a position: from the last full stop, semicolon or new line to the next.
  function sentence(t, at) {
    let a = at, b = at;
    while (a > 0 && !(t[a - 1] === '\n' || t[a - 1] === ';' || (/[.!?]/.test(t[a - 1]) && /\s/.test(t[a] || ' ')))) a--;
    while (b < t.length && !(t[b] === '\n' || t[b] === ';' || (/[.!?]/.test(t[b]) && (b + 1 >= t.length || /\s/.test(t[b + 1]))))) b++;
    return { from: a, to: b, text: t.slice(a, b) };
  }

  function read(text) {
    const t = plain(text), rules = [], items = [];
    const add = (kind, from, to, value, extra) => {
      while (from < to && /[\s,(:]/.test(text[from])) from++;
      while (to > from && /[\s,(:;]/.test(text[to - 1])) to--;
      rules.push({ kind, value, from, to, quote: text.slice(from, to), ...extra });
    };
    const each = (re, fn) => { re.lastIndex = 0; for (let m = re.exec(t); m; m = re.exec(t)) { fn(m); if (m.index === re.lastIndex) re.lastIndex++; } };
    const first = (re, fn) => { re.lastIndex = 0; const m = re.exec(t); if (m) fn(m); };

    findItems(text, t, items);
    const inItem = (p) => items.find((i) => p >= i.from && p < i.to);

    // One file or several
    let apart = null;
    first(/\b(?:(?:as |into |in |to |be )?(?:a |one |1 )?(?:single|combined|merged)(?: combined| merged)? (?:pdf|file|document|attachment|upload)(?: file| document)?|(?:as|into|in|to) (?:one|1) (?:pdf|file|document|attachment)(?: file| document)?|one pdf(?: file| document)?|(?:merge|combine)d? (?:them |everything |all [a-z ]{0,24})?(?:into|in|as|to) (?:a single|one)(?: pdf| file| document)*)\b/g, (m) => {
      const s = sentence(t, m.index);
      if (/^ (?:each|per|for (?:each|every))\b/.test(t.slice(m.index + m[0].length))) return;       // "one PDF per document" is several
      if (/\b(?:do not|don't|not|never|cannot|rather than|instead of)\b[^.,;]{0,40}$/.test(t.slice(s.from, m.index))) apart = s; else add('single', m.index, m.index + m[0].length, true);
    });
    first(/\b(?:(?:as |in )?(?:separate|individual) (?:pdfs?|files?|documents?|attachments?|uploads?)|(?:one|a) (?:pdf|file|document) (?:per|for each) [a-z]+|each (?:document|file|item) (?:separately|as a separate (?:pdf|file|document)|in its own (?:pdf|file)))\b/g, (m) => {
      if (/\b(?:not|don't|no|rather than|instead of)\b[^.]{0,24}$/.test(t.slice(Math.max(0, m.index - 40), m.index))) return;
      add('separate', m.index, m.index + m[0].length, true);
    });

    if (apart && !rules.some((r) => r.kind === 'separate')) add('separate', apart.from, apart.to, true);

    // File size. "Each" or "per file" limits one file; "in total" limits everything together.
    each(SIZE, (m) => {
      if (/^(?:at least|min)/.test(m[1] || '')) return;
      if (/^(?:more|over)/.test(m[1] || '') && !/\b(?:not|n't|won't|can't|cannot|nothing|reject(?:s|ed)?|never|don't|unable)\b[^.]{0,40}$/.test(t.slice(Math.max(0, m.index - 50), m.index)) && !/^[^.]{0,40}\b(?:reject|refus|(?:not|never|can't|won't|cannot) (?:be )?(?:accept|allow|permit|process|open|upload|go through)|returned|bounce|fail|too (?:big|large))/.test(t.slice(m.index + m[0].length))) return;
      const unit = m[3][0] === 'k' ? 1e3 : m[3][0] === 'g' ? 1e9 : 1e6, value = Math.round(Number(/,\d{3}$/.test(m[2]) ? m[2].replace(/,/g, '') : m[2].replace(',', '.')) * unit);
      const s = sentence(t, m.index).text, next = t.slice(m.index + m[0].length, m.index + m[0].length + 30);
      if (!(m[1] || m[4]) && !/\b(?:size|limit|max|maximum|exceed|larger|bigger|less than|under|attachments?|upload)\b/.test(s)) return;
      if (value < 1e4 || value > 5e9) return;
      add('size', m.index, m.index + m[0].length, value, { per: /^\W{0,3}(?:in total|total|altogether|combined|overall|per email|for everything)\b/.test(next) || (/\b(?:in total|total|combined size|altogether|per email|overall)\b/.test(s) && !/\b(?:each|per file|per document)\b/.test(s)) ? 'total' : 'file' });
    });

    // Page limits for the whole file (limits on one item were read with the item)
    each(PAGES, (m) => {
      if (inItem(m.index) || /^(?:at least|min)/.test(m[1] || '') || !(m[1] || m[4])) return;
      const s = sentence(t, m.index).text, about = typesIn(` ${s} `), named = items.map((it, i) => i).filter((i) => Object.keys(typesIn(` ${plain(items[i].label)} `)).some((k) => about[k])), [who] = named;
      if (named.length === 1 && !/\b(?:in total|altogether|overall|whole|entire|combined|single|one pdf|one file|one document)\b/.test(s)) { items[who].max = toNumber(m[2]); add('itempages', m.index, m.index + m[0].length, toNumber(m[2]), { item: who }); return; }
      const next = t.slice(m.index + m[0].length, m.index + m[0].length + 24);
      add('pages', m.index, m.index + m[0].length, toNumber(m[2]), { per: /^ ?\(?(?:each|per (?:file|document|pdf))\b/.test(next) ? 'file' : 'total' });
    });

    first(/\b(?:(?:in |on |to |all )?a4(?:[- ]sized?)?(?: pages?| paper| format| portrait)?)\b/g, (m) => { const p = t.slice(Math.max(0, m.index - 14), m.index); if (!/(?:sides?|pages?) of $/.test(p) || !rules.some((r) => r.kind === 'pages')) add('paper', m.index, m.index + m[0].length, 'A4'); });
    if (!rules.some((r) => r.kind === 'paper')) first(/\b(?:us letter|letter[- ]sized?|8\.5 ?(?:x|by) ?11)\b/g, (m) => add('paper', m.index, m.index + m[0].length, 'Letter'));

    // Page numbers, and where they said to put them
    first(/\b(?:page numbers?|(?:pages? (?:(?:must|should|to|need to|are to|will) )?(?:not )?(?:be )?(?:clearly |consecutively |sequentially )?)?(?:numbered|paginated)(?: consecutively| sequentially)?(?: pages?)?|number (?:all |the |each |every |your )*pages?|pagination)\b/g, (m) => {
      const s = sentence(t, m.index).text, v = /\btop\b/.test(s) ? 'top' : 'bottom', h = /\bright\b/.test(s) ? 'right' : /\bleft\b/.test(s) ? 'left' : /\bcent(?:re|er)\b/.test(s) ? 'centre' : '';
      const off = /\b(?:do not|don't|no|without) (?:add |include |use )?$/.test(t.slice(Math.max(0, m.index - 24), m.index)) || /\bnot\b/.test(m[0]);
      const corner = h || /\btop\b/.test(s) ? `${v}-${h || 'centre'}` : '';
      const style = /\bpage (?:x|1) of (?:y|\d+)\b/.test(s) ? 'page-of' : /\bx of y\b|\b1 of \d+\b/.test(s) ? 'of' : '';
      add('numbers', m.index, m.index + m[0].length, !off, { corner, style });
    });

    first(/\b(?:(?:an? |the )?(?:contents page|table of contents|list of contents|contents list|index page|index of (?:the )?documents|index))\b/g, (m) => add('contents', m.index, m.index + m[0].length, true));
    first(/\bbookmark(?:s|ed)?\b/g, (m) => add('bookmarks', m.index, m.index + m[0].length, true));
    first(/\b(?:divider|separator|section title|title sheet)(?: pages?| sheets?)?s?\b/g, (m) => add('titles', m.index, m.index + m[0].length, true));

    if (items.length > 1) first(/\bin (?:this|that|the following|the given|the same) order\b/g, (m) => add('order', m.index, m.index + m[0].length, true));

    // "Label each appendix A, B, C", "exhibits must be marked"
    first(/\b(?:label|mark|number|letter)(?:led|ed)? (?:up )?(?:each |every |all |any |your |the |of )*(appendix|appendices|exhibits?|annex(?:es)?|enclosures?|tabs?|schedules?)\b|\b(appendix|appendices|exhibits?|annex(?:es)?|enclosures?|tabs?|schedules?),?(?: which| that)? (?:must|should|need to|needs to|to|are to) (?:all |each )?be (?:clearly )?(?:label|mark|number|letter)(?:led|ed)\b/g, (m) => {
      const stem = (m[1] || m[2]).slice(0, 3), word = { app: 'Appendix', exh: 'Exhibit', ann: 'Annex', enc: 'Enclosure', tab: 'Tab', sch: 'Schedule' }[stem];
      add('labels', m.index, m.index + m[0].length, { word, kind: /\b(?:a, b|letters?|lettered)\b/.test(sentence(t, m.index).text) || stem === 'app' || stem === 'ann' ? 'A' : '1' });
    });

    const tag = items.find((i) => i.mark);
    if (tag && !rules.some((r) => r.kind === 'labels')) { const m = TAG.exec(text.slice(tag.from)); add('labels', tag.from, tag.from + m[1].length + m[2].length + 1, { word: m[1][0].toUpperCase() + m[1].slice(1).toLowerCase(), kind: /\d/.test(tag.mark) ? '1' : 'A' }); }

    // A number or name to print on every page, and names that must not appear
    first(/\b(?:your |the )?((?:candidate|student|exam|examination|registration|application|applicant|case|claim|reference|membership|order) (?:number|no\.?|id|reference)|student id|candidate id)\b[^.\n]{0,40}\b(?:on|at the top of|in the header of|to) (?:each|every|all)(?: of the)?(?: single)? pages?\b/g, (m) => add('header', m.index, m.index + m[0].length, m[1]));
    if (!rules.some((r) => r.kind === 'header')) first(/\b(?:each|every|all) pages? (?:must|should|needs? to|to)? ?(?:show|carry|include|have|bear|be (?:marked|labelled) with)s? (?:your |the )?((?:candidate|student|exam|registration|application|case|claim|reference) (?:number|no\.?|id)|student id)\b/g, (m) => add('header', m.index, m.index + m[0].length, m[1]));
    // "... your candidate number (Z0418)": they have already said what it is
    const header = rules.find((r) => r.kind === 'header'), given = header && new RegExp(`${header.value}\\)?(?: is|:)? ?\\(?([a-z]{0,4}-?\\d{3,12}[a-z]?)\\b`).exec(t);
    if (given) header.given = text.slice(given.index + given[0].length - given[1].length, given.index + given[0].length);
    first(/\b(?:(?:do not|don't|must not|should not|never) (?:include|put|write|state|give|show|add) your (?:own )?name|your name (?:must|should|does|may|can|is) ?not (?:to )?(?:appear|be (?:included|shown|on)|included|shown)|(?:but|and) not your (?:own )?name|(?:without|remove) your name|anonymous(?:ly)?(?: marking| marked)?|marked anonymously)\b/g, (m) => add('anonymous', m.index, m.index + m[0].length, true));

    first(/\b(?:(?:(?:must |should |do )?(?:not|never)|(?:is|are|must|should|do)n't) (?:be )?(?:password(?:[- ]?protect(?:ed|ion)?)?|encrypt(?:ed)?|lock(?:ed)?|secured|protected)(?: with a password)?|(?:(?:do )?(?:not|never)|don't) [^.\n]{0,24}\bwith a password|(?:no|without)(?: a)? passwords?(?: protection)?|unlocked|unprotected|not have a password|remove any passwords?)\b/g, (m) => add('open', m.index, m.index + m[0].length, true));

    first(/\b(?:black and white|black-and-white|gr[ae]yscale|monochrome)\b/g, (m) => {
      if (/\b(?:not|no|never)\b[^.]{0,20}$/.test(t.slice(Math.max(0, m.index - 30), m.index))) add('colour', m.index, m.index + m[0].length, true); else add('grey', m.index, m.index + m[0].length, true);
    });
    if (!rules.some((r) => r.kind === 'colour')) first(/\b(?:(?:in |full )colou?r|colou?r (?:scans?|copy|copies|pdf))\b/g, (m) => add(/^[^.]{0,24}\bnot (?:be )?(?:accepted|allowed|permitted|needed)/.test(t.slice(m.index + m[0].length)) ? 'grey' : 'colour', m.index, m.index + m[0].length, true));
    each(/\b(\d{2,4}) ?(?:dpi|ppi)\b/g, (m) => { if (!rules.some((r) => r.kind === 'dpi')) add('dpi', m.index, m.index + m[0].length, Number(m[1])); });
    first(/\bpdf\/a(?:-\d[abu]?)?\b/g, (m) => add('pdfa', m.index, m.index + m[0].length, true));
    if (!/\bpdf/.test(t)) first(/\b(?:word (?:document|file|format)|\.?docx?|jpe?g|\.?png|excel)\b/g, (m) => add('other-format', m.index, m.index + m[0].length, m[0]));

    findName(text, t, add);

    // Things only a person can check
    const yours = [[/\bcertified(?: true)? (?:cop(?:y|ies)|translations?)\b/g, 'certified'], [/\b(?:notari[sz]ed|apostilled?)\b/g, 'notarised'], [/\b(?:must be |should be |be )?signed(?: and dated)?\b/g, 'signed'],
      [/\btranslat(?:ed|ions?)(?: into english)?\b/g, 'translated'], [/\b(?:dated|issued) (?:with)?in the (?:last|past) [a-z0-9 ]{3,14}/g, 'recent'], [/\b(?:clear(?:ly)?|legible|readable)(?: and legible)?\b/g, 'legible'],
      [/\b(?:before|by|no later than|deadline(?: is)?:?|due(?: on| by)?:?) (?:(?:close of (?:play|business)|(?:the )?end of (?:the )?day|\d{1,2}[:.]\d\d ?(?:[ap]m)?|noon|midday|midnight|\d{1,2} ?(?:[ap]m|noon|midday))[ ,]{0,2})?(?:on )?(?:(?:mon|tues|wednes|thurs|fri|satur|sun)(?:day)?,? ?)?(?:the )?\d{1,2}(?:st|nd|rd|th)? (?:of )?(?:january|february|march|april|may|june|july|august|september|october|november|december)(?: \d{4})?/g, 'deadline']];
    for (const [re, why] of yours) first(re, (m) => { if (!rules.some((r) => m.index < r.to && m.index + m[0].length > r.from)) add('yours', m.index, m.index + m[0].length, why); });

    rules.sort((a, b) => a.from - b.from || b.to - a.to);
    // One answer per question: keep the strictest size and the first of anything else.
    const out = [];
    for (const r of rules) {
      const twin = out.find((o) => o.kind === r.kind && (o.per || '') === (r.per || '') && (r.kind !== 'yours' || o.value === r.value) && o.item === r.item);
      if (!twin) out.push(r); else if ((r.kind === 'size' || r.kind === 'pages') && r.value < twin.value) out[out.indexOf(twin)] = r;
    }
    return { rules: out, items };
  }

  // ---- what to call the file -----------------------------------------------------------------
  function findName(text, t, add) {
    const re = /\b(?:file ?names?|names?|named|call(?:ed)?|sav(?:e|ed|ing)|titled?|label(?:led)?)\b/g;
    // "Please call it PETRAUSKAS Flat 4": no underscores and no quotes, so only a direct instruction counts.
    let plainly = null;
    const loose = (at, verb) => {
      if (plainly || !/^(?:call|name|title|save)$/.test(verb)) return;
      const g = /^ (?:it|the (?:file|pdf|document|attachment)|your (?:file|pdf|document|attachment))(?: as)? ([^.,;:!?\n]{3,60})/.exec(text.slice(at, at + 110));
      if (!g || !/^(?:[A-Z0-9]|your |surname|last|first)/.test(g[1]) || /^(?:with|using|after|by|in|so|A |I |(?:PDF|Word|JPE?G|DOCX?)\b)/.test(g[1])) return;
      const value = g[1].trim().replace(/^your /, '').replace(/ (?:and|so|then|when|before|by|to|for|please|if|because)\b.*$/, ''), from = at + g[0].indexOf(value, 3);
      plainly = [from, from + value.length, value];
    };
    for (let m = re.exec(t); m; m = re.exec(t)) {
      let s = sentence(t, m.index).to;
      if (t.slice(s, s + 4) === '.pdf') s = sentence(t, s + 1).to;
      const rest = text.slice(m.index + m[0].length, Math.min(s + 5, m.index + 160));
      const hit = /["“‘']([^"”’']{3,80})["”’']/.exec(rest) || /([A-Za-z0-9[\]<>{}()+&-]+(?:[_ ,-]+[A-Za-z0-9[\]<>{}()+&-]+){0,7}\.pdf)\b/i.exec(rest) || /((?:[A-Za-z0-9[\]<>{}()-]+_)+[A-Za-z0-9[\]<>{}()-]+)/.exec(rest) || /((?:[[<{][^\]>}\n]{2,30}[\]>}][ _-]*){2,6})/.exec(rest);
      if (!hit) { loose(m.index + m[0].length, m[0]); continue; }
      let value = hit[1].trim().replace(/\.pdf$/i, '');
      const lead = /^(?:(?:it|the|this|your|file|files|pdf|document|as|is|must|should|be|in|format|using|please|following|convention|to|of|combined) )+/i.exec(value);
      if (lead) value = value.slice(lead[0].length);
      if (value.length < 3) continue;
      const from = m.index + m[0].length + hit.index + hit[0].indexOf(value);
      add('name', from, from + value.length + (/^\.pdf/i.test(text.slice(from + value.length)) ? 4 : 0), value);
      return;
    }
    if (plainly) add('name', ...plainly);
  }

  // ---- what to put in, and in which order -----------------------------------------------------
  const START = /\b(?:in (?:this|the following|the) order(?: (?:given|shown|listed))?(?: below)?|the following(?: (?:documents|items|files|evidence|supporting documents|information))?(?: in (?:this|the following|the) order)?|(?:documents|evidence|items) (?:required|needed)|(?:supporting |required )?(?:documents|items|evidence|attachments)(?= ?:)|(?:please )?(?:include|including|includes|containing|contains|contain|comprising|consisting of|made up of|attach|provide|submit|upload|send(?: us| me)?|enclose|scan(?: in)?|(?:start(?:ing)?|begin(?:ning)?) with|(?:we|you)(?:'ll| will)?(?: also)? (?:need|require)))\b/g;
  const PROTECT = /\b(?:front and back|terms and conditions|black and white|name and address|health and safety|profit and loss|research and development|signed and dated|terms & conditions|both sides)\b/g;

  function tidyLabel(raw) {
    let s = raw.replace(/\s+/g, ' ').trim().replace(/^[\s"'(]+|[\s"'.;:,]+$/g, '');
    s = s.replace(/^(?:and|then|plus|finally|followed by|also|lastly|or) /i, '');
    for (let i = 0; i < 3; i++) s = s.replace(/^(?:your|the|a|an|any|all|clear|certified|full|complete|most recent|latest|recent|up-to-date|current|signed|completed|relevant|(?:a )?(?:scanned |certified |clear |colour )?(?:scans?|cop(?:y|ies)|photocop(?:y|ies)) of(?: both sides of)?) (?=\S)/i, '');
    return s.replace(/ your (?=\S)/gi, ' ');              // "photo page of your passport" is a heading in the pack, and the pack is yours
  }

  const TAG = /^(appendix|annex|exhibit|schedule|enclosure|tab) ([a-z]|\d{1,2})\b[:.)]?\s*(?:[-\u2013] )?(?=\(?[a-z])/i;
  const TAGGED = /\b(?:appendix|annex|exhibit|schedule|enclosure) (?:[a-z]|\d{1,2})\b[:.)]? *(?:- )?(?!(?:and|or|to|must|should|in|on|for|of|is|at)\b)\(?[a-z](?:(?! (?:and|plus|then) (?:appendix|annex|exhibit|schedule|enclosure) )[^.,;:\n]){2,60}/g;
  const JOINED = / (?:(?:as|in|into|to) (?:a |an |one |1 )?(?:single|separate|combined|individual|one|pdf)|(?:by|before|no later than) (?:noon|midday|midnight|(?:mon|tues|wednes|thurs|fri|satur|sun)day|\d+(?:st|nd|rd|th| ?[ap]m)?))\b[^()]*$/i;

  function makeItem(text, from, to) {
    while (from < to && /[\s,;]/.test(text[from])) from++;
    const joined = JOINED.exec(text.slice(from, to));     // "... and references as a single PDF of ten pages"
    if (joined) to = from + joined.index;
    const which = /^which (?:should|must|need to|are to)\b[^:]*:\s*/i.exec(text.slice(from, to));      // "..., which should be lettered: Appendix A ..."
    if (which) from += which[0].length;
    while (to > from && /[\s,;.]/.test(text[to - 1])) to--;
    const raw = text.slice(from, to), low = plain(raw), item = { from, to, n: 1, max: 0, optional: false }, tag = TAG.exec(raw);
    if (tag) item.mark = tag[2].toUpperCase();
    item.optional = /\b(?:optional|if (?:applicable|relevant|available|you have)|where (?:applicable|relevant|available))\b/.test(low);
    PAGES.lastIndex = 0;
    const p = PAGES.exec(low);
    if (p && !/^(?:at least|min)/.test(p[1] || '')) item.max = toNumber(p[2]);
    let label = (tag ? raw.slice(tag[0].length).replace(/^\(([^)]*)\)?/, '$1 ') : raw).replace(/\s*[([][^)\]]*[)\]]/g, '').replace(/ in (?:this|that|the same|the given) order\b.*$/i, '');
    label = label.replace(/(?:,| -| –|:)\s.*$/, '');
    if (p) item.each = /\beach\b/.test(low);
    if (p) label = label.replace(new RegExp(`[ ,]*(?:of |that is |which is )?(?:${MOST})? ?(?:a )?${NUM}[ -](?:single[- ]sided |a4 |printed )?(?:pages?|sides?)\\b.*$`, 'i'), '');
    label = tidyLabel(label);
    const c = new RegExp(`^(?:(?:last|past|previous) )?${NUM}(?: ?x)? (?!(?:months?|weeks?|years?|days?|pages?|sides?)\\b)(?:recent |academic |signed |professional )?(?=[a-z])`, 'i').exec(label);
    if (c) { const n = toNumber(c[1].toLowerCase()); if (n && n <= 12) { item.n = n; label = label.slice(c[0].length); } }
    label = tidyLabel(label);
    item.label = label ? label[0].toUpperCase() + label.slice(1) : '';
    if (/^(?:in (?:this|that|the) (?:[a-z]+ )?order$|which |(?:call|ring|phone|e-?mail|let|contact|reply|speak|tell|write|text|message|thank|thanks)(?: |$))/i.test(label)) return null;
    return item.label.length >= 2 && item.label.length <= 90 ? item : null;
  }

  function findItems(text, t, items) {
    // A bulleted or numbered list, one thing per line
    const lines = [];
    for (let p = 0; p <= t.length;) { let e = t.indexOf('\n', p); if (e < 0) e = t.length; lines.push([p, e]); p = e + 1; }
    const bullet = /^\s*(?:[-*•·▪●–]|\(?\d{1,2}[.):]|\(?[a-z][.)])\s+(?=\S)/i;
    let best = [], run = [], pick = null;
    const close = () => { if (run.length > best.length) best = run; run = []; };
    for (const [a, b] of lines) {
      const m = bullet.exec(text.slice(a, b));
      if (m) run.push([a + m[0].length, b]); else if (t.slice(a, b).trim()) close();
    }
    close();
    if (best.length >= 2) {
      const found = best.map(([a, b]) => makeItem(text, a, b)).filter(Boolean);
      const known = found.filter((i) => Object.keys(typesIn(` ${plain(i.label)} `)).length).length;
      if (known * 2 >= found.length) pick = { score: 99, parts: found };
    }
    // Otherwise a sentence: "... in this order: your passport, a transcript and two references."
    START.lastIndex = 0;
    for (let m = START.exec(t); m && !(pick && pick.score === 99); m = START.exec(t)) {
      let a = m.index + m[0].length;
      const s = sentence(t, m.index), gap = t.slice(a, s.to), colon = gap.indexOf(':');
      const strong = /order|following|required|needed/.test(m[0]);
      if (colon >= 0 && colon < 70 && !gap.slice(0, colon).includes(',')) a += colon + 1; else if (/^\s*$/.test(gap)) { const nl = t.slice(a).search(/\S/); if (nl < 0) continue; a += nl; }
      let b = sentence(t, Math.min(a + 1, t.length)).to;
      b = Math.max(a, Math.min(b, t.length));
      const wrapper = /^[^,;\n]*\b(?:pdf|file|document|mb|kb|attachment)\b[^,;\n]*?\b(?:with|containing|including|includes|of)\s+(?=\S)/.exec(t.slice(a, b));   // "one PDF under 2 MB with your payslip, ..."
      if (wrapper) a += wrapper[0].length;
      const parts = splitList(t, a, b).map(([x, y]) => makeItem(text, x, y)).filter(Boolean);
      const known = parts.filter((i) => Object.keys(typesIn(` ${plain(i.label)} `)).length).length;
      const score = known * 2 + (strong ? 1 : 0) + (colon >= 0 ? 1 : 0);
      if (parts.length >= 2 && known >= Math.max(1, Math.ceil(parts.length / 2)) && (!pick || score > pick.score)) pick = { score, parts };
    }
    if (pick) items.push(...pick.parts);
    // "Appendix A: questionnaire. Appendix B: interview transcript." names each one, wherever it stands.
    const tagged = items.some((i) => i.mark) ? [] : [...t.matchAll(TAGGED)].map((m) => makeItem(text, m.index, m.index + m[0].length)).filter((i) => i && i.mark);
    if (tagged.length > 1) {
      const main = items.length ? null : /(?:^|\n|[.:] |\b(?:your|the|an?) )((?:essay|report|dissertation|coursework|assignment|portfolio|proposal))\b/.exec(t.slice(0, tagged[0].from));
      if (main) items.push(makeItem(text, main.index + main[0].length - main[1].length, main.index + main[0].length));
      items.push(...tagged);
    }
    if (items.some((i) => i.mark)) for (let i = items.length - 1; i >= 0; i--) if (!items[i].mark && /^(?:appendix|appendices|annex(?:es)?|exhibits?|enclosures?|schedules?)$/i.test(items[i].label)) items.splice(i, 1);
    const shared = items.find((i) => i.max && i.each);      // "a CV and cover letter (two sides each)"
    if (shared) for (const i of items) i.max = i.max || shared.max;
    for (const i of items) delete i.each;
  }

  function splitList(t, a, b) {
    let s = t.slice(a, b).replace(PROTECT, (x) => x.replace(/[ ,&]/g, '_'));
    let depth = 0;
    s = Array.from(s, (c) => { if (c === '(' || c === '[') depth++; if (c === ')' || c === ']') depth = Math.max(0, depth - 1); return depth && /[,; ]/.test(c) ? '_' : c; }).join('');
    const out = [], cut = /\s*(?:[,;]\s*(?:and )?(?:then |finally |lastly |plus |followed by )?| and (?:then |finally |lastly )?| then | plus | followed by | & )\s*/g;
    let p = 0;
    for (let m = cut.exec(s); m; m = cut.exec(s)) { if (m.index > p) out.push([a + p, a + m.index]); p = m.index + m[0].length; }
    if (p < s.length) out.push([a + p, b]);
    return out;
  }

  // ---- which of your files is which ------------------------------------------------------------
  const STOP = new Set('your with from that this copy scan file document documents most recent page pages signed both sides each final version draft image photo scanned'.split(' '));
  function words(text) {
    return plain(text.replace(/([a-z])([A-Z])/g, '$1 $2')).replace(/\.[a-z0-9]{2,5}$/, '').replace(/[^a-zÀ-ɏ]+/g, ' ').trim();
  }
  const keywords = (s) => words(s).split(' ').filter((w) => w.length >= 4 && !STOP.has(w));

  function score(label, file) {                           // file: { name, text, picture }
    const want = typesIn(` ${plain(label)} `), name = words(file.name), head = words(file.text.slice(0, 220)), body = words(file.text.slice(0, 1500));
    const inName = typesIn(` ${name} `), inHead = typesIn(` ${head} `), inBody = typesIn(` ${body} `);
    let s = 0;
    for (const [id, len] of Object.entries(want)) {
      if (inName[id]) s += 6 + Math.min(inName[id], len) / 20;
      if (inHead[id]) s += 5 + Math.min(inHead[id], len) / 20; else if (inBody[id]) s += 2;
    }
    for (const w of new Set(keywords(label))) {
      const stem = w.replace(/(?:ies|s)$/, '');
      if (name.includes(stem)) s += 2; if (head.includes(stem)) s += 1.5; else if (body.includes(stem)) s += 0.5;
    }
    // Some documents never say what they are, but a CV has its headings and a letter its "I am applying".
    if (want.cv && new Set(body.match(/\b(?:education|experience|employment|skills|languages|interests|volunteering|referees|projects|achievements)\b/g)).size >= 3) s += 5;
    if (want['cover-letter'] && /\bdear\b/.test(body) && /\b(?:apply|applying|application)\b/.test(body)) s += 5;
    if (want.photo && file.picture) s += 4;
    return Math.round(s * 100) / 100;
  }

  // Give every file to the item it fits best. Anything that fits nothing is returned as spare.
  function match(items, files) {
    const out = items.map(() => []), spare = [], why = {};
    const rows = files.map((f, i) => ({ i, f, s: items.map((it) => score(it.label, f)) }));
    for (const r of rows) {
      let best = -1;
      r.s.forEach((v, k) => { if (v >= 3 && (best < 0 || v > r.s[best])) best = k; });
      if (best < 0) spare.push(r.f.id); else { out[best].push(r.f.id); why[r.f.id] = r.s[best]; }
    }
    // One file left over and one item still empty: they almost certainly belong together.
    const empty = out.map((l, k) => [l, k]).filter(([l, k]) => !l.length && !items[k].optional);
    if (spare.length === 1 && empty.length === 1) { out[empty[0][1]].push(spare[0]); why[spare[0]] = 0; spare.length = 0; }
    return { items: out, spare, why };
  }

  // Where does each document begin inside one long file? Clues are added up page by page: a
  // bookmark, "page 1 of 3", a new kind of heading, a letter's opening, a blank page before it.
  function starts(file, items = []) {
    const marks = new Map((file.outline || []).map((o) => [o.page, o.title])), out = [0];
    const wanted = new Set(items.flatMap((i) => Object.keys(typesIn(` ${plain(i.label)} `))));
    let kinds = null;
    file.pages.forEach((p, i) => {
      const text = plain(p.words || ''), head = Object.keys(typesIn(` ${words((p.words || '').slice(0, 220))} `)), prev = file.pages[i - 1];
      const top = (p.words || '').split('\n').map((l) => l.trim()).filter(Boolean).slice(0, 3).join(' '), up = Object.keys(typesIn(` ${words(top)} `));
      if (!i || p.blank) { if (!i) kinds = up; return; }
      let s = 0;
      if (marks.size > 1 && marks.has(i)) s += 5;
      if (/\bpage 1 (?:of|\/) ?\d+\b|(?:^|\n) *1 ?(?:of|\/) ?\d+ *(?:\n|$)/.test(text)) s += 4;
      if (/\bpage (?:[2-9]|\d\d+) (?:of|\/) ?\d+\b/.test(text)) s -= 6;
      if (prev.blank) s += 2;
      if (Math.abs(prev.w - p.w) > 20 || Math.abs(prev.h - p.h) > 20) s += 1.5;
      if (prev.scan !== p.scan) s += 1.5;
      if (/\bdear [a-z]|\bto whom it may concern\b/.test(text.slice(0, 500))) s += 2;
      // A heading counts in full only at the very top, and "References" alone is a section of a CV.
      const fresh = head.filter((k) => !kinds.includes(k) && !/^(?:references|referees)\b/i.test(top));
      if (fresh.length) s += !fresh.some((k) => up.includes(k)) ? 1.5 : fresh.some((k) => wanted.has(k)) ? 4.5 : 3;
      if (s >= 4) { out.push(i); kinds = up; }
    });
    return out;
  }

  // Divide a file that holds several of the documents asked for. Null means "leave it whole".
  function divide(file, items, alone) {
    const used = (from, to) => file.pages.map((p, i) => i).slice(from, to), titles = new Map((file.outline || []).map((o) => [o.page, o.title]));
    if (file.pages.every((p) => !(p.words || '').trim())) {     // nothing to read: trust blank sheets between documents
      const runs = [];
      file.pages.forEach((p, i) => { if (p.blank) { runs.push(null); return; } const last = runs[runs.length - 1]; if (last) last.pages.push(i); else runs.push({ pages: [i] }); });
      const real = runs.filter(Boolean);
      return alone && real.length === items.length && real.length > 1 ? real.map((r, k) => ({ ...r, item: k })) : null;
    }
    const at = starts(file, items), runs = [];
    at.forEach((from, k) => {
      const text = file.pages.slice(from, Math.min(from + 2, at[k + 1] || Infinity)).map((p) => p.words || '').join('\n'), name = titles.get(from) || '';
      const s = items.map((it) => score(it.label, { name, text })), best = s.indexOf(Math.max(...s)), item = s[best] >= 3 ? best : -1, last = runs[runs.length - 1];
      const pages = used(from, at[k + 1]);
      if (last && (item < 0 || item === last.item)) last.pages.push(...pages); else runs.push({ pages, item });
    });
    return new Set(runs.map((r) => r.item).filter((i) => i >= 0)).size > 1 ? runs.map((r) => (r.item < 0 ? { pages: r.pages } : r)) : null;
  }

  return { read, match, score, starts, divide, typesIn, words, plain };
})();
