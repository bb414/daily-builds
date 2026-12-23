// ---------------------------------------------------------------- PowerPoint (.pptx) templates
//
// Certificates and name badges are often designed as slides. Placeholders are
// typed into the text; each person gets their own filled copy of the slides.

function pptxSegments(p) {
  const segs = [];
  let text = '';
  for (const r of p.c) {
    if (isEl(r, 'a:r')) for (const t of children(r, 'a:t')) { const s = textOf(t); segs.push({ node: t, run: r, start: text.length, text: s }); text += s; }
    else if (isEl(r, 'a:br') || isEl(r, 'a:fld')) text += '\u0002';
  }
  return { segs, text };
}

function processSlide(root, ctx) {
  const rows = !ctx.scan && ctx.rows && ctx.rows();
  if (rows) {
    (function walk(node) {
      if (!node.c) return;
      for (let i = 0; i < node.c.length; i++) {
        const x = node.c[i];
        if (!isEl(x)) continue;
        if ((x.n === 'a:tr' || x.n === 'a:p') && EACH.test(findAll(x, 'a:t').map(textOf).join(''))) {
          const copies = rows.map((row) => {
            const holder = el('#document', [], [clone(x)]);
            processSlide(holder, Object.assign({}, ctx, { rows: null, value: (ref) => ctx.value(ref, row) }));
            return holder.c[0];
          });
          node.c.splice(i, 1, ...copies);
          i += copies.length - 1;
        } else walk(x);
      }
    })(root);
  }
  for (const p of findAll(root, 'a:p')) {
    const { segs, text } = pptxSegments(p);
    const matches = [];
    let m, empties = 0;
    TYPED_FIELD.lastIndex = 0;
    while ((m = TYPED_FIELD.exec(text))) {
      const syntax = m[1] !== undefined ? 'braces' : m[2] !== undefined ? 'guillemets' : m[3] !== undefined ? 'angle' : 'square';
      const ref = parseTypedField(m[1] || m[2] || m[3] || m[4], syntax);
      if (syntax === 'square' && !ctx.isKnown(ref.name)) continue;
      matches.push({ start: m.index, end: m.index + m[0].length, ref });
      if (ctx.scan) ctx.found(ref, contextSnippet(text, m.index, m.index + m[0].length));
    }
    if (ctx.scan) continue;
    for (let k = matches.length - 1; k >= 0; k--) {
      const x = matches[k];
      const r = ctx.value(x.ref);
      if (r.empty) empties++;
      replaceAcross(segs, x.start, x.end, r.text, (seg, v) => { seg.node.c = v ? [v] : []; });
    }
    if (empties) {
      let prevSpace = true;
      for (const s of segs) {
        const t = s.text.replace(/ {2,}/g, ' ').replace(prevSpace ? /^ +/ : /^$/, '');
        if (t !== s.text) { s.text = t; s.node.c = t ? [t] : []; }
        if (t) prevSpace = / $/.test(t);
      }
    }
    // line breaks inside a value become PowerPoint's own
    for (const s of segs) {
      if (!s.text.includes('\n')) continue;
      const rPr = child(s.run, 'a:rPr');
      const pieces = s.text.split('\n');
      const out = [];
      pieces.forEach((piece, i) => {
        if (i) out.push(el('a:br', [], rPr ? [clone(rPr)] : []));
        out.push(el('a:r', [], (rPr ? [clone(rPr)] : []).concat([el('a:t', [], piece ? [piece] : [])])));
      });
      p.c.splice(p.c.indexOf(s.run), 1, ...out);
    }
  }
}

function readPptxTemplate(name, bytes) {
  let zip;
  try { zip = readZip(bytes); } catch (e) {
    throw userError(e.code === 'encrypted' ? `${name} is password-protected. Remove the password in PowerPoint and save a copy.` : `${name} could not be opened as a PowerPoint file (${e.message}).`);
  }
  const parts = {}, binary = {};
  for (const e of zip.entries) { if (/\.(xml|rels)$/i.test(e.name)) parts[e.name] = fromUtf8(e.data); else binary[e.name] = e.data; }
  const mainPath = 'ppt/presentation.xml';
  if (!parts[mainPath]) throw userError(zip.damaged ? `${name} is cut short or damaged. Save it again from where it came from.` : `${name} is not a PowerPoint file this page can read.`);
  if (zip.damaged) throw userError(`${name} is cut short or damaged: parts of the slides are missing. Save it again from where it came from.`);
  const rels = partRels(parts, mainPath);
  const pres = parseXml(parts[mainPath]);
  const slides = findAll(pres, 'p:sldId').map((s) => (rels.list.find((r) => r.id === attr(s, 'r:id')) || {}).full).filter((p) => p && parts[p]);
  if (!slides.length) throw userError(`${name} has no slides in it.`);
  const sz = findAll(pres, 'p:sldSz')[0];
  const tpl = { kind: 'pptx', name, parts, binary, mainPath, slides, notes: [], size: { w: sz ? +attr(sz, 'cx') / 12700 : 720, h: sz ? +attr(sz, 'cy') / 12700 : 540 } };
  if (slides.length > 1) tpl.notes.push(`Everyone gets all ${slides.length} slides. Take out any that are not part of the certificate or badge.`);
  tpl.fields = scanPptx(tpl);
  return tpl;
}

