// ---------------------------------------------------------------- Word (.docx) templates

const EACH = /\{\{\s*each(?: row)?\s*\}\}|«\s*each(?: row)?\s*»/i;
const INLINE_CONTAINERS = ['w:hyperlink', 'w:smartTag', 'w:customXml', 'w:ins', 'w:moveTo', 'w:bdo', 'w:dir', 'w:fldSimple'];
const KEEP_FIELDS = /^(PAGE|NUMPAGES|SECTIONPAGES|SECTION|TOC|TC|REF|PAGEREF|HYPERLINK|SEQ|STYLEREF|NOTEREF|INCLUDEPICTURE|SYMBOL|EQ|AUTHOR|TITLE|FILENAME|DOCPROPERTY|CREATEDATE|SAVEDATE|PRINTDATE|INDEX|XE|LISTNUM|AUTONUM|AUTONUMLGL|AUTONUMOUT|BARCODE|DISPLAYBARCODE|FORMTEXT|FORMCHECKBOX|FORMDROPDOWN|USERNAME|USERINITIALS|USERADDRESS|ADVANCE|GOTOBUTTON|MACROBUTTON|PRINT|QUOTE|=)$/;

// The runs (and simple fields) of a paragraph in reading order, without
// going into text boxes or deleted text.
function inlineTokens(p) {
  const out = [];
  (function walk(node) {
    for (const x of node.c) {
      if (!isEl(x)) continue;
      if (x.n === 'w:r') out.push({ kind: 'run', node: x, parent: node });
      else if (x.n === 'w:fldSimple') out.push({ kind: 'simple', node: x, parent: node });
      else if (x.n === 'w:sdt') { const content = child(x, 'w:sdtContent'); if (content) walk(content); }
      else if (INLINE_CONTAINERS.includes(x.n)) walk(x);
    }
  })(p);
  return out;
}

function runText(run) {
  let s = '';
  for (const c of run.c) {
    if (isEl(c, 'w:t')) s += textOf(c);
    else if (isEl(c, 'w:tab')) s += '\t';
    else if (isEl(c, 'w:br') || isEl(c, 'w:cr')) s += '\n';
  }
  return s;
}

// Split a field's instruction into words and quoted strings. Values of
// nested fields arrive as markers so quotes inside them cannot confuse it.
function instrTokens(s) {
  const out = [];
  const re = /"((?:[^"\\]|\\.)*)"|“([^”]*)”|(\S+)/g;
  let m;
  while ((m = re.exec(s))) out.push({ text: m[1] !== undefined ? m[1].replace(/\\(.)/g, '$1') : m[2] !== undefined ? m[2] : m[3], quoted: m[3] === undefined });
  return out;
}

