/* ---------- Word documents (.docx) ---------- */

const PARA_TAGS = new Set(['w:p', 'a:p']);
const TEXT_TAGS = { 'w:t': 't', 'a:t': 't', 'w:delText': 'del', 'w:instrText': 'instr', 'c:v': 't' };
const BODY_PART = /^word\/(document|header\d*|footer\d*|footnotes|endnotes|comments|glossary\/document)\.xml$/;
const CHART_PART = /^word\/(charts\/chart\d*|diagrams\/data\d*)\.xml$/;
const PROP_PARTS = ['docProps/core.xml', 'docProps/app.xml', 'docProps/custom.xml'];

function isOn(tag) {
  const v = attr(tag, 'w:val');
  return v == null || !/^(0|false|off|none)$/i.test(v);
}

// Read the paragraphs of one XML part, remembering for every piece of text
// which tag it came from and whether it is deleted, hidden, blacked out or white.
function docxParagraphs(toks) {
  const paras = [];
  const stack = [];
  let run = {}, inPPr = 0, inRPr = 0, delDepth = 0, textKind = null;
  toks.forEach((x, i) => {
    if (x.text) {
      if (!textKind) return;
      const seg = { tok: i, text: decodeXml(x.t), kind: textKind, del: delDepth > 0 || textKind === 'del', hidden: !!run.hidden, black: !!run.black, white: !!run.white };
      if (stack.length) stack[stack.length - 1].segs.push(seg); else paras.push({ segs: [seg], solo: true });
      return;
    }
    const tag = x.tag;
    if (PARA_TAGS.has(tag)) {
      if (x.self) return;
      if (x.close) { if (stack.length) paras.push(stack.pop()); } else stack.push({ segs: [] });
      return;
    }
    if (tag === 'w:r' && !x.close && !x.self) { run = {}; return; }
    if (tag === 'w:pPr' && !x.self) { inPPr += x.close ? -1 : 1; return; }
    if (tag === 'w:rPr' && !x.self && !inPPr) { inRPr += x.close ? -1 : 1; return; }
    if (inRPr > 0 && !inPPr && !x.close) {
      if (tag === 'w:vanish' || tag === 'w:specVanish') { if (isOn(x.t)) run.hidden = true; }
      else if (tag === 'w:highlight') { if (/^(black|darkGray|darkBlue)$/i.test(attr(x.t, 'w:val') || '')) run.black = true; }
      else if (tag === 'w:shd') { const f = (attr(x.t, 'w:fill') || '').toLowerCase(); if (/^(000000|0d0d0d|1a1a1a|black|202020|262626)$/.test(f)) run.black = true; }
      else if (tag === 'w:color') { if (/^(ffffff|fefefe|fdfdfd)$/i.test(attr(x.t, 'w:val') || '')) run.white = true; }
    }
    if ((tag === 'w:del' || tag === 'w:moveFrom') && !x.self) { delDepth += x.close ? -1 : 1; return; }
    if (TEXT_TAGS[tag]) { if (!x.self) textKind = x.close ? null : TEXT_TAGS[tag]; return; }
    if (!x.close && !inPPr && stack.length) {
      if (tag === 'w:tab') stack[stack.length - 1].segs.push({ tok: -1, text: '\t', kind: 'brk' });
      else if (tag === 'w:br' || tag === 'w:cr') stack[stack.length - 1].segs.push({ tok: -1, text: '\n', kind: 'brk' });
    }
  });
  while (stack.length) paras.push(stack.pop());
  return paras;
}

// The string a paragraph will read as once cleaning is done, with a map from
// each character back to the piece of text it came from.
function paraString(para, opts) {
  let text = '';
  const map = [];
  para.segs.forEach((s, si) => {
    if (s.kind === 'instr') return;
    if (s.kind !== 'brk') {
      if (opts.dropDeleted && s.del) return;
      if (opts.dropHidden && s.hidden) return;
    }
    for (let k = 0; k < s.text.length; k++) { text += s.text[k]; map.push(s.kind === 'brk' ? null : [si, k]); }
  });
  return { text, map };
}