function scanPptx(tpl) {
  const add = fieldCollector(tpl);
  for (const path of tpl.slides) {
    processSlide(parseXml(tpl.parts[path]), {
      scan: true, isKnown: (n) => !!tpl.knownColumns && tpl.knownColumns.some((c) => matchScore(n, c) >= 0.6),
      found: (ref, snippet) => add(ref, snippet, 'slide'),
    });
  }
  return add.list;
}

function mergeSlide(tpl, path, ctx) {
  const root = parseXml(tpl.parts[path]);
  processSlide(root, ctx);
  return serializeXml(root);
}

function mergePptx(tpl, ctx) {
  const parts = Object.assign({}, tpl.parts);
  for (const path of tpl.slides) parts[path] = mergeSlide(tpl, path, ctx);
  return packDocx(tpl, parts);
}

// One deck with everyone's slides in order. The template's slides become the
// first person's; the rest are added as new slides sharing its pictures.
function combinePptx(tpl, contexts) {
  const parts = Object.assign({}, tpl.parts);
  const pres = parseXml(parts[tpl.mainPath]);
  const list = findAll(pres, 'p:sldIdLst')[0];
  const rels = partRels(parts, tpl.mainPath);
  const relRoot = parseXml(parts[rels.path]);
  const relList = findAll(relRoot, 'Relationships')[0];
  const ct = parseXml(parts['[Content_Types].xml']);
  const types = findAll(ct, 'Types')[0];
  let nextId = Math.max(256, ...findAll(list, 'p:sldId').map((s) => +attr(s, 'id'))) + 1;
  // sections name slides by id, which would no longer add up
  (function walk(n) { if (!n.c) return; n.c = n.c.filter((x) => !(isEl(x, 'p:ext') && findAll(x, 'p14:sectionLst').length)); n.c.forEach(walk); })(pres);
  contexts.forEach((ctx, i) => {
    tpl.slides.forEach((path, s) => {
      if (i === 0) { parts[path] = mergeSlide(tpl, path, ctx); return; }
      const file = `ppt/slides/slide-p${i + 1}-${s + 1}.xml`;
      parts[file] = mergeSlide(tpl, path, ctx);
      const own = path.replace(/([^/]*)$/, '_rels/$1.rels');
      if (tpl.parts[own]) {
        const r = parseXml(tpl.parts[own]);
        const holder = findAll(r, 'Relationships')[0];
        holder.c = holder.c.filter((x) => !(isEl(x, 'Relationship') && /\/(notesSlide|comments)$/.test(attr(x, 'Type') || '')));
        parts[file.replace(/([^/]*)$/, '_rels/$1.rels')] = serializeXml(r);
      }
      const id = `rIdYnh${i + 1}x${s + 1}`;
      relList.c.push(el('Relationship', [['Id', id], ['Type', `${DOC_REL}/slide`], ['Target', file.replace(/^ppt\//, '')]]));
      types.c.push(el('Override', [['PartName', '/' + file], ['ContentType', 'application/vnd.openxmlformats-officedocument.presentationml.slide+xml']]));
      list.c.push(el('p:sldId', [['id', String(nextId++)], ['r:id', id]]));
    });
  });
  parts[tpl.mainPath] = serializeXml(pres);
  parts[rels.path] = serializeXml(relRoot);
  parts['[Content_Types].xml'] = serializeXml(ct);
  return packDocx(tpl, parts);
}

// The text of each slide's paragraphs, for checks.
function pptxParagraphs(bytes) {
  const zip = readZip(bytes);
  const out = [];
  for (const e of zip.entries) if (/^ppt\/slides\/[^/]+\.xml$/.test(e.name)) for (const p of findAll(parseXml(fromUtf8(e.data)), 'a:p')) out.push(findAll(p, 'a:t').map(textOf).join(''));
  return out;
}