function parseSwitches(toks) {
  const sw = {};
  const args = [];
  for (let i = 0; i < toks.length; i++) {
    const t = toks[i];
    if (!t.quoted && /^\\[*@#bfmvlcedx]$/i.test(t.text)) {
      const k = t.text[1].toLowerCase();
      if (k === 'm' || k === 'v' || k === 'd') { sw[k] = true; continue; }
      const val = toks[i + 1] ? toks[i + 1].text : '';
      i++;
      if (k === '*') (sw.star = sw.star || []).push(val);
      else sw[k] = val;
    } else args.push(t);
  }
  return { sw, args };
}

const ADDRESS_TOKENS = {
  _TITLE0_: 'Title', _FIRST0_: 'First name', _LAST0_: 'Last name', _SUFFIX0_: 'Suffix', _NICK0_: 'Nickname',
  _COURTESY0_: 'Title', _COMPANY_: 'Organisation', _STREET1_: 'Address 1', _STREET2_: 'Address 2',
  _CITY_: 'Town', _STATE_: 'County', _POSTAL_: 'Postcode', _COUNTRY_: 'Country', _FULL0_: 'Full name',
};
const DEFAULT_ADDRESS = '<<_TITLE0_ >><<_FIRST0_>><< _LAST0_>><< _SUFFIX0_>>\n<<_COMPANY_\n>><<_STREET1_\n>><<_STREET2_\n>><<_CITY_>><<\n_STATE_>><<\n_POSTAL_>><<\n_COUNTRY_>>';
const DEFAULT_GREETING = '<<_BEFORE_ Dear >><<_FIRST0_>><< _AFTER_ ,>>';

function addressFieldsOf(fmt) {
  const out = [];
  const re = /_[A-Z]+[0-9]?_/g;
  let m;
  while ((m = re.exec(fmt))) if (ADDRESS_TOKENS[m[0]] && !out.includes(ADDRESS_TOKENS[m[0]])) out.push(ADDRESS_TOKENS[m[0]]);
  return out;
}

// Fill Word's <<...>> groups: a group's own words appear only when its field has a value.
function fillAddressFormat(fmt, valueOf) {
  let anyValue = false;
  const out = fmt.replace(/<<([\s\S]*?)>>/g, (m, group) => {
    const tm = /_[A-Z]+[0-9]?_/.exec(group);
    if (!tm) return group;
    if (tm[0] === '_BEFORE_' || tm[0] === '_AFTER_') return group.replace(tm[0], '').replace(/^ /, '');
    const name = ADDRESS_TOKENS[tm[0]];
    const v = name ? valueOf(name) : '';
    if (!v) return '';
    anyValue = true;
    return group.replace(tm[0], () => v);
  });
  return { text: out, anyValue };
}

// Read the fields one Word instruction asks for, without filling anything.
function describeInstr(instr) {
  const toks = instrTokens(instr);
  if (!toks.length) return { type: '' };
  const type = toks[0].text.toUpperCase();
  const { sw, args } = parseSwitches(toks.slice(1));
  return { type, sw, args };
}

function evaluateField(instr, nestedValues, ctx) {
  // nested values arrive as \uE000n\uE001 markers
  const resolve = (s) => s.replace(/\uE000(\d+)\uE001/g, (m, i) => nestedValues[+i]);
  const raw = describeInstr(instr);
  const type = raw.type.replace(/\uE000\d+\uE001/g, '');
  const args = raw.args.map((a) => ({ text: resolve(a.text), quoted: a.quoted }));
  const sw = {};
  for (const k of Object.keys(raw.sw)) sw[k] = Array.isArray(raw.sw[k]) ? raw.sw[k].map(resolve) : typeof raw.sw[k] === 'string' ? resolve(raw.sw[k]) : raw.sw[k];
  if (ctx.display) {
    // showing a template rather than filling it: the page decides how
    const shown = ctx.display(type, args, sw);
    if (shown !== undefined) return shown;
  }
  if (type === 'MERGEFIELD') {
    const name = args.map((a) => a.text).join(' ').trim();
    const ref = { name, key: fieldKey(name), format: sw['@'] || sw['#'] || '', fallback: '', syntax: 'mergefield' };
    for (const s of sw.star || []) if (/^(upper|lower|caps|firstcap)$/i.test(s)) ref.caseFmt = s.toLowerCase();
    const r = ctx.value(ref);
    let text = r.text;
    if (text) text = (sw.b || '') + text + (sw.f || '');
    return { text, empty: !r.text, ref };
  }
  if (type === 'MERGEREC' || type === 'MERGESEQ') return { text: String(ctx.number()), empty: false };
  if (type === 'DATE' || type === 'TIME') {
    const d = parseDate(ctx.date());
    const pic = sw['@'] || (type === 'TIME' ? 'HH:mm' : 'dd/MM/yyyy');
    return { text: d ? formatDate(d, pic) : ctx.date(), empty: false, dateField: true };
  }
  if (type === 'NEXT') { ctx.next(); return { text: '', empty: false, next: true }; }
  if (type === 'NEXTIF' || type === 'SKIPIF') {
    ctx.note(`${type} fields are not supported; it was left out.`);
    return { text: '', empty: false };
  }
  if (type === 'IF') {
    const a = args.map((x) => x.text);
    let cond, yes, no;
    if (a.length >= 4 && ['=', '<>', '<', '>', '<=', '>='].includes(a[1])) {
      const left = a[0], op = a[1], right = a[2];
      yes = a[3] || ''; no = a[4] || '';
      const ln = parseNumber(left), rn = parseNumber(right);
      if (ln !== null && rn !== null && !/[*?]/.test(right)) {
        cond = { '=': ln === rn, '<>': ln !== rn, '<': ln < rn, '>': ln > rn, '<=': ln <= rn, '>=': ln >= rn }[op];
      } else if (op === '=' || op === '<>') {
        const pattern = new RegExp('^' + right.replace(/[.+^${}()|[\]\\]/g, '\\$&').replace(/\*/g, '.*').replace(/\?/g, '.') + '$', 'i');
        cond = pattern.test(left) === (op === '=');
      } else {
        const c = left.localeCompare(right);
        cond = { '<': c < 0, '>': c > 0, '<=': c <= 0, '>=': c >= 0 }[op];
      }
    } else if (a.length >= 2) {
      // IF value "yes" "no": true when the value is not empty
      cond = a[0] !== '' && a[0] !== '0'; yes = a[1] || ''; no = a[2] || '';
    } else return null;
    const text = cond ? yes : no;
    return { text, empty: !text, ifBranch: cond };
  }
  if (type === 'ADDRESSBLOCK') {
    const fmt = (sw.f || DEFAULT_ADDRESS).replace(/\r\n|\r/g, '\n');
    const excludeCountry = sw.e || '';
    const includeCompany = sw.c === undefined || sw.c !== '0';
    const { text } = fillAddressFormat(fmt, (name) => {
      if (name === 'Organisation' && !includeCompany) return '';
      const v = ctx.value({ name, key: fieldKey(name), format: '', fallback: '', syntax: 'address' }).text;
      if (name === 'Country' && excludeCountry && v.trim().toLowerCase() === excludeCountry.trim().toLowerCase()) return '';
      return v;
    });
    const lines = text.split('\n').map((l) => l.replace(/\s+/g, ' ').trim()).filter(Boolean);
    return { text: lines.join('\n'), empty: !lines.length };
  }
  if (type === 'GREETINGLINE') {
    const fmt = sw.f || DEFAULT_GREETING;
    const fill = fillAddressFormat(fmt, (name) => ctx.value({ name, key: fieldKey(name), format: '', fallback: '', syntax: 'greeting' }).text);
    if (!fill.anyValue) return { text: sw.e || 'Dear Sir or Madam,', empty: false, usedFallback: true };
    return { text: fill.text.replace(/\s+,/g, ',').replace(/\s+/g, ' ').trim(), empty: false };
  }
  if (type === 'FILLIN' || type === 'ASK') {
    ctx.note(`${type} fields ask a question while merging in Word; it was left as it is.`);
    return null;
  }
  return null;
}

// Gather the complex fields (begin, instruction, separate, result, end) of
// one paragraph, nested ones inside their parents. Fields that carry on into
// another paragraph are left alone.
function paragraphFields(tokens) {
  const top = [];
  const stack = [];
  tokens.forEach((t, i) => {
    if (t.kind === 'simple') {
      const f = { simple: true, start: i, end: i, parts: [attr(t.node, 'w:instr') || ''], resultRuns: children(t.node, 'w:r') };
      if (!stack.length) top.push(f);
      else if (stack[stack.length - 1].phase === 'instr') stack[stack.length - 1].parts.push({ field: f });
      return;
    }
    for (const c of t.node.c) {
      if (isEl(c, 'w:fldChar')) {
        const type = attr(c, 'w:fldCharType');
        if (type === 'begin') stack.push({ start: i, parts: [], phase: 'instr', resultRuns: [] });
        else if (type === 'separate' && stack.length) stack[stack.length - 1].phase = 'result';
        else if (type === 'end' && stack.length) {
          const f = stack.pop();
          f.end = i;
          if (stack.length) { if (stack[stack.length - 1].phase === 'instr') stack[stack.length - 1].parts.push({ field: f }); }
          else top.push(f);
        }
      } else if (isEl(c, 'w:instrText') && stack.length && stack[stack.length - 1].phase === 'instr') {
        stack[stack.length - 1].parts.push(textOf(c));
      } else if (isEl(c, 'w:t') && stack.length && stack[stack.length - 1].phase === 'result') {
        if (!stack[stack.length - 1].resultRuns.includes(t.node)) stack[stack.length - 1].resultRuns.push(t.node);
      }
    }
  });
  return { fields: top, open: stack.length > 0 };
}

function fieldResultText(f) { return f.resultRuns.map(runText).join(''); }

function evaluateComplex(f, ctx) {
  const values = [];
  let instr = '';
  for (const part of f.parts) {
    if (typeof part === 'string') instr += part;
    else {
      const r = evaluateComplex(part.field, ctx);
      values.push(r ? r.text : fieldResultText(part.field));
      instr += `\uE000${values.length - 1}\uE001`;
    }
  }
  return evaluateField(instr, values, ctx);
}

// A paragraph as it reads with each top-level Word field shown as «Name».
function displayText(tokens, fields) {
  let text = '';
  const spans = [];
  let i = 0;
  const label = (f) => {
    const d = describeInstr(f.parts.map((x) => (typeof x === 'string' ? x : '')).join(''));
    if (d.type === 'MERGEFIELD') return '«' + d.args.map((a) => a.text).join(' ').trim() + '»';
    if (d.type === 'ADDRESSBLOCK') return '«Address block»';
    if (d.type === 'GREETINGLINE') return '«Greeting line»';
    if (d.type === 'IF') return '«IF …»';
    if (d.type === 'NEXT') return '';
    return fieldResultText(f);
  };
  while (i < tokens.length) {
    const fi = fields.findIndex((f) => f.start === i);
    if (fi >= 0) {
      const l = label(fields[fi]);
      spans[fi] = [text.length, text.length + l.length];
      text += l;
      i = fields[fi].end + 1;
      continue;
    }
    if (tokens[i].kind === 'run' && !tokens[i].node.c.some((c) => isEl(c, 'w:fldChar') || isEl(c, 'w:instrText'))) text += runText(tokens[i].node);
    i++;
  }
  return { text: text.replace(/[\t\n]/g, ' '), spans };
}

function runProps(run) { const r = run && child(run, 'w:rPr'); return r ? clone(r) : null; }

// A run holding text, with line breaks and tabs turned into Word's own.
function wordRun(rPr, text) {
  const r = el('w:r', [], rPr ? [clone(rPr)] : []);
  const parts = String(text).split(/(\n|\t)/);
  for (const part of parts) {
    if (part === '\n') r.c.push(el('w:br'));
    else if (part === '\t') r.c.push(el('w:tab'));
    else if (part) r.c.push(el('w:t', [['xml:space', 'preserve']], [part]));
  }
  return r;
}

function removeNode(parent, node) { const i = parent.c.indexOf(node); if (i >= 0) parent.c.splice(i, 1); }

function contextSnippet(text, start, end) {
  const clean = (x) => x.replace(/\u0002/g, ' ');
  let before = clean(text.slice(Math.max(0, start - 60), start));
  if (start > 60) before = '…' + before.replace(/^\S*\s/, '');
  let after = clean(text.slice(end, end + 60));
  if (end + 60 < text.length) after = after.replace(/\s\S*$/, '') + '…';
  return { before, after };
}

// Text segments (w:t) of a paragraph with the offsets used to map a typed
// placeholder back onto the runs it spans.
function textSegments(tokens) {
  const segs = [];
  let text = '';
  for (const t of tokens) {
    if (t.kind !== 'run') continue;
    for (const c of t.node.c) {
      if (isEl(c, 'w:t')) { const s = textOf(c); segs.push({ node: c, run: t.node, start: text.length, text: s }); text += s; }
      else if (isEl(c, 'w:tab') || isEl(c, 'w:br') || isEl(c, 'w:cr') || isEl(c, 'w:fldChar') || isEl(c, 'w:instrText') || isEl(c, 'w:drawing')) text += '\u0002';
    }
  }
  return { segs, text };
}

// Put a value where a placeholder was, however many runs it was spread over.
// The value takes the look of the run the placeholder started in.
function replaceAcross(segs, start, end, value, set) {
  const first = segs.findIndex((s) => start >= s.start && start < s.start + s.text.length);
  if (first < 0) return -1;
  let last = first;
  while (last + 1 < segs.length && segs[last + 1].start < end) last++;
  for (let k = last; k >= first; k--) {
    const seg = segs[k];
    const before = seg.text.slice(0, Math.max(0, start - seg.start)), after = seg.text.slice(Math.min(seg.text.length, end - seg.start));
    seg.text = k === first ? before + value + after : after;
    set(seg, seg.text);
  }
  return first;
}

function setSegText(seg, value) {
  seg.node.c = value ? [value] : [];
  if (/^\s|\s$|  /.test(value)) setAttr(seg.node, 'xml:space', 'preserve');
}

// Turn newlines written into a w:t into Word line breaks.
function splitBreaks(run) {
  const out = [];
  for (const c of run.c) {
    if (isEl(c, 'w:t') && textOf(c).includes('\n')) {
      textOf(c).split('\n').forEach((piece, i) => {
        if (i) out.push(el('w:br'));
        if (piece) out.push(el('w:t', [['xml:space', 'preserve']], [piece]));
      });
    } else out.push(c);
  }
  run.c = out;
}

function hasVisibleContent(node) {
  return findAll(node, 'w:drawing').length || findAll(node, 'w:pict').length || findAll(node, 'w:object').length ||
    findAll(node, 'w:footnoteReference').length || findAll(node, 'w:endnoteReference').length;
}

// A table row (or a line on its own) holding {{each}} is repeated for every
// row the person has in the list, then filled from that row.
function expandEach(root, ctx) {
  const rows = ctx.rows && ctx.rows();
  if (!rows) return;
  (function walk(node) {
    if (!node.c) return;
    for (let i = 0; i < node.c.length; i++) {
      const x = node.c[i];
      if (!isEl(x)) continue;
      const isRow = x.n === 'w:tr' && !findAll(x, 'w:tbl').length;
      if ((isRow || x.n === 'w:p') && EACH.test(findAll(x, 'w:t').map(textOf).join(''))) {
        const copies = rows.map((row) => {
          const holder = el('#document', [], [clone(x)]);
          const drops = [];
          processPart(holder, Object.assign({}, ctx, { rows: null, value: (ref) => ctx.value(ref, row), dropParagraph: (p) => drops.push(p) }));
          dropParagraphs(holder, drops.filter((p) => p !== holder.c[0]));
          return holder.c[0];
        });
        node.c.splice(i, 1, ...copies);
        i += copies.length - 1;
      } else walk(x);
    }
  })(root);
}

// Fill (or, with ctx.scan, just find) every field in one XML part.
function processPart(root, ctx) {
  if (!ctx.scan) expandEach(root, ctx);
  // content controls named after a column
  for (const sdt of findAll(root, 'w:sdt')) {
    const pr = child(sdt, 'w:sdtPr');
    const tag = attr(child(pr, 'w:tag'), 'w:val') || attr(child(pr, 'w:alias'), 'w:val');
    if (!tag || !ctx.isKnown(tag)) continue;
    const ref = { name: tag, key: fieldKey(tag), format: '', fallback: '', syntax: 'control' };
    if (ctx.scan) { ctx.found(ref, { before: '', after: '' }); continue; }
    const r = ctx.value(ref);
    const content = child(sdt, 'w:sdtContent');
    if (!content) continue;
    // linked to a document property, it would change back when the file opens;
    // and the grey of "click to enter text" is not for the finished letter
    const wasPrompt = children(pr, 'w:showingPlcHdr').length > 0;
    pr.c = pr.c.filter((x) => !isEl(x, 'w:showingPlcHdr') && !isEl(x, 'w:dataBinding') && !isEl(x, 'w15:dataBinding'));
    const paras = findAll(content, 'w:p');
    const holder = paras.length ? paras[0] : content;
    const runs = findAll(holder, 'w:r');
    let rPr = runProps(runs[0]);
    if (rPr && wasPrompt) rPr.c = rPr.c.filter((x) => !isEl(x, 'w:rStyle') && !isEl(x, 'w:color'));
    for (const run of runs) for (const parent of [holder].concat(findAll(holder, 'w:hyperlink'))) removeNode(parent, run);
    holder.c.push(wordRun(rPr, r.text));
    dropParagraphs(content, paras.slice(1));
  }
  const paragraphs = findAll(root, 'w:p');
  for (const p of paragraphs) {
    let tokens = inlineTokens(p);
    let fieldCount = 0, emptyCount = 0;
    const { fields, open } = paragraphFields(tokens);
    if (open) ctx.note('a Word field (such as IF) runs over more than one paragraph, which this page cannot follow. Everyone gets the wording that was showing when the letter was saved. Put the field on one paragraph, or use line breaks inside it.');
    // Word fields, last first so earlier positions stay valid
    let display = null;
    if (ctx.scan && fields.length) display = displayText(tokens, fields);
    const results = fields.map((f, fi) => {
      const d = describeInstr(f.parts.map((x) => (typeof x === 'string' ? x : '')).join(''));
      if (ctx.scan) {
        const pos = display.spans[fi];
        ctx.scanField(f, d, contextSnippet(display.text, pos[0], pos[1]));
        return null;
      }
      if (KEEP_FIELDS.test(d.type)) return null;
      return evaluateComplex(f, ctx);
    });
    if (!ctx.scan) {
      for (let k = fields.length - 1; k >= 0; k--) {
        const f = fields[k], r = results[k];
        if (!r) continue;
        if (!r.next && !r.dateField) { fieldCount++; if (r.empty) emptyCount++; }
        const startTok = tokens[f.start];
        const rPr = runProps(f.resultRuns[0]) || (startTok.kind === 'run' ? runProps(startTok.node) : runProps(child(startTok.node, 'w:r')));
        const newRun = wordRun(rPr, r.text);
        const parent = startTok.parent;
        const at = parent.c.indexOf(startTok.node);
        for (let i = f.end; i >= f.start; i--) removeNode(tokens[i].parent, tokens[i].node);
        if (r.text) parent.c.splice(Math.min(at, parent.c.length), 0, newRun);
      }
      tokens = inlineTokens(p);
    }
    // typed placeholders, outside any Word field that is still there
    const skip = new Set();
    for (const f of paragraphFields(tokens).fields) for (let i = f.start; i <= f.end; i++) skip.add(tokens[i].node);
    if (open) {
      let inside = false;
      for (const t of tokens) {
        if (t.kind === 'run' && t.node.c.some((c) => isEl(c, 'w:fldChar') && attr(c, 'w:fldCharType') === 'begin')) inside = true;
        if (inside) skip.add(t.node);
      }
    }
    const { segs, text } = textSegments(tokens.filter((t) => !skip.has(t.node)));
    const matches = [];
    let m;
    TYPED_FIELD.lastIndex = 0;
    while ((m = TYPED_FIELD.exec(text))) {
      const syntax = m[1] !== undefined ? 'braces' : m[2] !== undefined ? 'guillemets' : m[3] !== undefined ? 'angle' : 'square';
      const ref = parseTypedField(m[1] || m[2] || m[3] || m[4], syntax);
      if (syntax === 'square' && !ctx.isKnown(ref.name)) continue;
      if (/^(next record|nextrecord)$/i.test(ref.name)) continue;
      matches.push({ start: m.index, end: m.index + m[0].length, ref, snippet: contextSnippet(text, m.index, m.index + m[0].length) });
    }
    if (ctx.scan) {
      for (const x of matches) ctx.found(x.ref, x.snippet);
      continue;
    }
    for (let k = matches.length - 1; k >= 0; k--) {
      const x = matches[k];
      const r = ctx.value(x.ref);
      fieldCount++;
      if (r.empty) emptyCount++;
      const first = replaceAcross(segs, x.start, x.end, r.text, setSegText);
      if (first < 0) continue;
      if (r.text.includes('\n')) splitBreaks(segs[first].run);
    }
    // spaces left either side of an empty field
    if (emptyCount) tidyGaps(inlineTokens(p));
    // a line made only of fields that all came out empty is left out,
    // the way Word leaves blank address lines out
    if (fieldCount && emptyCount === fieldCount) {
      const rest = inlineTokens(p).filter((t) => t.kind === 'run').map((t) => runText(t.node)).join('');
      if (!rest.replace(/[\s,;:\-–·|/]+/g, '') && !hasVisibleContent(p) && !findAll(p, 'w:sectPr').length) ctx.dropParagraph(p);
    }
  }
}

function tidyGaps(tokens) {
  const segs = textSegments(tokens).segs.filter((x) => x.text !== '');
  let prevSpace = true;
  segs.forEach((seg, k) => {
    let t = seg.text.replace(/ {2,}/g, ' ');
    if (prevSpace) t = t.replace(/^ +/, '');
    if (k === segs.length - 1) t = t.replace(/ +$/, '');
    if (t !== seg.text) setSegText(seg, t);
    if (t) prevSpace = / $/.test(t);
  });
}

function dropParagraphs(root, list) {
  if (!list.length) return;
  const set = new Set(list);
  (function walk(node) {
    if (!node.c) return;
    const paras = node.c.filter((x) => isEl(x, 'w:p'));
    node.c = node.c.filter((x) => {
      if (!set.has(x)) return true;
      // a table cell or text box must keep one paragraph
      const remaining = paras.filter((p) => !set.has(p));
      if (!remaining.length && ['w:tc', 'w:txbxContent', 'w:sdtContent', 'w:footnote', 'w:endnote', 'w:hdr', 'w:ftr', 'w:comment'].includes(node.n)) {
        if (paras[paras.length - 1] === x) { x.c = x.c.filter((y) => isEl(y, 'w:pPr')); return true; }
      }
      return false;
    });
    for (const x of node.c) if (isEl(x)) walk(x);
  })(root);
}

// ---------------------------------------------------------------- reading a template

const DOC_REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships';

function partRels(parts, partPath) {
  const dir = partPath.replace(/[^/]*$/, '');
  const relsPath = dir + '_rels/' + partPath.slice(dir.length) + '.rels';
  const xml = parts[relsPath];
  const out = [];
  if (!xml) return { path: relsPath, list: out };
  for (const r of findAll(parseXml(xml), 'Relationship')) {
    const target = attr(r, 'Target') || '';
    const external = attr(r, 'TargetMode') === 'External';
    out.push({ id: attr(r, 'Id'), type: (attr(r, 'Type') || '').replace(/^.*\//, ''), target, full: external ? target : resolvePath(dir, target), external });
  }
  return { path: relsPath, list: out };
}
function resolvePath(dir, target) {
  if (target.startsWith('/')) return target.slice(1);
  const parts = (dir + target).split('/');
  const out = [];
  for (const p of parts) { if (p === '..') out.pop(); else if (p !== '.') out.push(p); }
  return out.join('/');
}

// Read a file with tracked changes the way it would be with all of them accepted.
function acceptChanges(node) {
  if (!node.c) return;
  const out = [];
  for (const x of node.c) {
    if (isEl(x) && /^w:(del|moveFrom|moveFromRangeStart|moveFromRangeEnd|moveToRangeStart|moveToRangeEnd|[a-zA-Z]+Change)$/.test(x.n)) continue;
    // a paragraph or table row deleted as a whole goes, mark and all
    const rowGone = isEl(x, 'w:tr') && child(child(x, 'w:trPr'), 'w:del');
    const paraGone = isEl(x, 'w:p') && child(child(child(x, 'w:pPr'), 'w:rPr'), 'w:del');
    acceptChanges(x);
    if (rowGone || (paraGone && !findAll(x, 'w:r').length)) continue;
    if (isEl(x) && (x.n === 'w:ins' || x.n === 'w:moveTo')) out.push(...x.c); else out.push(x);
  }
  node.c = out;
}

// After a cut-short download: drop links to parts that did not survive and
// rebuild the package files Word cannot open without.
function repairPackage(parts, binary, mainPath) {
  const lost = [];
  const exists = (p) => parts[p] !== undefined || binary[p] !== undefined;
  if (!parts['[Content_Types].xml']) {
    parts['[Content_Types].xml'] = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/><Default Extension="jpeg" ContentType="image/jpeg"/><Override PartName="/' + mainPath + '" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>';
  }
  if (!parts['_rels/.rels']) {
    parts['_rels/.rels'] = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="' + mainPath + '"/></Relationships>';
  }
  const dropped = [];
  for (const relPath of Object.keys(parts).filter((p) => p.endsWith('.rels'))) {
    const source = relPath.replace(/_rels\/([^/]*)\.rels$/, '$1');
    const dir = source.replace(/[^/]*$/, '');
    const root = parseXml(parts[relPath]);
    const rs = findAll(root, 'Relationships')[0];
    if (!rs) continue;
    rs.c = rs.c.filter((x) => {
      if (!isEl(x, 'Relationship') || attr(x, 'TargetMode') === 'External') return true;
      const full = resolvePath(relPath === '_rels/.rels' ? '' : dir, attr(x, 'Target') || '');
      if (exists(full)) return true;
      dropped.push({ id: attr(x, 'Id'), source, type: (attr(x, 'Type') || '').replace(/^.*\//, ''), full });
      return false;
    });
    parts[relPath] = serializeXml(root);
  }
  const names = { header: 'header', footer: 'footer', styles: 'styles', numbering: 'numbering (lists)', image: 'pictures', footnotes: 'footnotes', endnotes: 'endnotes', fontTable: 'font list', theme: 'theme', settings: 'settings' };
  for (const d of dropped) { const n = names[d.type]; if (n && !lost.includes(n) && d.type !== 'core-properties' && d.type !== 'extended-properties') lost.push(n); }
  if (dropped.length && parts[mainPath]) {
    const ids = new Set(dropped.filter((d) => d.source === mainPath).map((d) => d.id));
    const root = parseXml(parts[mainPath]);
    (function walk(node) {
      if (!node.c) return;
      node.c = node.c.filter((x) => !(isEl(x) && (x.n === 'w:headerReference' || x.n === 'w:footerReference') && ids.has(attr(x, 'r:id'))));
      for (const x of node.c) if (isEl(x)) walk(x);
    })(root);
    for (const b of findAll(root, 'a:blip')) if (ids.has(attr(b, 'r:embed'))) removeAttr(b, 'r:embed');
    parts[mainPath] = serializeXml(root);
  }
  const ct = parseXml(parts['[Content_Types].xml']);
  const types = findAll(ct, 'Types')[0];
  if (types) types.c = types.c.filter((x) => !(isEl(x, 'Override') && !exists((attr(x, 'PartName') || '').replace(/^\//, ''))));
  parts['[Content_Types].xml'] = serializeXml(ct);
  return lost;
}

function readDocxTemplate(name, bytes) {
  let zip;
  try { zip = readZip(bytes); } catch (e) {
    if (e.code === 'encrypted') throw userError(`${name} is password-protected. Open it in Word, remove the password (File, Info, Protect Document) and save a copy.`);
    throw userError(`${name} could not be opened as a Word file (${e.message}).`);
  }
  const notes = [];
  const parts = {};
  const binary = {};
  for (const e of zip.entries) {
    if (/\.(xml|rels)$/i.test(e.name)) parts[e.name] = fromUtf8(e.data);
    else binary[e.name] = e.data;
  }
  const rootRels = parts['_rels/.rels'] ? findAll(parseXml(parts['_rels/.rels']), 'Relationship') : [];
  const officeRel = rootRels.find((r) => /officeDocument$/.test(attr(r, 'Type') || ''));
  const mainPath = officeRel ? resolvePath('', attr(officeRel, 'Target')) : 'word/document.xml';
  if (!parts[mainPath]) {
    if (zip.damaged) throw userError(`${name} is cut short or damaged: the letter itself is missing from it. If it came from a download or an email, save it again from there.`);
    if (zipGet(zip, 'xl/workbook.xml')) throw userError(`${name} is an Excel workbook, so it goes in as the list rather than the letter.`);
    if (zipGet(zip, 'ppt/presentation.xml')) throw userError(`${name} is a PowerPoint file. Bring it in with its .pptx ending.`);
    throw userError(`${name} is not a Word document this page can read.`);
  }
  if (zip.damaged) {
    const lost = repairPackage(parts, binary, mainPath);
    notes.push(`${name} is cut short or damaged. The letter itself survived and was used` + (lost.length ? `, but its ${lost.length > 1 ? lost.slice(0, -1).join(', ') + ' and ' + lost[lost.length - 1] : lost[0]} ${lost.length === 1 ? 'was' : 'were'} lost` : '') + '. Check the result carefully, or save the file again from where it came from.');
  }
  if (/\.dotx$/i.test(name) || /template\.main\+xml/.test(parts['[Content_Types].xml'] || '')) notes.push('This is a Word template (.dotx); the letters are saved as ordinary Word documents.');
  if (/macroEnabled/.test(parts['[Content_Types].xml'] || '')) notes.push('The macros in this file are not copied into the letters.');
  const rels = partRels(parts, mainPath);
  const related = rels.list.filter((r) => ['header', 'footer', 'footnotes', 'endnotes'].includes(r.type) && parts[r.full]).map((r) => r.full);
  const tpl = { kind: 'docx', name, parts, binary, mainPath, related, notes, settingsPath: (rels.list.find((r) => r.type === 'settings') || {}).full };
  if (tpl.settingsPath && /<w:mailMerge/.test(parts[tpl.settingsPath] || '')) {
    const ds = /Data Source=([^;"]+)/.exec(parts[tpl.settingsPath]);
    notes.push(`Word had this letter linked to ${ds ? ds[1].replace(/&amp;/g, '&') : 'a data source'}; that link is taken out of the letters so Word does not ask for it when they open.`);
  }
  let tracked = false;
  for (const path of [mainPath].concat(related)) {
    if (!/<w:(ins|del|moveFrom|moveTo|rPrChange|pPrChange)[ >]/.test(parts[path])) continue;
    tracked = true;
    const root = parseXml(parts[path]);
    acceptChanges(root);
    parts[path] = serializeXml(root);
  }
  if (tracked) notes.push('The tracked changes in this file are accepted in the letters, so deleted words and reviewers’ names do not go out with them.');
  if (findAll(parseXml(parts[mainPath]), 'w:commentReference').length) notes.push('The comments in this file are taken out of the letters.');
  tpl.fields = scanFields(tpl);
  return tpl;
}

// Gathers the fields a template uses, once each, with where they are, what is
// around them and whether every use has its own fallback wording.
function fieldCollector(tpl) {
  const byKey = Object.create(null);
  tpl.hasEach = false;
  const add = (ref, snippet, part, extra) => {
    if (!ref.key) return;
    if (ref.key === 'each') { tpl.hasEach = true; return; }
    if (!byKey[ref.key]) { byKey[ref.key] = { name: ref.name, key: ref.key, count: 0, syntaxes: [], snippets: [], parts: [], formats: [], bare: false }; add.list.push(byKey[ref.key]); }
    const f = byKey[ref.key];
    f.count++;
    if (!ref.fallback) f.bare = true;
    if (!f.syntaxes.includes(ref.syntax)) f.syntaxes.push(ref.syntax);
    if (ref.format && !f.formats.includes(ref.format)) f.formats.push(ref.format);
    if (snippet && f.snippets.length < 3) f.snippets.push(snippet);
    if (!f.parts.includes(part)) f.parts.push(part);
    if (extra) Object.assign(f, extra);
    // used in the wording itself, not only in an address block or an IF test
    if (!extra) f.plain = true;
  };
  add.list = [];
  return add;
}

// List the fields a template uses, where, and what is around them.
function scanFields(tpl) {
  let hasNext = false, hasIf = false;
  const add = fieldCollector(tpl);
  tpl.warnings = [];
  for (const path of [tpl.mainPath].concat(tpl.related)) {
    const root = parseXml(tpl.parts[path]);
    const label = /header/.test(path) ? 'header' : /footer/.test(path) ? 'footer' : /footnotes|endnotes/.test(path) ? 'notes' : 'body';
    processPart(root, {
      scan: true,
      isKnown: (n) => (tpl.knownColumns ? tpl.knownColumns.some((c) => matchScore(n, c) >= 0.6) || !!virtualKind(fieldKey(n)) : false),
      found: (ref, snippet) => add(ref, snippet, label),
      note: (m) => { if (!tpl.warnings.includes(m)) tpl.warnings.push(m); },
      dropParagraph: () => {},
      scanField: function walk(f, d, snippet) {
        if (d.type === 'MERGEFIELD') {
          const name = d.args.map((a) => a.text).join(' ').trim();
          add({ name, key: fieldKey(name), format: d.sw['@'] || d.sw['#'] || '', syntax: 'mergefield' }, snippet, label);
        } else if (d.type === 'NEXT' || d.type === 'NEXTIF') hasNext = true;
        else if (d.type === 'ADDRESSBLOCK') {
          for (const n of addressFieldsOf(d.sw.f || DEFAULT_ADDRESS)) add({ name: n, key: fieldKey(n), syntax: 'address' }, null, label, { group: 'Address block' });
        } else if (d.type === 'GREETINGLINE') {
          for (const n of addressFieldsOf(d.sw.f || DEFAULT_GREETING)) add({ name: n, key: fieldKey(n), syntax: 'greeting' }, null, label, { group: 'Greeting line' });
        } else if (d.type === 'IF') hasIf = true;
        for (const part of f.parts) if (typeof part !== 'string') {
          const inner = describeInstr(part.field.parts.map((x) => (typeof x === 'string' ? x : '')).join(''));
          if (d.type === 'IF' && inner.type === 'MERGEFIELD') {
            // a field tested by IF is often blank on purpose
            const name = inner.args.map((a) => a.text).join(' ').trim();
            add({ name, key: fieldKey(name), format: '', syntax: 'mergefield' }, snippet, label, { conditional: true });
            continue;
          }
          walk(part.field, inner, snippet);
        }
      },
    });
  }
  tpl.hasNext = hasNext;
  tpl.hasIf = hasIf;
  return add.list;
}

// ---------------------------------------------------------------- filling a template

function cleanSettings(xml) {
  const root = parseXml(xml);
  const settings = findAll(root, 'w:settings')[0];
  if (settings) settings.c = settings.c.filter((x) => !isEl(x, 'w:mailMerge') && !isEl(x, 'w:attachedTemplate'));
  return serializeXml(root);
}

function stripComments(root) {
  (function walk(node) {
    if (!node.c) return;
    node.c = node.c.filter((x) => !(isEl(x, 'w:commentRangeStart') || isEl(x, 'w:commentRangeEnd') ||
      (isEl(x, 'w:r') && child(x, 'w:commentReference'))));
    for (const x of node.c) if (isEl(x)) walk(x);
  })(root);
}

// The files that make up a Word document after one person's fields are filled.
function mergeDocxParts(tpl, ctx) {
  const out = Object.assign({}, tpl.parts);
  const drops = [];
  const pctx = Object.assign({}, ctx, { dropParagraph: (p) => drops.push(p) });
  for (const path of [tpl.mainPath].concat(tpl.related)) {
    const root = parseXml(tpl.parts[path]);
    drops.length = 0;
    processPart(root, pctx);
    dropParagraphs(root, drops.slice());
    stripComments(root);
    out[path] = serializeXml(root);
  }
  finishPackage(out, tpl);
  return out;
}

// Remove what should not travel with each letter: the data source link and the comments.
function finishPackage(out, tpl) {
  if (tpl.settingsPath && out[tpl.settingsPath]) out[tpl.settingsPath] = cleanSettings(out[tpl.settingsPath]);
  const srels = tpl.settingsPath && tpl.settingsPath.replace(/([^/]*)$/, '_rels/$1.rels');
  if (srels && out[srels]) {
    const root = parseXml(out[srels]);
    const rs = findAll(root, 'Relationships')[0];
    if (rs) rs.c = rs.c.filter((x) => !(isEl(x, 'Relationship') && /mailMergeSource|attachedTemplate|recipientData/.test(attr(x, 'Type') || '')));
    out[srels] = serializeXml(root);
  }
  const rels = partRels(out, tpl.mainPath);
  const commentRels = rels.list.filter((r) => /comments|commentsExtended|commentsIds|commentsExtensible|people/.test(r.type));
  if (commentRels.length && out[rels.path]) {
    const root = parseXml(out[rels.path]);
    const rs = findAll(root, 'Relationships')[0];
    rs.c = rs.c.filter((x) => !(isEl(x, 'Relationship') && commentRels.some((c) => c.id === attr(x, 'Id'))));
    out[rels.path] = serializeXml(root);
    for (const c of commentRels) delete out[c.full];
    if (out['[Content_Types].xml']) {
      const ct = parseXml(out['[Content_Types].xml']);
      const types = findAll(ct, 'Types')[0];
      types.c = types.c.filter((x) => !(isEl(x, 'Override') && commentRels.some((c) => '/' + c.full === attr(x, 'PartName'))));
      out['[Content_Types].xml'] = serializeXml(ct);
    }
  }
}

function packDocx(tpl, parts) {
  const order = Object.keys(parts).sort((a, b) => (a === '[Content_Types].xml' ? -1 : b === '[Content_Types].xml' ? 1 : 0));
  const files = order.map((n) => ({ name: n, data: utf8(parts[n]) }));
  for (const n of Object.keys(tpl.binary)) files.push({ name: n, data: tpl.binary[n], stored: /\.(png|jpe?g|gif|emf|wmf|bin)$/i.test(n) });
  return writeZip(files);
}

function mergeDocx(tpl, ctx) { return packDocx(tpl, mergeDocxParts(tpl, ctx)); }

function startOnNewPage(sect) {
  sect.c = sect.c.filter((x) => !isEl(x, 'w:type'));
  let at = 0;
  sect.c.forEach((x, i) => { if (isEl(x) && ['w:headerReference', 'w:footerReference', 'w:footnotePr', 'w:endnotePr'].includes(x.n)) at = i + 1; });
  sect.c.splice(at, 0, el('w:type', [['w:val', 'nextPage']]));
}

// Numbered lists start again at 1 in every letter: each letter after the
// first uses its own copy of the list.
function listNumbering(root) {
  const holder = findAll(root, 'w:numbering')[0];
  const nums = children(holder, 'w:num');
  let next = Math.max(0, ...nums.map((n) => +attr(n, 'w:numId'))) + 1;
  return {
    root,
    restart(blocks) {
      const map = Object.create(null);
      for (const ref of findAll({ c: blocks }, 'w:numId')) {
        const id = attr(ref, 'w:val');
        const num = nums.find((n) => attr(n, 'w:numId') === id);
        if (!num) continue;
        if (!map[id]) {
          map[id] = String(next++);
          const levels = Array.from({ length: 9 }, (x, i) => el('w:lvlOverride', [['w:ilvl', String(i)]], [el('w:startOverride', [['w:val', startOf(holder, num, i)]])]));
          const after = holder.c.lastIndexOf(children(holder, 'w:num').pop());
          holder.c.splice(after + 1, 0, el('w:num', [['w:numId', map[id]]], [clone(child(num, 'w:abstractNumId'))].concat(levels)));
        }
        setAttr(ref, 'w:val', map[id]);
      }
    },
  };
}
function startOf(holder, num, level) {
  const own = children(num, 'w:lvlOverride').find((o) => attr(o, 'w:ilvl') === String(level));
  if (own && child(own, 'w:startOverride')) return attr(child(own, 'w:startOverride'), 'w:val');
  const abs = children(holder, 'w:abstractNum').find((a) => attr(a, 'w:abstractNumId') === attr(child(num, 'w:abstractNumId'), 'w:val'));
  const lvl = abs && children(abs, 'w:lvl').find((l) => attr(l, 'w:ilvl') === String(level));
  return attr(child(lvl, 'w:start'), 'w:val') || '1';
}

// One Word file with everyone's letters, each starting on a new page. If the
// header or footer has fields, each letter gets its own copy of them.
function combineDocx(tpl, contexts, opts) {
  opts = opts || {};
  const parts = Object.assign({}, tpl.parts);
  const mainRoot = parseXml(tpl.parts[tpl.mainPath]);
  const body = findAll(mainRoot, 'w:body')[0];
  const finalSect = body.c.filter((x) => isEl(x, 'w:sectPr')).pop();
  const rels = partRels(tpl.parts, tpl.mainPath);
  const hfWithFields = rels.list.filter((r) => (r.type === 'header' || r.type === 'footer') && parts[r.full] &&
    tpl.fields.some((f) => f.parts.includes(r.type)));
  const relRoot = parseXml(tpl.parts[rels.path] || '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>');
  const relList = findAll(relRoot, 'Relationships')[0];
  const ctRoot = parseXml(tpl.parts['[Content_Types].xml']);
  const ctTypes = findAll(ctRoot, 'Types')[0];
  const notesParts = {};
  for (const r of rels.list) if ((r.type === 'footnotes' || r.type === 'endnotes') && parts[r.full]) notesParts[r.type] = { path: r.full, root: parseXml(parts[r.full]), next: 1000 };
  // the template's own notes are replaced by each letter's filled copies
  for (const [type, noteTag] of [['footnotes', 'w:footnote'], ['endnotes', 'w:endnote']]) {
    const np = notesParts[type];
    if (!np) continue;
    const holder = findAll(np.root, type === 'footnotes' ? 'w:footnotes' : 'w:endnotes')[0];
    if (holder) holder.c = holder.c.filter((n) => !(isEl(n, noteTag) && !/separator|continuation/i.test(attr(n, 'w:type') || '')));
  }
  const numRel = rels.list.find((r) => r.type === 'numbering' && parts[r.full]);
  const numbering = numRel ? listNumbering(parseXml(parts[numRel.full])) : null;
  const newBody = [];
  let docPrId = 1, bookmarkBase = 0;
  const drops = [];
  contexts.forEach((ctx, idx) => {
    const root = parseXml(tpl.parts[tpl.mainPath]);
    drops.length = 0;
    const pctx = Object.assign({}, ctx, { dropParagraph: (p) => drops.push(p) });
    processPart(root, pctx);
    dropParagraphs(root, drops.slice());
    stripComments(root);
    const b = findAll(root, 'w:body')[0];
    const blocks = b.c.filter((x) => !(isEl(x, 'w:sectPr')));
    // ids that must stay unique across the combined document
    for (const d of findAll({ c: blocks }, 'wp:docPr')) setAttr(d, 'id', String(docPrId++));
    for (const tag of ['w:bookmarkStart', 'w:bookmarkEnd']) for (const bm of findAll({ c: blocks }, tag)) setAttr(bm, 'w:id', String(+attr(bm, 'w:id') + bookmarkBase));
    bookmarkBase += 10000;
    for (const node of findAll({ c: blocks }, 'w:p').concat(findAll({ c: blocks }, 'w:tr'))) { removeAttr(node, 'w14:paraId'); removeAttr(node, 'w14:textId'); }
    // footnotes and endnotes: give each letter its own filled copy
    for (const [type, refTag, noteTag] of [['footnotes', 'w:footnoteReference', 'w:footnote'], ['endnotes', 'w:endnoteReference', 'w:endnote']]) {
      const np = notesParts[type];
      if (!np) continue;
      const tplNotes = findAll(parseXml(tpl.parts[np.path]), noteTag);
      const holder = findAll(np.root, type === 'footnotes' ? 'w:footnotes' : 'w:endnotes')[0];
      for (const ref of findAll({ c: blocks }, refTag)) {
        const orig = tplNotes.find((n) => attr(n, 'w:id') === attr(ref, 'w:id'));
        if (!orig) continue;
        const copy = clone(orig);
        const nd = [];
        processPart(copy, Object.assign({}, ctx, { dropParagraph: (p) => nd.push(p) }));
        const id = String(np.next++);
        setAttr(copy, 'w:id', id);
        setAttr(ref, 'w:id', id);
        holder.c.push(copy);
      }
    }
    // headers and footers with fields: a filled copy for this letter
    const idMap = {};
    for (const r of hfWithFields) {
      const hroot = parseXml(tpl.parts[r.full]);
      const hd = [];
      processPart(hroot, Object.assign({}, ctx, { dropParagraph: (p) => hd.push(p) }));
      dropParagraphs(hroot, hd);
      const newPath = r.full.replace(/\.xml$/, `-${idx + 1}.xml`);
      parts[newPath] = serializeXml(hroot);
      const hrels = partRels(tpl.parts, r.full);
      if (tpl.parts[hrels.path]) parts[hrels.path.replace(/\.xml\.rels$/, `-${idx + 1}.xml.rels`)] = tpl.parts[hrels.path];
      const newId = `rIdYnh${r.type[0]}${idx + 1}x${r.id}`;
      idMap[r.id] = newId;
      relList.c.push(el('Relationship', [['Id', newId], ['Type', `${DOC_REL}/${r.type}`], ['Target', newPath.replace(/^word\//, '')]]));
      ctTypes.c.push(el('Override', [['PartName', '/' + newPath], ['ContentType', `application/vnd.openxmlformats-officedocument.wordprocessingml.${r.type}+xml`]]));
    }
    const remapSect = (sect) => {
      for (const ref of children(sect, 'w:headerReference').concat(children(sect, 'w:footerReference'))) {
        const id = attr(ref, 'r:id');
        if (idMap[id]) setAttr(ref, 'r:id', idMap[id]);
      }
    };
    for (const s of findAll({ c: blocks }, 'w:sectPr')) remapSect(s);
    newBody.push(...blocks);
    const sect = clone(finalSect || el('w:sectPr'));
    remapSect(sect);
    // a section's type says how it starts, so it is each letter's first
    // section that has to begin on a new page
    if (idx) startOnNewPage(findAll({ c: blocks }, 'w:sectPr')[0] || sect);
    if (numbering && idx) numbering.restart(blocks);
    if (idx < contexts.length - 1) {
      newBody.push(el('w:p', [], [el('w:pPr', [], [sect])]));
    } else newBody.push(sect);
  });
  if (!contexts.length && finalSect) newBody.push(clone(finalSect));
  body.c = newBody;
  stripComments(mainRoot);
  parts[tpl.mainPath] = serializeXml(mainRoot);
  if (tpl.parts[rels.path]) parts[rels.path] = serializeXml(relRoot);
  parts['[Content_Types].xml'] = serializeXml(ctRoot);
  if (numbering) parts[numRel.full] = serializeXml(numbering.root);
  for (const type of Object.keys(notesParts)) parts[notesParts[type].path] = serializeXml(notesParts[type].root);
  finishPackage(parts, tpl);
  return packDocx(tpl, parts);
}

// ---------------------------------------------------------------- reading text back

// The paragraphs of a Word file as plain text, body first, then headers,
// footers and notes, then any link address still holding a placeholder.
function docxParagraphs(bytes) {
  const zip = readZip(bytes);
  const out = [];
  const read = (re) => { for (const e of zip.entries) if (re.test(e.name)) out.push(...partText(fromUtf8(e.data))); };
  read(/^word\/document\.xml$/);
  read(/^word\/(header|footer|footnotes|endnotes)[^/]*\.xml$/);
  for (const e of zip.entries) if (/^word\/_rels\/.*\.rels$/.test(e.name)) {
    for (const r of findAll(parseXml(fromUtf8(e.data)), 'Relationship')) if (/%7B%7B|\{\{/i.test(attr(r, 'Target') || '')) out.push(attr(r, 'Target').replace(/%7B/gi, '{').replace(/%7D/gi, '}').replace(/%20/g, ' '));
  }
  return out;
}

function partText(xml) {
  const doc = parseXml(xml);
  return findAll(doc, 'w:p').map((p) => findAll(p, 'w:r').map(runText).join(''));
}