function blockFor(find, rules) {
  if (rules && rules.style && rules.style.label) return '[' + ((KIND_BY_ID[find.kind] || {}).short || 'removed') + ']';
  return '\u2588'.repeat(6);
}

function mergeFinds(finds) {
  const s = finds.slice().sort((a, b) => a.start - b.start);
  const out = [];
  for (const f of s) {
    const last = out[out.length - 1];
    if (last && f.start <= last.end) { last.end = Math.max(last.end, f.end); last.parts.push(f); }
    else out.push({ start: f.start, end: f.end, kind: f.kind, parts: [f] });
  }
  return out;
}

// Replace each found stretch of a paragraph with one block, removing the
// characters from every run it spans (Word often splits a word across runs).
function applyToParagraph(toks, para, ps, finds, rules) {
  const edits = new Map();
  for (const f of mergeFinds(finds)) {
    const hits = [];
    for (let c = f.start; c < f.end; c++) if (ps.map[c]) hits.push(ps.map[c]);
    if (!hits.length) continue;
    const firstSeg = hits[0][0];
    const bySeg = new Map();
    for (const [si, k] of hits) { if (!bySeg.has(si)) bySeg.set(si, []); bySeg.get(si).push(k); }
    for (const [si, ks] of bySeg) {
      if (!edits.has(si)) edits.set(si, []);
      edits.get(si).push({ from: Math.min(...ks), to: Math.max(...ks) + 1, insert: si === firstSeg ? blockFor(f, rules) : '' });
    }
  }
  for (const [si, list] of edits) {
    const seg = para.segs[si];
    let t = seg.text;
    list.sort((a, b) => b.from - a.from).forEach(e => { t = t.slice(0, e.from) + e.insert + t.slice(e.to); });
    seg.text = t;
    toks[seg.tok] = { t: encodeXml(t), text: true };
    const open = toks[seg.tok - 1];
    if (open && !open.text && open.tag === 'w:t' && !/xml:space=/.test(open.t)) toks[seg.tok - 1] = { ...open, t: open.t.replace(/^<w:t/, '<w:t xml:space="preserve"') };
  }
  return edits.size;
}

const CHANGE_DROP = /^w:(del|moveFrom|rPrChange|pPrChange|sectPrChange|tblPrChange|tblGridChange|trPrChange|tcPrChange|numberingChange|moveFromRangeStart|moveFromRangeEnd|moveToRangeStart|moveToRangeEnd|customXmlDelRangeStart|customXmlDelRangeEnd|customXmlInsRangeStart|customXmlInsRangeEnd)$/;

function acceptChanges(toks) {
  let a = dropElements(toks, tag => CHANGE_DROP.test(tag));
  const b = unwrapElements(a.toks, tag => tag === 'w:ins' || tag === 'w:moveTo');
  return { toks: b.toks, removed: a.removed, kept: b.removed };
}

function dropCommentMarks(toks) {
  return dropElements(toks, tag => /^w:(commentRangeStart|commentRangeEnd|commentReference)$/.test(tag) || tag === 'w15:commentEx');
}

function dropHiddenRuns(toks) {
  const out = [];
  let removed = 0;
  for (let i = 0; i < toks.length; i++) {
    const x = toks[i];
    if (!x.text && x.tag === 'w:r' && !x.close && !x.self) {
      const end = elementEnd(toks, i);
      let hidden = false, inPr = false;
      for (let k = i + 1; k < end; k++) {
        const y = toks[k];
        if (y.text) continue;
        if (y.tag === 'w:rPr') { if (y.self) continue; inPr = !y.close; continue; }
        if (inPr && (y.tag === 'w:vanish' || y.tag === 'w:specVanish') && isOn(y.t)) { hidden = true; break; }
      }
      if (hidden) { removed++; i = end; continue; }
    }
    out.push(x);
  }
  return { toks: out, removed };
}

function stripRsids(xml) { return xml.replace(/\sw:rsid\w*="[^"]*"/g, ''); }

function rootOnly(xml) {
  const toks = xmlTokens(xml);
  const first = toks.findIndex(x => !x.text && !x.close && x.tag && !x.t.startsWith('<?'));
  if (first < 0) return xml;
  const prolog = toks.slice(0, first).map(x => x.t).join('');
  const open = toks[first];
  if (open.self) return xml;
  return prolog + open.t + '</' + open.tag + '>';
}

function textNodes(xml) {
  const out = [];
  const toks = xmlTokens(xml);
  toks.forEach((x, i) => { if (x.text && i > 0 && !toks[i - 1].text && !toks[i - 1].close && x.t.trim()) out.push(decodeXml(x.t)); });
  return out;
}

function propValues(xml) {
  const out = {};
  const toks = xmlTokens(xml);
  toks.forEach((x, i) => {
    if (x.text && i > 0) {
      const open = toks[i - 1];
      if (!open.text && !open.close && x.t.trim()) out[open.tag.replace(/^\w+:/, '')] = decodeXml(x.t).trim();
    }
  });
  return out;
}

function entryMap(entries) { const m = new Map(); entries.forEach(e => m.set(e.name, e)); return m; }

function partText(entry) { return fromUtf8(entry.data); }

// Everything a Word document carries besides its visible words.
function docxInventory(entries) {
  const m = entryMap(entries);
  const items = [];
  const add = (id, label, detail, risk, samples, count) => items.push({ id, label, detail, risk, samples: (samples || []).filter(Boolean).slice(0, 6), count: count == null ? 1 : count });
  const authors = new Set(), commenters = new Set();
  let ins = 0, del = 0, delText = [], comments = 0, commentText = [], hidden = [], black = [], white = [], alt = [], links = [];
  for (const e of entries) {
    if (!BODY_PART.test(e.name) && !CHART_PART.test(e.name)) continue;
    const xml = partText(e);
    const toks = xmlTokens(xml);
    toks.forEach(x => {
      if (x.text || x.close) return;
      if (x.tag === 'w:ins' && !x.self) { ins++; const a = attr(x.t, 'w:author'); if (a) authors.add(a); }
      if (x.tag === 'w:del' && !x.self) { del++; const a = attr(x.t, 'w:author'); if (a) authors.add(a); }
      if (x.tag === 'wp:docPr' || x.tag === 'pic:cNvPr') { const d = attr(x.t, 'descr') || attr(x.t, 'title'); if (d) alt.push(d); }
    });
    if (/comments\.xml$/.test(e.name)) {
      toks.forEach(x => { if (!x.text && !x.close && x.tag === 'w:comment') { comments++; const a = attr(x.t, 'w:author'); if (a) commenters.add(a); } });
      commentText.push(...docxParagraphs(toks).map(p => p.segs.filter(s => s.kind === 't').map(s => s.text).join('')).filter(Boolean));
      continue;
    }
    for (const p of docxParagraphs(toks)) {
      const d = p.segs.filter(s => s.del && s.kind !== 'brk').map(s => s.text).join('');
      if (d.trim()) delText.push(d.trim());
      const h = p.segs.filter(s => s.hidden && !s.del && s.kind === 't').map(s => s.text).join('');
      if (h.trim()) hidden.push(h.trim());
      const b = p.segs.filter(s => s.black && !s.del && !s.hidden && s.kind === 't').map(s => s.text).join('');
      if (b.replace(/[\u2588\s]+/g, '').replace(/^\[[^\]]*\]$/, '')) black.push(b.trim());
      const w = p.segs.filter(s => s.white && !s.black && !s.del && s.kind === 't').map(s => s.text).join('');
      if (w.trim()) white.push(w.trim());
    }
  }
  for (const e of entries) {
    if (!/^word\/_rels\/.*\.rels$/.test(e.name)) continue;
    xmlTokens(partText(e)).forEach(x => { if (!x.text && x.tag === 'Relationship' && /External/.test(attr(x.t, 'TargetMode') || '') && /hyperlink/.test(attr(x.t, 'Type') || '') && attr(x.t, 'Target') !== '#') links.push(attr(x.t, 'Target')); });
  }
  if (black.length) add('blackbox', 'Words blacked out with highlighting', 'Someone coloured these words black to hide them. The words are still in the file: anyone can copy them or change the colour back.', 'high', black, black.length);
  if (del || ins) add('changes', 'Tracked changes', (del ? del + ' deletion' + (del === 1 ? '' : 's') : '') + (del && ins ? ' and ' : '') + (ins ? ins + ' insertion' + (ins === 1 ? '' : 's') : '') + (authors.size ? ', by ' + [...authors].join(', ') : '') + '. Deleted words are still in the file and show again with one click.', delText.length ? 'high' : 'medium', delText, del + ins);
  if (comments) add('comments', 'Comments', comments + ' comment' + (comments === 1 ? '' : 's') + (commenters.size ? ', by ' + [...commenters].join(', ') : '') + '.', 'high', commentText, comments);
  if (hidden.length) add('hidden', 'Hidden text', 'Text formatted as hidden. Word does not show or print it, but it is in the file.', 'high', hidden, hidden.length);
  if (white.length) add('white', 'White text', 'Text coloured white, invisible on a white page but still in the file.', 'medium', white, white.length);
  const core = m.get('docProps/core.xml'), app = m.get('docProps/app.xml'), custom = m.get('docProps/custom.xml');
  const props = Object.assign({}, core ? propValues(partText(core)) : {}, app ? propValues(partText(app)) : {});
  const who = ['creator', 'lastModifiedBy', 'Company', 'Manager', 'title', 'subject', 'keywords', 'description', 'category', 'lastPrinted'].filter(k => props[k]).map(k => ({ creator: 'Author', lastModifiedBy: 'Last saved by', Company: 'Company', Manager: 'Manager', title: 'Title', subject: 'Subject', keywords: 'Keywords', description: 'Comments field', category: 'Category', lastPrinted: 'Last printed' }[k] + ': ' + props[k]));
  if (who.length) add('metadata', 'Document properties', 'Names and notes saved in File, Info, not on the page.', /creator|lastModifiedBy|Company/.test(Object.keys(props).join(' ')) ? 'medium' : 'low', who, who.length);
  if (props.Template && !/^Normal\.dot/i.test(props.Template)) add('template', 'Template name', 'The template this was made from: ' + props.Template + '.', 'low', [props.Template]);
  if (custom) { const v = textNodes(partText(custom)); if (v.length) add('custom', 'Custom properties', 'Extra fields saved by another program or a company template.', 'medium', v, v.length); }
  const settings = m.get('word/settings.xml');
  if (settings) {
    const sx = partText(settings);
    const rs = (sx.match(/<w:rsid\b/g) || []).length;
    if (rs) add('rsids', 'Editing session codes', rs + ' codes that record each editing session. They can link this file to others edited in the same sessions.', 'low', [], rs);
    if (/<w:docVar\b/.test(sx)) add('docvars', 'Document variables', 'Values stored by macros or add-ins.', 'medium', (sx.match(/w:name="[^"]*"/g) || []).map(s => s.slice(8, -1)));
    const srels = m.get('word/_rels/settings.xml.rels');
    if (srels && /attachedTemplate/.test(partText(srels))) {
      const t = /Target="([^"]*)"/.exec(partText(srels));
      add('templatepath', 'Template location', 'Where the template was on the computer that made this, often including a user name: ' + (t ? decodeXml(t[1]) : ''), 'medium', t ? [decodeXml(t[1])] : []);
    }
  }
  const people = m.get('word/people.xml');
  if (people) { const ps = (partText(people).match(/w15:author="[^"]*"/g) || []).map(s => decodeXml(s.slice(12, -1))); if (ps.length) add('people', 'List of authors', 'Everyone who made tracked changes or comments.', 'medium', ps, ps.length); }
  const thumb = entries.find(e => /^docProps\/thumbnail\./i.test(e.name));
  if (thumb) add('thumbnail', 'Preview picture', 'A small picture of the first page as it was when last saved. It can show words you have since removed.', 'medium', [thumb.name]);
  const emb = entries.filter(e => /^word\/embeddings\//.test(e.name));
  if (emb.length) add('embedded', 'Files inside the document', 'Spreadsheets or other files embedded in it (often behind a chart). They can hold far more than the chart shows. Nothing underneath cannot clean these: in Word, paste the chart as a picture instead.', 'high', emb.map(e => e.name.replace(/^word\/embeddings\//, '')), emb.length);
  if (links.length) add('links', 'Link addresses', 'Where links go. The address can contain names or email addresses even when the link text does not.', 'low', links, links.length);
  if (alt.length) add('alttext', 'Picture descriptions', 'Alternative text saved with pictures.', 'low', alt, alt.length);
  const media = entries.filter(e => /^word\/media\//.test(e.name));
  if (media.length) add('pictures', 'Pictures', media.length + ' picture' + (media.length === 1 ? '' : 's') + '. Words inside pictures cannot be found or removed here; cut the picture or redact it separately.', 'low', media.map(e => e.name.replace(/^word\/media\//, '')), media.length);
  return { items, props };
}

// Clean a body part the way sealing will (accept changes, drop comment marks
// and hidden text, as chosen) and read its paragraphs. Finding, the reading
// view and sealing all use this, so a find's place is the same in all three.
function docxPrepared(entries, rules) {
  const ex = (rules && rules.extras) || {};
  const parts = [];
  for (const e of entries) {
    const isBody = BODY_PART.test(e.name), isChart = CHART_PART.test(e.name);
    if (!isBody && !isChart) continue;
    if (/comments\.xml$/.test(e.name) && ex.comments) continue;
    let toks = xmlTokens(partText(e));
    const counts = { changes: 0, hidden: 0 };
    if (ex.changes) { const r = acceptChanges(toks); toks = r.toks; counts.changes = r.removed + r.kept; }
    if (ex.comments) toks = dropCommentMarks(toks).toks;
    if (ex.hidden) { const r = dropHiddenRuns(toks); toks = r.toks; counts.hidden = r.removed; }
    const paras = docxParagraphs(toks).map(p => ({ p, ps: paraString(p, { dropDeleted: !!ex.changes, dropHidden: !!ex.hidden }) }));
    const label = /document\.xml$/.test(e.name) ? 'Body' : e.name.replace(/^word\//, '').replace(/\.xml$/, '').replace(/(\d+)$/, ' $1').replace(/^./, c => c.toUpperCase());
    parts.push({ name: e.name, label, toks, paras, counts });
  }
  parts.sort((a, b) => (a.label === 'Body' ? 0 : 1) - (b.label === 'Body' ? 0 : 1));
  return parts;
}

// Finds in one paragraph: the finders' results plus any words someone tried
// to hide by colouring them black.
function docxParaFinds(p, ps, findOpts) {
  const finds = findAll(ps.text, findOpts);
  let s = -1;
  for (let c = 0; c <= ps.text.length; c++) {
    const m = c < ps.text.length ? ps.map[c] : null;
    const black = !!(m && p.segs[m[0]].black);
    if (black && s < 0) s = c;
    if (!black && s >= 0) {
      const t = ps.text.slice(s, c);
      if (t.trim()) finds.push({ kind: 'covered', start: s, end: c, text: t, why: 'Blacked out with highlighting, but the words were still there' });
      s = -1;
    }
  }
  return finds;
}

function docxFindList(entries, rules, findOpts) {
  const list = [];
  for (const part of docxPrepared(entries, rules)) {
    part.paras.forEach(({ p, ps }, pi) => {
      for (const f of docxParaFinds(p, ps, findOpts)) list.push(Object.assign({}, f, { part: part.name, partLabel: part.label, para: pi, key: part.name + '|' + pi + '|' + f.start + '|' + f.end }));
    });
  }
  return list;
}

function docxReadParts(entries, rules) {
  return docxPrepared(entries, rules).map(part => ({ name: part.name, label: part.label, paras: part.paras.map(x => x.ps.text) }));
}

function findInAttr(value, opts) {
  return findAll(value, opts).length > 0;
}

// Make the cleaned and redacted document. `findOpts` is what findAll takes;
// `skip` lists finds the person unticked, keyed "part|paragraph|start|end".
function docxRedact(entries, rules, findOpts, skip) {
  const ex = rules.extras || {};
  const log = [];
  const counts = { changes: 0, comments: 0, hidden: 0, properties: 0, links: 0, removedParts: [] };
  const out = [];
  let removeThumb = null;
  const prepared = new Map(docxPrepared(entries, rules).map(p => [p.name, p]));
  for (const p of prepared.values()) { counts.changes += p.counts.changes; counts.hidden += p.counts.hidden; }
  for (const e of entries) {
    let name = e.name;
    let data = e.data;
    const isBody = BODY_PART.test(name);
    const isComments = /^word\/comments(Extended|Ids|Extensible)?\.xml$/.test(name);
    if (/^docProps\/thumbnail\./i.test(name) && ex.metadata) { removeThumb = name; counts.removedParts.push(name); continue; }
    if (isComments && ex.comments) { out.push({ name, data: utf8(rootOnly(partText(e))) }); counts.comments++; continue; }
    if (name === 'word/people.xml' && (ex.comments || ex.changes)) { out.push({ name, data: utf8(rootOnly(partText(e))) }); continue; }
    if (isBody || CHART_PART.test(name)) {
      const part = prepared.get(name);
      if (!part) { out.push({ name, data }); continue; }
      let toks = part.toks;
      part.paras.forEach(({ p, ps }, pi) => {
        const finds = docxParaFinds(p, ps, findOpts).filter(f => !(skip && skip.has(name + '|' + pi + '|' + f.start + '|' + f.end)));
        if (finds.length) {
          applyToParagraph(toks, p, ps, finds, rules);
          finds.forEach(f => log.push({ where: part.label + ' paragraph ' + (pi + 1), kind: f.kind, why: f.why, text: f.text }));
        }
        p.segs.forEach(sg => {
          if (sg.kind !== 'instr') return;
          const fi = findAll(sg.text, findOpts);
          if (!fi.length) return;
          let t = sg.text;
          fi.slice().sort((a, b) => b.start - a.start).forEach(f => { t = t.slice(0, f.start) + '#' + t.slice(f.end); });
          toks[sg.tok] = { t: encodeXml(t), text: true };
        });
      });
      toks = toks.map(x => {
        if (x.text || x.close || !(x.tag === 'wp:docPr' || x.tag === 'pic:cNvPr' || x.tag === 'w:comment')) return x;
        let t = x.t;
        for (const a of ['descr', 'title', 'w:author', 'w:initials']) {
          const v = attr(t, a);
          if (v && findInAttr(v, findOpts)) t = setAttr(t, a, a === 'descr' || a === 'title' ? 'Picture' : '');
        }
        return t === x.t ? x : { ...x, t };
      });
      let xml = xmlJoin(toks);
      if (ex.metadata) xml = stripRsids(xml);
      data = utf8(xml);
    } else if (/^word\/_rels\/.*\.rels$/.test(name)) {
      let toks = xmlTokens(partText(e));
      if (name === 'word/_rels/settings.xml.rels' && ex.metadata) toks = dropElements(toks, (tag, x) => tag === 'Relationship' && /attachedTemplate/.test(attr(x.t, 'Type') || '')).toks;
      toks = toks.map(x => {
        if (x.text || x.tag !== 'Relationship' || !/External/.test(attr(x.t, 'TargetMode') || '')) return x;
        const tgt = attr(x.t, 'Target') || '';
        if (ex.links && /hyperlink/.test(attr(x.t, 'Type') || '') && tgt !== '#') { counts.links++; return { ...x, t: setAttr(x.t, 'Target', '#') }; }
        if (findInAttr(decodeURIComponentSafe(tgt.replace(/^mailto:/i, '')), findOpts)) { counts.links++; log.push({ where: 'link address', kind: 'url', why: 'A link address held a detail being removed', text: tgt }); return { ...x, t: setAttr(x.t, 'Target', '#') }; }
        return x;
      });
      data = utf8(xmlJoin(toks));
    } else if (name === 'word/settings.xml' && ex.metadata) {
      let toks = xmlTokens(partText(e));
      toks = dropElements(toks, tag => tag === 'w:rsids' || tag === 'w:attachedTemplate' || tag === 'w:docVars').toks;
      data = utf8(stripRsids(xmlJoin(toks)));
    } else if (PROP_PARTS.includes(name)) {
      data = utf8(cleanPropsPart(partText(e), ex, findOpts, rules));
      if (ex.metadata) counts.properties++;
    }
    out.push({ name, data });
  }
  if (removeThumb) {
    for (const e of out) {
      if (e.name === '_rels/.rels') e.data = utf8(xmlJoin(dropElements(xmlTokens(partText(e)), (tag, x) => tag === 'Relationship' && /thumbnail/.test(attr(x.t, 'Type') || '')).toks));
      if (e.name === '[Content_Types].xml') e.data = utf8(xmlJoin(dropElements(xmlTokens(partText(e)), (tag, x) => tag === 'Override' && (attr(x.t, 'PartName') || '').slice(1) === removeThumb).toks));
    }
  }
  return { entries: out, log, counts };
}

// Document properties (docProps/core.xml, app.xml, custom.xml), shared by
// Word and Excel: names and notes blanked when asked, otherwise redacted.
function cleanPropsPart(xml, ex, findOpts, rules) {
  if (ex.metadata) {
    const toks = xmlTokens(xml);
    const blank = /^(dc:creator|cp:lastModifiedBy|dc:title|dc:subject|dc:description|cp:keywords|cp:category|cp:contentStatus|Company|Manager|HyperlinkBase)$/;
    let t2 = dropElements(toks, tag => tag === 'cp:lastPrinted' || tag === 'property').toks;
    t2 = t2.map((x, i) => (x.text && i > 0 && !t2[i - 1].text && !t2[i - 1].close && blank.test(t2[i - 1].tag)) ? { t: '', text: true } : x);
    t2 = t2.map((x, i) => (x.text && i > 0 && !t2[i - 1].text && !t2[i - 1].close && t2[i - 1].tag === 'cp:revision') ? { t: '1', text: true } : x);
    t2 = t2.map((x, i) => (x.text && i > 0 && !t2[i - 1].text && !t2[i - 1].close && t2[i - 1].tag === 'TotalTime') ? { t: '0', text: true } : x);
    t2 = t2.map((x, i) => (x.text && i > 0 && !t2[i - 1].text && !t2[i - 1].close && t2[i - 1].tag === 'Template') ? { t: 'Normal.dotm', text: true } : x);
    return xmlJoin(t2);
  }
  const toks = xmlTokens(xml).map(x => {
    if (!x.text) return x;
    const v = decodeXml(x.t);
    const fi = findAll(v, findOpts);
    if (!fi.length) return x;
    let s = v; fi.slice().sort((a, b) => b.start - a.start).forEach(f => { s = s.slice(0, f.start) + blockFor(f, rules) + s.slice(f.end); });
    return { t: encodeXml(s), text: true };
  });
  return xmlJoin(toks);
}

function decodeURIComponentSafe(s) { try { return decodeURIComponent(s); } catch (e) { return s; } }

// Every scrap of text a Word file holds, visible or not: used to prove that
// what was removed has gone and to check documents from someone else.
function docxAllText(entries) {
  const bits = [];
  for (const e of entries) {
    if (!/\.(xml|rels)$/.test(e.name)) continue;
    const xml = partText(e);
    bits.push(...textNodes(xml));
    xmlTokens(xml).forEach(x => {
      if (x.text || x.close) return;
      for (const a of ['Target', 'descr', 'title', 'w:author', 'w:initials', 'w15:author', 'w:val']) {
        const v = attr(x.t, a);
        if (v && (a !== 'w:val' || x.tag === 'w:docVar')) bits.push(v);
      }
    });
  }
  return bits.join('\n');
}
