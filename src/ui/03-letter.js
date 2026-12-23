// ---------------------------------------------------------------- A1: the letter

const MK = { chip: '\uE010', end: '\uE011', val: '\uE013', fb: '\uE014', cond: '\uE015' };

// The fields of the template on the board (or every field when none is open).
function boardFields() {
  if (!S.plan) return [];
  const tpl = currentTemplate();
  if (!tpl) return S.plan.fields;
  const keys = (tpl.fields || []).map((f) => f.key);
  return S.plan.fields.filter((f) => keys.includes(f.key)).sort((a, b) => keys.indexOf(a.key) - keys.indexOf(b.key));
}
function fieldNumber(key) { return boardFields().findIndex((f) => f.key === key) + 1; }

// Turn the private markers left in merged text into highlighted spans.
function markersToHtml(s) {
  return s.replace(/\uE010([^\uE011]*)\uE011/g, (m, name) => {
    const key = M.fieldKey(name.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&amp;/g, '&'));
    const n = fieldNumber(key);
    const bad = S.plan && S.plan.mapping[key] && !M.hasSource(S.plan.mapping[key]);
    return `<span class="f-chip${bad ? ' missing' : ''}" data-key="${M.escHtml(key)}" data-n="${n}">«${name}»</span>`;
  }).replace(/\uE013/g, '<span class="f-val">').replace(/\uE014/g, '<span class="f-val fallback" title="fallback wording">')
    .replace(/\uE015/g, '<span class="f-cond">').replace(/\uE011/g, '</span>');
}

// A merge context that shows fields as chips (template) or marked values (a person).
function displayCtx(entry) {
  if (!entry) {
    return {
      value: (ref) => ({ text: MK.chip + ref.name + MK.end, empty: false }),
      number: () => 1, date: () => S.settings.date, next: () => {}, note: () => {},
      isKnown: (n) => columnsList().some((c) => M.matchScore(n, c) >= 0.6),
      display: (type, args, sw) => {
        if (type === 'IF') {
          const a = args.map((x) => x.text);
          if (a.length >= 4) return { text: `${MK.cond}if ${a[0]} ${a[1] === '=' ? 'is' : a[1]} “${a[2]}”: ${MK.end}${a[3] || ''}${a[4] ? `${MK.cond} otherwise: ${MK.end}${a[4]}` : ''}`, empty: false };
          return undefined;
        }
        if (type === 'ADDRESSBLOCK') return { text: MK.chip + 'Address block' + MK.end, empty: false };
        if (type === 'GREETINGLINE') return { text: MK.chip + 'Greeting line' + MK.end, empty: false };
        if (type === 'NEXT') return { text: MK.cond + 'next person' + MK.end, empty: false };
        if (type === 'MERGEREC' || type === 'MERGESEQ') return { text: MK.chip + 'Number' + MK.end, empty: false };
        return undefined;
      },
    };
  }
  const base = M.entryContext(S.run, S.plan, entry);
  return Object.assign({}, base, {
    value: (ref, row) => { const r = base.value(ref, row); return r.empty ? r : { text: (r.usedFallback ? MK.fb : MK.val) + r.text + MK.end, empty: false, usedFallback: r.usedFallback }; },
  });
}

// ---------------------------------------------------------------- Word preview

function docxStyleInfo(tpl) {
  if (tpl._styles) return tpl._styles;
  const info = { size: 22, styles: {} };
  const xml = Object.keys(tpl.parts).find((p) => /styles\.xml$/.test(p) && !/Effects/.test(p));
  if (xml) {
    const doc = M.parseXml(tpl.parts[xml]);
    const sz = M.findAll(M.findAll(doc, 'w:rPrDefault')[0] || { c: [] }, 'w:sz')[0];
    if (sz) info.size = +M.attr(sz, 'w:val') || 22;
    for (const st of M.findAll(doc, 'w:style')) {
      const id = M.attr(st, 'w:styleId');
      const rpr = M.findAll(st, 'w:rPr')[0];
      const ppr = M.findAll(st, 'w:pPr')[0];
      info.styles[id] = {
        b: rpr && M.findAll(rpr, 'w:b').length > 0, i: rpr && M.findAll(rpr, 'w:i').length > 0,
        sz: rpr && M.findAll(rpr, 'w:sz')[0] ? +M.attr(M.findAll(rpr, 'w:sz')[0], 'w:val') : null,
        color: rpr && M.findAll(rpr, 'w:color')[0] ? M.attr(M.findAll(rpr, 'w:color')[0], 'w:val') : null,
        jc: ppr && M.findAll(ppr, 'w:jc')[0] ? M.attr(M.findAll(ppr, 'w:jc')[0], 'w:val') : null,
      };
    }
  }
  tpl._styles = info;
  return info;
}

function runHtml(r, base) {
  const rpr = r.c.find((x) => x.n === 'w:rPr');
  const has = (n) => rpr && rpr.c.some((x) => x.n === n && M.attr(x, 'w:val') !== '0' && M.attr(x, 'w:val') !== 'false');
  let text = '';
  for (const c of r.c) {
    if (c.n === 'w:t') text += M.escHtml(M.textOf(c));
    else if (c.n === 'w:tab') text += '<span style="display:inline-block;width:2.5em"></span>';
    else if (c.n === 'w:br' || c.n === 'w:cr') text += '<br>';
    else if (c.n === 'w:drawing' || c.n === 'w:pict') text += '<span class="f-cond">[picture]</span>';
  }
  if (!text) return '';
  const style = [];
  const szNode = rpr && rpr.c.find((x) => x.n === 'w:sz');
  const sz = szNode ? +M.attr(szNode, 'w:val') : base.sz;
  if (sz && sz !== base.size) style.push(`font-size:${(sz / base.size).toFixed(3)}em`);
  const col = rpr && rpr.c.find((x) => x.n === 'w:color');
  const colour = col ? M.attr(col, 'w:val') : base.color;
  if (colour && /^[0-9A-Fa-f]{6}$/.test(colour)) style.push(`color:#${colour}`);
  if (has('w:b') || (base.b && !(rpr && rpr.c.some((x) => x.n === 'w:b')))) style.push('font-weight:700');
  if (has('w:i') || base.i) style.push('font-style:italic');
  if (has('w:u')) style.push('text-decoration:underline');
  if (has('w:caps')) style.push('text-transform:uppercase');
  return style.length ? `<span style="${style.join(';')}">${text}</span>` : text;
}

function paraHtml(p, info) {
  const ppr = p.c.find((x) => x.n === 'w:pPr');
  const styleId = ppr && ppr.c.find((x) => x.n === 'w:pStyle') ? M.attr(ppr.c.find((x) => x.n === 'w:pStyle'), 'w:val') : 'Normal';
  const st = info.styles[styleId] || {};
  const base = { size: info.size, sz: st.sz || info.size, color: st.color, b: st.b, i: st.i };
  let html = '';
  let fieldDepth = 0;
  (function walk(node) {
    for (const c of node.c) {
      if (typeof c === 'string' || !c.n) continue;
      if (c.n === 'w:r') {
        const fc = c.c.find((x) => x.n === 'w:fldChar');
        if (fc) { const t = M.attr(fc, 'w:fldCharType'); if (t === 'begin') fieldDepth++; else if (t === 'separate') fieldDepth = Math.max(0, fieldDepth - 1); continue; }
        if (fieldDepth > 0) continue;
        html += runHtml(c, base);
      } else if (['w:hyperlink', 'w:ins', 'w:smartTag', 'w:fldSimple', 'w:customXml', 'w:sdt', 'w:sdtContent'].includes(c.n)) walk(c);
    }
  })(p);
  const jcNode = ppr && ppr.c.find((x) => x.n === 'w:jc');
  const jc = jcNode ? M.attr(jcNode, 'w:val') : st.jc;
  const sp = ppr && ppr.c.find((x) => x.n === 'w:spacing');
  const css = [];
  if (jc === 'center') css.push('text-align:center');
  if (jc === 'right' || jc === 'end') css.push('text-align:right');
  if (jc === 'both') css.push('text-align:justify');
  if (sp && M.attr(sp, 'w:before')) css.push(`margin-top:${(+M.attr(sp, 'w:before') / 20 / 11).toFixed(2)}em`);
  if (sp && M.attr(sp, 'w:after') !== null) css.push(`margin-bottom:${(+M.attr(sp, 'w:after') / 20 / 11).toFixed(2)}em`);
  return `<p${css.length ? ` style="${css.join(';')}"` : ''}>${html}</p>`;
}

function blocksHtml(node, info) {
  let out = '';
  for (const c of node.c) {
    if (!c || !c.n) continue;
    if (c.n === 'w:p') out += paraHtml(c, info);
    else if (c.n === 'w:tbl') {
      out += '<table>';
      for (const tr of c.c.filter((x) => x.n === 'w:tr')) {
        out += '<tr>';
        for (const tc of tr.c.filter((x) => x.n === 'w:tc')) {
          const span = M.findAll(tc, 'w:gridSpan')[0];
          out += `<td${span ? ` colspan="${parseInt(M.attr(span, 'w:val'), 10) || 1}"` : ''}>${blocksHtml(tc, info)}</td>`;
        }
        out += '</tr>';
      }
      out += '</table>';
    } else if (c.n === 'w:sdt') { const content = c.c.find((x) => x.n === 'w:sdtContent'); if (content) out += blocksHtml(content, info); }
  }
  return out;
}

function renderDocx(tpl, parts, opts) {
  opts = opts || {};
  const info = docxStyleInfo(tpl);
  const doc = M.parseXml(parts[tpl.mainPath]);
  const body = M.findAll(doc, 'w:body')[0];
  const hdr = tpl.related.find((p) => /header/.test(p));
  const ftr = tpl.related.find((p) => /footer/.test(p));
  let html = '';
  if (hdr && parts[hdr]) html += `<div class="dx-header">${blocksHtml(M.findAll(M.parseXml(parts[hdr]), 'w:hdr')[0] || { c: [] }, info)}</div>`;
  let bodyHtml = blocksHtml(body, info);
  if (opts.limit && bodyHtml.length > opts.limit) bodyHtml = bodyHtml.slice(0, opts.limit).replace(/<[^>]*$/, '') + '<p class="f-cond">…</p>';
  html += bodyHtml;
  if (ftr && parts[ftr]) html += `<div class="dx-footer">${blocksHtml(M.findAll(M.parseXml(parts[ftr]), 'w:ftr')[0] || { c: [] }, info)}</div>`;
  const paper = h('div.paper.page-docx', { role: 'document', 'aria-label': opts.label || tpl.name });
  paper.innerHTML = markersToHtml(html);
  return paper;
}

function docxTemplateView(tpl) {
  return renderDocx(tpl, M.mergeDocxParts(tpl, displayCtx(null)), { label: `${tpl.name}, with its fields marked` });
}

// ---------------------------------------------------------------- PowerPoint preview

// A slide drawn well enough to proofread: boxes where they sit, text at its
// size and colour, pictures and plain fills. Fancier effects are left out.
function renderPptx(tpl, ctx, label) {
  const relsOf = (path) => M.partRels(tpl.parts, path).list;
  const next = (path, type) => (path && (relsOf(path).find((r) => r.type === type) || {}).full) || null;
  const pt = (v) => +v / 12700;
  const cq = (v) => `${((v / tpl.size.w) * 100).toFixed(3)}cqw`;
  const wrap = h('div');
  for (const path of tpl.slides.slice(0, 4)) {
    const layout = next(path, 'slideLayout'), master = next(layout, 'slideMaster'), theme = next(master, 'theme');
    const roots = [path, layout, master].map((p) => (p && tpl.parts[p] ? M.parseXml(p === path ? M.mergeSlide(tpl, path, ctx) : tpl.parts[p]) : null));
    const scheme = {};
    if (theme && tpl.parts[theme]) { const cs = M.findAll(M.parseXml(tpl.parts[theme]), 'a:clrScheme')[0]; for (const c of cs ? cs.c : []) if (c.n && c.c[0]) scheme[c.n.slice(2)] = M.attr(c.c[0], 'val') === 'windowText' ? '000000' : M.attr(c.c[0], 'val') === 'window' ? 'ffffff' : M.attr(c.c[0], 'val'); }
    const alias = { bg1: 'lt1', tx1: 'dk1', bg2: 'lt2', tx2: 'dk2' };
    const colour = (node) => {
      const f = node && node.c.find((x) => x.n === 'a:solidFill');
      const c = f && f.c.find((x) => x.n);
      if (!c) return null;
      const v = M.attr(c, 'val');
      const hex = c.n === 'a:schemeClr' ? scheme[alias[v] || v] : v;
      return /^[0-9a-f]{6}$/i.test(hex || '') ? '#' + hex : null;
    };
    const kid = (n, name) => (n && n.c ? n.c.find((x) => x.n === name) : null);
    const paper = h('div.paper.page-pptx', { role: 'document', 'aria-label': label, style: { aspectRatio: `${tpl.size.w} / ${tpl.size.h}` } });
    const media = (root, src, embed) => { const r = relsOf(src).find((x) => x.id === embed); return r && tpl.binary[r.full] ? URL.createObjectURL(new Blob([tpl.binary[r.full]], { type: `image/${/\.jpe?g$/i.test(r.full) ? 'jpeg' : /\.svg$/i.test(r.full) ? 'svg+xml' : 'png'}` })) : null; };
    const place = (sp) => {
      const pr = kid(sp, 'p:spPr');
      let x = M.findAll(pr || { c: [] }, 'a:xfrm')[0];
      const ph = M.findAll(sp, 'p:ph')[0];
      if (!x && ph) for (const root of roots.slice(1)) {
        if (x || !root) continue;
        const twin = M.findAll(root, 'p:sp').find((s) => { const q = M.findAll(s, 'p:ph')[0]; return q && ((M.attr(ph, 'idx') && M.attr(q, 'idx') === M.attr(ph, 'idx')) || (M.attr(q, 'type') || 'body') === (M.attr(ph, 'type') || 'body')); });
        x = twin && M.findAll(twin, 'a:xfrm')[0];
      }
      const off = kid(x, 'a:off'), ext = kid(x, 'a:ext');
      if (!off || !ext) return null;
      return { left: cq(pt(M.attr(off, 'x'))), top: cq(pt(M.attr(off, 'y'))), width: cq(pt(M.attr(ext, 'cx'))), height: cq(pt(M.attr(ext, 'cy'))), title: ph && /title/i.test(M.attr(ph, 'type') || '') };
    };
    [2, 1, 0].forEach((level) => {
      const root = roots[level], src = [path, layout, master][level];
      if (!root) return;
      const bg = colour(M.findAll(root, 'p:bgPr')[0]);
      if (bg) paper.style.background = bg;
      for (const sp of M.findAll(root, 'p:sp').concat(M.findAll(root, 'p:pic'))) {
        if (level && M.findAll(sp, 'p:ph').length) continue; // layouts only lend their fixed artwork
        const at = place(sp);
        if (!at) continue;
        const box = h('div.pp-shape', { style: { left: at.left, top: at.top, width: at.width, height: at.height } });
        const pr = kid(sp, 'p:spPr');
        const fill = colour(pr);
        if (fill) box.style.background = fill;
        const line = kid(pr, 'a:ln');
        if (colour(line)) box.style.border = `${cq(pt(M.attr(line, 'w') || 9525))} solid ${colour(line)}`;
        const blip = M.findAll(sp, 'a:blip')[0];
        if (blip) { const url = media(root, src, M.attr(blip, 'r:embed')); if (url) box.append(h('img', { src: url, alt: '' })); }
        const body = kid(sp, 'p:txBody');
        if (body) {
          const anchor = M.attr(kid(body, 'a:bodyPr'), 'anchor') || (at.title ? 'ctr' : 't');
          box.style.justifyContent = { ctr: 'center', b: 'flex-end' }[anchor] || 'flex-start';
          for (const p of body.c.filter((x) => x.n === 'a:p')) {
            const algn = M.attr(kid(p, 'a:pPr'), 'algn') || (at.title ? 'ctr' : 'l');
            let html = '';
            for (const r of p.c) {
              if (r.n === 'a:br') html += '<br>';
              if (r.n !== 'a:r') continue;
              const rp = kid(r, 'a:rPr');
              const css = [`font-size:${cq((+M.attr(rp, 'sz') || (at.title ? 4400 : 1800)) / 100)}`, `color:${colour(rp) || '#' + (scheme.dk1 || '000000')}`];
              if (M.attr(rp, 'b') === '1') css.push('font-weight:700');
              if (M.attr(rp, 'i') === '1') css.push('font-style:italic');
              html += `<span style="${css.join(';')}">${M.escHtml(M.textOf(kid(r, 'a:t')))}</span>`;
            }
            box.append(h('p', { style: { textAlign: { ctr: 'center', r: 'right' }[algn] || 'left' }, html: markersToHtml(html) || '&nbsp;' }));
          }
        }
        paper.append(box);
      }
    });
    wrap.append(paper);
  }
  return wrap;
}

// ---------------------------------------------------------------- PDF pages

function pdfDoc(tpl) {
  if (!tpl._pdf) tpl._pdf = lib('pdfjs').then((pdfjs) => pdfjs.getDocument({ data: tpl.bytes.slice(), isEvalSupported: false }).promise);
  return tpl._pdf;
}
const pageCache = new Map();
async function pageImage(tpl, index, cssWidth) {
  const ratio = Math.min(2, window.devicePixelRatio || 1);
  const width = Math.round(cssWidth * ratio);
  const key = `${tpl.id}:${index}:${width}`;
  if (pageCache.has(key)) return pageCache.get(key);
  const promise = (async () => {
    const doc = await pdfDoc(tpl);
    const page = await doc.getPage(index + 1);
    const base = page.getViewport({ scale: 1 });
    const vp = page.getViewport({ scale: width / base.width });
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(vp.width); canvas.height = Math.round(vp.height);
    await page.render({ canvasContext: canvas.getContext('2d'), viewport: vp, annotationMode: 0 }).promise;
    return canvas;
  })();
  pageCache.set(key, promise);
  return promise;
}

function pageSize(tpl, index) {
  const p = tpl.pages[index] || tpl.pages[0];
  return p.rotate === 90 || p.rotate === 270 ? { w: p.h, h: p.w, rotate: p.rotate } : { w: p.w, h: p.h, rotate: p.rotate || 0 };
}

function pdfPaper(tpl, index, opts) {
  const size = pageSize(tpl, index);
  const paper = h('div.paper.page-pdf', { role: 'img', 'aria-label': opts.label, style: { aspectRatio: `${size.w} / ${size.h}` } });
  const canvas = h('canvas', { 'aria-hidden': 'true' });
  paper.append(canvas);
  requestAnimationFrame(async () => {
    const w = paper.clientWidth || 600;
    try {
      const img = await pageImage(tpl, index, w);
      canvas.width = img.width; canvas.height = img.height;
      const ctx = canvas.getContext('2d');
      ctx.drawImage(img, 0, 0);
      if (opts.draw) await opts.draw(ctx, img.width / size.w, size);
    } catch (e) {
      paper.replaceChildren(h('p', { style: { padding: '20px', lineHeight: 1.4 } }, `The page could not be drawn: ${e.message}`));
    }
  });
  return paper;
}

function boxStyle(b, size) {
  return { left: `${(b.x / size.w) * 100}%`, top: `${((size.h - b.y - b.h) / size.h) * 100}%`, width: `${(b.w / size.w) * 100}%`, height: `${(b.h / size.h) * 100}%` };
}

function boxKey(b) { const m = /\{\{\s*([^{}|:]+)/.exec(b.text || ''); return m ? M.fieldKey(m[1]) : null; }
function boxHtml(b) { return markersToHtml(M.escHtml(boxLabel(b)).replace(/«([^»]+)»/g, `${MK.chip}$1${MK.end}`)); }
function boxLabel(b) { return (b.text || '').replace(/\{\{\s*([^{}|:]+?)\s*(?:[:|][^{}]*)?\}\}/g, '«$1»') || 'empty box'; }

function pdfTemplateView(tpl) {
  const page = tpl._page || 0;
  const size = pageSize(tpl, page);
  const wrap = h('div', { class: S.placing ? 'placing' : '' });
  const paper = pdfPaper(tpl, page, { label: `${tpl.name}, page ${page + 1}, with its text boxes` });
  for (const b of (tpl.boxes || []).filter((x) => (x.page || 0) === page)) {
    const key = boxKey(b);
    const node = h('div.box', { tabindex: '0', role: 'button', 'aria-label': `Text box: ${boxLabel(b)}. Arrow keys move it; Delete removes it.`, class: `box al-${b.align || 'left'}${S.selBox === b.id ? ' selected' : ''}`, style: boxStyle(b, size), 'data-id': b.id },
      h('span', { style: { fontSize: `min(13px, ${((b.h / size.w) * 72).toFixed(2)}cqw)` }, html: boxHtml(b) }), h('i.grip', { 'aria-hidden': 'true' }));
    if (key) node.dataset.key = key;
    attachBoxEvents(node, tpl, b, size);
    paper.append(node);
  }
  for (const f of (tpl.form || []).filter((x) => x.page === page && x.rect)) {
    paper.append(h('div.box.form', { style: boxStyle({ x: f.rect[0], y: f.rect[1], w: f.rect[2], h: f.rect[3] }, size), 'data-key': M.fieldKey(f.name), title: `Form field: ${f.name}` },
      h('span', { html: markersToHtml(MK.chip + M.escHtml(f.name) + MK.end) })));
  }
  paper.addEventListener('click', (e) => {
    if (!S.placing) return;
    const r = paper.getBoundingClientRect();
    const x = ((e.clientX - r.left) / r.width) * size.w, y = size.h - ((e.clientY - r.top) / r.height) * size.h;
    addBox(x, y);
  });
  function addBox(x, y) {
    const like = tpl.boxes[tpl.boxes.length - 1] || {};
    const b = { id: 'b' + nextId++, page, w: Math.min(260, size.w * 0.4), h: 30, text: '', font: like.font || 'archivo', size: Math.min(like.size || 16, 24), minSize: 8, align: 'left', colour: like.colour || '#14253d' };
    b.x = Math.max(0, Math.min(size.w - b.w, x - b.w / 2)); b.y = Math.max(0, Math.min(size.h - b.h, y - b.h / 2));
    tpl.boxes.push(b);
    S.placing = false; S.selBox = b.id;
    recompute({ skip: ['a2'] });
    const input = $('#box-text');
    if (input) input.focus();
    say('Text box added. Choose what goes in it.');
  }
  wrap.append(paper);
  const tools = h('div.page-tools',
    h('button.btn', { type: 'button', onclick: (e) => {
      // from the keyboard there is no pointer to place it with: start in the middle
      if (e.detail === 0) { addBox(size.w / 2, size.h / 2); return; }
      S.placing = !S.placing; renderA1();
    }, 'aria-pressed': S.placing ? 'true' : 'false' }, S.placing ? 'Click on the page where it goes' : 'Add a text box'),
    tpl.pages.length > 1 ? h('label.toggle', 'Page ', h('select', { onchange: (e) => { tpl._page = +e.target.value; renderA1(); } }, tpl.pages.map((p, i) => h('option', { value: i, selected: i === page }, `${i + 1} of ${tpl.pages.length}`)))) : null,
    tpl.form && tpl.form.length ? h('label.toggle', h('input', { type: 'checkbox', checked: tpl.flatten === false, onchange: (e) => { tpl.flatten = !e.target.checked; } }), 'Keep the form fillable') : null,
    h('span.place-hint', tpl.form && tpl.form.length ? `${plural(tpl.form.length, 'form field')} filled by name, plus your text boxes.` : 'Drag a box to move it, or its corner to resize it.'));
  wrap.append(tools);
  return wrap;
}

function attachBoxEvents(node, tpl, b, size) {
  let drag = null;
  node.addEventListener('pointerdown', (e) => {
    if (S.placing) return;
    e.preventDefault();
    e.stopPropagation();
    const paper = node.parentElement;
    const scale = size.w / paper.getBoundingClientRect().width;
    drag = { x: e.clientX, y: e.clientY, bx: b.x, by: b.y, bw: b.w, bh: b.h, scale, resize: e.target.classList.contains('grip'), moved: false };
    node.setPointerCapture(e.pointerId);
    if (S.selBox !== b.id) { S.selBox = b.id; $$('.box.selected').forEach((n) => n.classList.remove('selected')); node.classList.add('selected'); renderInspector(); }
  });
  node.addEventListener('pointermove', (e) => {
    if (!drag) return;
    const dx = (e.clientX - drag.x) * drag.scale, dy = (e.clientY - drag.y) * drag.scale;
    if (Math.abs(dx) + Math.abs(dy) > 1) drag.moved = true;
    if (drag.resize) {
      b.w = Math.max(20, Math.min(size.w - b.x, drag.bw + dx));
      const nh = Math.max(10, drag.bh + dy);
      b.y = drag.by + drag.bh - nh; b.h = nh;
    } else {
      b.x = Math.max(0, Math.min(size.w - b.w, drag.bx + dx));
      b.y = Math.max(0, Math.min(size.h - b.h, drag.by - dy));
    }
    Object.assign(node.style, boxStyle(b, size));
  });
  const end = () => { if (drag && drag.moved) { recompute({ skip: ['a1', 'a2'] }); drawCallouts(); } drag = null; };
  node.addEventListener('pointerup', end);
  node.addEventListener('pointercancel', end);
  node.addEventListener('keydown', (e) => {
    const step = e.shiftKey ? 10 : 1;
    const moves = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, step], ArrowDown: [0, -step] };
    if (moves[e.key]) {
      e.preventDefault();
      b.x = Math.max(0, Math.min(size.w - b.w, b.x + moves[e.key][0]));
      b.y = Math.max(0, Math.min(size.h - b.h, b.y + moves[e.key][1]));
      Object.assign(node.style, boxStyle(b, size));
      clearTimeout(node._t); node._t = setTimeout(() => { recompute({ skip: ['a1', 'a2'] }); drawCallouts(); }, 300);
    } else if (e.key === 'Delete' || e.key === 'Backspace') {
      e.preventDefault();
      tpl.boxes = tpl.boxes.filter((x) => x !== b);
      S.selBox = null;
      recompute({ skip: ['a2'] });
      say('Text box removed.');
    } else if (e.key === 'Enter') { S.selBox = b.id; renderInspector(); const t = $('#box-text'); if (t) t.focus(); }
  });
  node.addEventListener('focus', () => { if (S.selBox !== b.id) { S.selBox = b.id; $$('.box.selected').forEach((n) => n.classList.remove('selected')); node.classList.add('selected'); renderInspector(); } });
}

// ---------------------------------------------------------------- email card

function emailCard(msg, opts) {
  const attach = opts.attachments || [];
  const card = h('div.paper.page-email', { role: 'document', 'aria-label': opts.label });
  card.append(h('dl.em-head', h('dt', 'To'), h('dd', { html: markersToHtml(M.escHtml(msg.to || '(the email column)')) }),
    msg.cc ? [h('dt', 'Cc'), h('dd', { html: markersToHtml(M.escHtml(msg.cc)) })] : null,
    h('dt', 'Subject'), h('dd', { html: markersToHtml(M.escHtml(msg.subject || '(no subject yet)')) })));
  card.append(h('div.em-body', { html: markersToHtml(M.escHtml(msg.text || '')) }));
  if (attach.length) card.append(h('div.em-attach', attach.map((a) => h('span', a))));
  return card;
}

function attachList(tpl) {
  const docs = S.templates.filter((t) => t.kind !== 'email' && t.use !== false && !(t.kind === 'docx' && t.hasNext));
  if (!tpl.attach) return docs;
  return docs.filter((d) => tpl.attach.includes(d.id));
}

// Files that already exist: one for each person, matched by file name, or the
// same one for everybody.
function ownFilesPanel() {
  const pick = (label, handler) => h('label.btn.quiet', { tabindex: '0', onkeydown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.currentTarget.querySelector('input').click(); } } }, label,
    h('input', { type: 'file', multiple: true, onchange: async (e) => { const out = []; for (const f of e.target.files) out.push({ name: f.name, bytes: new Uint8Array(await f.arrayBuffer()) }); e.target.value = ''; handler(out); } }));
  const m = S.ownMatch;
  const got = m ? Object.keys(m.byPerson).length : 0;
  return h('div.own-files',
    h('p', 'Files you already have, such as invoices, tickets or photos, can go with the emails too.'),
    h('div.tools-row', pick('A different file for each person', (fs) => { S.own = S.own.filter((x) => !fs.some((f) => f.name === x.name)).concat(fs); recompute(); say(`${Object.keys(S.ownMatch.byPerson).length} people matched to a file.`); }),
      pick('The same file for everyone', (fs) => { S.shared = S.shared.filter((x) => !fs.some((f) => f.name === x.name)).concat(fs); recompute(); }),
      S.own.length || S.shared.length ? h('button.btn.quiet', { type: 'button', onclick: () => { S.own = []; S.shared = []; recompute(); } }, 'Take them off') : null),
    S.shared.length ? h('p', `With every email: ${S.shared.map((f) => f.name).join(', ')}.`) : null,
    m ? h('p', `${plural(got, 'person has', 'people have')} a file of their own, matched by its name.${m.without.length ? ` ${plural(m.without.length, 'person has', 'people have')} none: ${m.without.slice(0, 5).map((id) => entryById(id).person.label).join(', ')}${m.without.length > 5 ? ' and more' : ''}.` : ''}`) : null,
    got ? h('ul', Object.keys(m.byPerson).slice(0, 12).map((id) => h('li', `${m.byPerson[id].map((x) => x.file).join(', ')} goes to ${entryById(+id).person.label}, matched by ${m.byPerson[id][0].why}.`)), got > 12 ? h('li', `and ${got - 12} more; each is shown with that person’s proof`) : null) : null,
    m && m.unmatched.length ? h('ul', m.unmatched.slice(0, 12).map((u) => h('li', `${u.file} ${u.why}, so it is not sent to anyone.`))) : null);
}
function ownFilesFor(entry) {
  const names = S.ownMatch && S.ownMatch.byPerson[entry.id] ? S.ownMatch.byPerson[entry.id].map((x) => x.file) : [];
  return S.own.filter((f) => names.includes(f.name)).concat(S.shared).map((f) => ({ name: f.name, data: f.bytes }));
}

function emailTemplateView(tpl) {
  const chip = (s) => String(s || '').replace(/\{\{\s*([^{}|:]+?)\s*(?:[:|][^{}]*)?\}\}|«([^»]+)»|<<([^<>]+)>>/g, (m, a, b, c) => MK.chip + (a || b || c) + MK.end);
  const wrap = h('div');
  wrap.append(emailCard({ to: chip(tpl.to) || '', cc: chip(tpl.cc), subject: chip(tpl.subject), text: chip(tpl.text) },
    { label: `${tpl.name}, with its fields marked`, attachments: attachList(tpl).map((d) => `${d.label} (their own)`) }));
  let t;
  const update = (k) => (e) => {
    tpl[k] = e.target.value;
    if (k === 'text' && tpl.html) {
      // what is typed here has to be what people read
      tpl.html = '';
      tpl.notes.push('The email came with its own formatting. Changing the words here sends it as plain text.');
    }
    clearTimeout(t); t = setTimeout(() => { recompute({ skip: ['a1'] }); renderJoins(); refreshEmailCard(tpl); }, 260); };
  const docs = S.templates.filter((x) => x.kind !== 'email' && !(x.kind === 'docx' && x.hasNext));
  wrap.append(h('div.email-edit',
    h('label', { for: 'em-subject' }, 'Subject'), h('input#em-subject', { type: 'text', value: tpl.subject, oninput: update('subject') }),
    h('label', { for: 'em-to' }, 'To (leave empty to use the email column)'), h('input#em-to', { type: 'text', value: tpl.to, placeholder: '{{Email address}}', oninput: update('to') }),
    h('label', { for: 'em-cc' }, 'Cc for everyone (optional)'), h('input#em-cc', { type: 'text', value: tpl.cc, oninput: update('cc') }),
    h('label', { for: 'em-body' }, 'The email. Put fields in double curly brackets, like {{First name}}.'),
    h('textarea#em-body', { oninput: update('text') }, tpl.text),
    docs.length ? h('div', h('span', { style: { fontSize: '13.5px', color: 'var(--ink-2)' } }, 'Attach to each email: '),
      docs.map((d) => h('label.toggle', { style: { marginRight: '14px' } }, h('input', { type: 'checkbox', checked: !tpl.attach || tpl.attach.includes(d.id),
        onchange: (e) => { const now = new Set(tpl.attach || docs.map((x) => x.id)); if (e.target.checked) now.add(d.id); else now.delete(d.id); tpl.attach = Array.from(now); renderA1(); renderA4(); } }), `their ${d.label}`))) : null));
  wrap.append(ownFilesPanel());
  return wrap;
}
function refreshEmailCard(tpl) {
  const old = $('#board-sheet .page-email');
  if (!old) return;
  const chip = (s) => String(s || '').replace(/\{\{\s*([^{}|:]+?)\s*(?:[:|][^{}]*)?\}\}|«([^»]+)»|<<([^<>]+)>>/g, (m, a, b, c) => MK.chip + (a || b || c) + MK.end);
  old.replaceWith(emailCard({ to: chip(tpl.to), cc: chip(tpl.cc), subject: chip(tpl.subject), text: chip(tpl.text) }, { label: tpl.name, attachments: attachList(tpl).map((d) => `${d.label} (their own)`) }));
}

// ---------------------------------------------------------------- A1 render

function renderA1() {
  const strip = $('#drawings');
  strip.replaceChildren();
  S.templates.forEach((t, i) => {
    const fields = t.fields ? t.fields.length : 0;
    const meta = t.kind === 'pdf' ? `PDF, ${plural((t.boxes || []).length + (t.form || []).length, 'field')}` : t.kind === 'docx' ? `Word, ${plural(fields, 'field')}${t.hasNext ? ', labels' : ''}` : t.kind === 'pptx' ? `slides, ${plural(fields, 'field')}` : `email, ${plural(fields, 'field')}`;
    strip.append(h('button.drawing', { type: 'button', role: 'listitem', class: `drawing ${t.kind}${t.use === false ? ' off' : ''}`, 'aria-current': i === S.current ? 'true' : 'false',
      onclick: () => { S.current = i; S.selBox = null; S.placing = false; renderA1(); } },
    h('span.d-icon', { 'aria-hidden': 'true' }, { pdf: 'PDF', docx: 'DOC', pptx: 'PPT', email: 'EML' }[t.kind]),
    h('span', h('span.d-name', t.label), h('span.d-meta', t.use === false ? 'not in this run' : meta))));
  });
  strip.append(h('label.drawing.add-drawing', { tabindex: '0', onkeydown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.currentTarget.querySelector('input').click(); } } },
    h('span.d-icon', { 'aria-hidden': 'true' }, '+'), h('span', h('span.d-name', 'Add a template'), h('span.d-meta', 'Word, PDF, slides or email')),
    h('input', { type: 'file', multiple: true, accept: '.docx,.dotx,.docm,.pptx,.potx,.pdf,.eml,.html,.htm,.md,.txt', onchange: (e) => { intake(Array.from(e.target.files)); e.target.value = ''; } })));

  strip.append(h('button.drawing.add-drawing', { type: 'button', onclick: () => {
    const first = S.list && S.run && S.run.tidy.roles;
    const tpl = M.readEmailTemplate('email.txt', `Subject: \n\n${!S.list || first.full || first.first ? 'Hi {{First name}},' : 'Hello,'}\n\n`);
    tpl.notes = [];
    if (S.sample) { S.templates = []; S.list = null; S.listFile = null; S.sample = false; S.sampleName = 'Your run'; S.settings = M.defaultSettings(); }
    addTemplate(tpl);
    useOneEmail(tpl);
    S.current = S.templates.length - 1;
    recompute();
    const box = $('#em-subject');
    if (box) box.focus();
  } }, h('span.d-icon', { 'aria-hidden': 'true' }, 'EML'), h('span', h('span.d-name', 'Write an email'), h('span.d-meta', 'here in the page'))));

  const board = $('#board-sheet');
  board.replaceChildren();
  const tpl = currentTemplate();
  if (!tpl) {
    board.append(nextStep('Now your letter', 'Choose the Word letter, PDF, slides or email that everyone should get. Your list is ready and waiting.', 'Choose the letter', '.docx,.dotx,.docm,.pptx,.potx,.pdf,.eml,.html,.htm,.md,.txt'));
  } else {
    try {
      if (tpl.kind === 'docx') board.append(docxTemplateView(tpl));
      else if (tpl.kind === 'pptx') board.append(renderPptx(tpl, displayCtx(null), `${tpl.name}, with its fields marked`));
      else if (tpl.kind === 'pdf') board.append(pdfTemplateView(tpl));
      else board.append(emailTemplateView(tpl));
    } catch (e) {
      board.append(h('div.error-box', h('b', 'This template could not be shown. '), e.message));
    }
    board.append(h('div#inspector'));
    board.append(h('div.page-tools',
      h('label.toggle', h('input', { type: 'checkbox', checked: tpl.use !== false, onchange: (e) => { if (tpl.kind === 'email' && e.target.checked) useOneEmail(tpl); else tpl.use = e.target.checked; recompute(); } }), 'Use in this run'),
      h('label.toggle', 'Called ', h('input', { type: 'text', value: tpl.label, 'aria-label': 'What this document is called in file names', style: { width: '13em', minHeight: '36px', padding: '4px 8px', border: '1.5px solid var(--line-soft)', background: 'var(--sheet-deep)', borderRadius: '3px' },
        onchange: (e) => { tpl.label = e.target.value.trim() || M.templateLabel(tpl.name); recompute(); } })),
      h('button.btn.quiet', { type: 'button', onclick: () => { S.templates.splice(S.templates.indexOf(tpl), 1); S.current = 0; S.selBox = null; recompute(); say(`${tpl.label} removed from the run.`); } }, 'Remove')));
    for (const n of tpl.warnings || []) board.append(h('p.place-hint.alarm', `Check this: ${n}`));
    for (const n of tpl.notes || []) board.append(h('p.place-hint', n));
  }
  renderJoins();
  renderInspector();
}

// One large next action, for when half of what a run needs is still missing.
function nextStep(title, text, label, accept) {
  return h('div.next-step', h('h3', title), h('p', text),
    h('label.start-btn', { tabindex: '0', onkeydown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.currentTarget.querySelector('input').click(); } } }, label,
      h('input', { type: 'file', multiple: true, accept, onchange: (e) => { intake(Array.from(e.target.files)); e.target.value = ''; } })));
}

function joinValue(m) {
  if (!m) return 'none:';
  if (m.fixed !== undefined && m.fixed !== null) return 'fixed:';
  if (m.column) return 'col:' + m.column;
  if (m.derive) return 'derive:' + m.derive;
  return 'none:';
}

function renderJoins() {
  const panel = $('#joins');
  panel.replaceChildren();
  if (!S.plan) {
    if (S.templates.length) panel.append(nextStep('Now your list', 'Choose the spreadsheet or contacts file with everyone in it. You can also paste a table straight onto the page.', 'Choose the list', '.csv,.tsv,.txt,.xlsx,.xlsm,.ods,.vcf'));
    drawCallouts();
    return;
  }
  if (!currentTemplate()) return;
  const fields = boardFields();
  const bad = fields.filter((f) => S.plan.issues.some((i) => i.code === 'unmatched' && i.field === f.name && i.level === 'error'));
  panel.append(h('h3', 'What fills each gap'), h('p.j-sub', fields.length ? (bad.length ? `${plural(bad.length, 'gap has', 'gaps have')} nothing to fill ${bad.length === 1 ? 'it' : 'them'} yet` : `${plural(fields.length, 'gap')} here, ${fields.length === 1 ? '' : 'all '}filled from the list`) : 'This template has no fields yet. Put {{Column name}} where each person’s details go.'));
  const cols = S.list.columns;
  const sample = includedEntries()[0];
  fields.forEach((f, i) => {
    const m = S.plan.mapping[f.key];
    const isBad = bad.includes(f);
    const blank = includedEntries().filter((e) => !e.values[f.key]).length;
    const sel = h('select', { id: `join-${i}`, 'aria-label': `Column for ${f.name}`, onkeydown: () => { S.keyed = Date.now(); },
      // typing to find a column passes through others on the way
      onchange: (e) => { const v = e.target.value; if (Date.now() - (S.keyed || 0) < 500) settleLater(() => setJoin(f, v), 700); else setJoin(f, v); } },
      h('optgroup', { label: 'Columns in the list' }, cols.map((c) => h('option', { value: 'col:' + c.name, selected: joinValue(m) === 'col:' + c.name }, c.name + (sample && sample.person.values[c.name] ? `  (${String(sample.person.values[c.name]).slice(0, 24)})` : '')))),
      h('optgroup', { label: 'Worked out' },
        S.run.tidy.roles.full ? [h('option', { value: 'derive:first-word', selected: joinValue(m) === 'derive:first-word' }, `First word of ${S.run.tidy.roles.full}`), h('option', { value: 'derive:last-word', selected: joinValue(m) === 'derive:last-word' }, `Last word of ${S.run.tidy.roles.full}`), h('option', { value: 'derive:initials', selected: joinValue(m) === 'derive:initials' }, 'Initials')] : null,
        S.run.tidy.roles.first ? h('option', { value: 'derive:join-name', selected: joinValue(m) === 'derive:join-name' }, 'First and last name together') : null,
        m && ['sum', 'count'].includes(m.derive) ? h('option', { value: 'derive:' + m.derive, selected: true }, m.derive === 'sum' ? `${m.from} added up` : 'How many rows they have') : null,
        h('option', { value: 'derive:today', selected: joinValue(m) === 'derive:today' }, 'The date of the run'),
        h('option', { value: 'derive:number', selected: joinValue(m) === 'derive:number' }, 'A running number: 1, 2, 3')),
      h('optgroup', { label: 'Other' }, h('option', { value: 'fixed:', selected: joinValue(m) === 'fixed:' }, 'The same words for everyone'), h('option', { value: 'none:', selected: joinValue(m) === 'none:' }, 'Leave it blank')));
    const how = m ? (m.fixed != null ? 'the same for everyone' : ({ 'same name': 'the names match', 'same meaning': 'means the same', 'similar name': 'a near match, so check it', chosen: 'chosen by you' }[m.how] || m.how)) : '';
    const row = h('div.join', { class: `join${isBad ? ' bad' : ''}`, 'data-key': f.key },
      h('span.bubble', { 'aria-hidden': 'true' }, String(i + 1)),
      h('label.j-field', { for: `join-${i}` }, f.name),
      sel,
      h('span.j-how', isBad ? 'Nothing in the list matches. Pick a column.' : [how, blank && !f.optional ? h('b', ` · blank for ${plural(blank, 'person', 'people')}`) : '']));
    if (m && m.fixed != null) row.append(h('input.fixed-input', { type: 'text', value: m.fixed, 'aria-label': `Words for ${f.name}`, placeholder: 'Type the words', onchange: (e) => { S.overrides[f.key] = { fixed: e.target.value }; recompute({ skip: ['a1'] }); renderJoins(); } }));
    if (m && m.column) {
      const now = m.blank !== undefined && m.blank !== null ? 'words:' : m.orColumn ? 'col:' + m.orColumn : '';
      const set = (extra) => { S.overrides[f.key] = Object.assign({ column: m.column }, extra); recompute({ skip: ['a1'] }); keepFocus(renderJoins); };
      const det = h('details', { open: !!now || (S.openBlank === f.key), ontoggle: (e) => { if (e.target.open) S.openBlank = f.key; } }, h('summary', 'When it is blank'),
        h('select', { 'aria-label': `When ${f.name} is blank`, onchange: (e) => { const v = e.target.value; set(v === 'words:' ? { blank: '' } : v ? { orColumn: v.slice(4) } : {}); if (v === 'words:') { const t = $(`#joins [data-key="${CSS.escape(f.key)}"] .blank-words`); if (t) t.focus(); } } },
          h('option', { value: '' }, 'leave it blank'), h('option', { value: 'words:', selected: now === 'words:' }, 'say these words instead'),
          cols.filter((c) => c.name !== m.column).map((c) => h('option', { value: 'col:' + c.name, selected: m.orColumn === c.name }, `use ${c.name}`))),
        now === 'words:' ? h('input.fixed-input.blank-words', { type: 'text', value: m.blank, placeholder: 'none', 'aria-label': `Words when ${f.name} is blank`, onchange: (e) => set({ blank: e.target.value }) }) : null);
      row.append(det);
    }
    panel.append(row);
  });
  drawCallouts();
}

function setJoin(f, value) {
  const [kind, rest] = [value.slice(0, value.indexOf(':')), value.slice(value.indexOf(':') + 1)];
  if (kind === 'col') S.overrides[f.key] = { column: rest };
  else if (kind === 'derive') S.overrides[f.key] = { derive: rest, from: S.run.tidy.roles.full || null };
  else if (kind === 'fixed') S.overrides[f.key] = { fixed: '' };
  else S.overrides[f.key] = { column: null };
  recompute();
  const again = $(`#joins [data-key="${CSS.escape(f.key)}"] ${kind === 'fixed' ? '.fixed-input' : 'select'}`);
  if (again) again.focus({ preventScroll: true });
  say(`${f.name} now comes from ${value.replace(/^[a-z]+:/, '') || 'nowhere'}.`);
}

// ---------------------------------------------------------------- the box inspector

function renderInspector() {
  const host = $('#inspector');
  if (!host) return;
  host.replaceChildren();
  const tpl = currentTemplate();
  if (!tpl || tpl.kind !== 'pdf' || !S.selBox) return;
  const b = tpl.boxes.find((x) => x.id === S.selBox);
  if (!b) return;
  // the panel itself is not redrawn while it is in use, so typing is never cut off
  let t = null;
  const take = () => { recompute({ skip: ['a1'] }); keepFocus(renderJoins); const label = $(`.box[data-id="${b.id}"] span`); if (label) label.innerHTML = boxHtml(b); const box = $(`.box[data-id="${b.id}"]`); if (box) { box.className = `box selected al-${b.align || 'left'}`; const key = boxKey(b); if (key) box.dataset.key = key; else delete box.dataset.key; } drawCallouts(); };
  const change = (k, conv) => (e) => {
    const v = conv ? conv(e.target.value) : e.target.value;
    if (v === undefined) return; // half typed, such as the 2 of 24
    b[k] = v; clearTimeout(t); t = setTimeout(take, 250);
  };
  const points = (v) => (+v >= 4 && +v <= 200 ? +v : undefined);
  const fonts = [['archivo-bold', 'Archivo Bold'], ['archivo', 'Archivo'], ['helvetica-bold', 'Helvetica Bold'], ['helvetica', 'Helvetica']].concat(S.fonts.map((f) => ['custom:' + f.name, f.name.replace(/\.(ttf|otf)$/i, '')]));
  const panel = h('div.inspector', h('h4', 'This text box'),
    h('label', { for: 'box-text' }, 'What it says'),
    h('input#box-text', { type: 'text', value: b.text, placeholder: 'Choose what goes here, or type', oninput: change('text') }),
    h('div.chips-insert', h('span', { style: { fontSize: '13px', color: 'var(--ink-2)', alignSelf: 'center' } }, 'Put in'),
      columnsList().slice(0, 14).map((c) => h('button', { type: 'button', onclick: () => {
        // a box holding a single field takes the new one instead; other words are added to
        const inp = $('#box-text');
        inp.value = /^\s*(\{\{[^{}]*\}\})?\s*$/.test(inp.value) ? `{{${c}}}` : `${inp.value.trimEnd()} {{${c}}}`;
        b.text = inp.value; take();
      } }, c))),
    h('label', { for: 'box-font' }, 'Font'),
    h('select#box-font', { onchange: change('font') }, fonts.map(([v, l]) => h('option', { value: v, selected: b.font === v }, l))),
    h('label.btn.quiet.own-font', 'Use your own font (.ttf or .otf)', h('input', { type: 'file', accept: '.ttf,.otf', onchange: async (e) => { await intake(Array.from(e.target.files)); const f = S.fonts[S.fonts.length - 1]; if (f) { b.font = 'custom:' + f.name; recompute(); } } })),
    h('div.row',
      h('div', h('label', { for: 'box-size' }, 'Size (pt)'), h('input#box-size', { type: 'number', min: 4, max: 200, step: 0.5, value: b.size, oninput: change('size', points) })),
      h('div', h('label', { for: 'box-min' }, 'Smallest'), h('input#box-min', { type: 'number', min: 4, max: 200, step: 0.5, value: b.minSize || '', oninput: change('minSize', points) })),
      h('div', h('label', { for: 'box-colour' }, 'Colour'), h('input#box-colour', { type: 'color', value: b.colour || '#14253d', oninput: change('colour'), style: { width: '100%', minHeight: '40px', background: 'none', border: 0 } }))),
    h('label', { for: 'box-align' }, 'Line up'),
    h('select#box-align', { onchange: change('align') }, [['left', 'Left'], ['centre', 'Centre'], ['right', 'Right']].map(([v, l]) => h('option', { value: v, selected: (b.align || 'left') === v }, l))),
    h('label.toggle', h('input', { type: 'checkbox', checked: !!b.wrap, onchange: (e) => { b.wrap = e.target.checked; take(); } }), 'Wrap onto more lines (addresses, comments)'),
    h('div', { style: { marginTop: '10px' } }, h('button.btn.quiet', { type: 'button', onclick: () => { tpl.boxes = tpl.boxes.filter((x) => x !== b); S.selBox = null; recompute(); } }, 'Remove this box')));
  host.append(panel);
}

// ---------------------------------------------------------------- leader lines

let calloutsDrawn = false;
function drawCallouts() {
  const board = $('#board');
  $$('.callouts', board).forEach((n) => n.remove());
  if (window.innerWidth < 1021) return;
  requestAnimationFrame(() => {
    $$('.callouts', board).forEach((n) => n.remove());
    const br = board.getBoundingClientRect();
    if (!br.width) return;
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', 'callouts');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('width', br.width); svg.setAttribute('height', br.height);
    const paper = $('#board-sheet .paper');
    if (!paper || !S.plan) return;
    const pr = paper.getBoundingClientRect();
    const seen = new Set();
    let k = 0;
    for (const chip of $$('#board-sheet [data-key]')) {
      const key = chip.dataset.key;
      if (seen.has(key)) continue;
      const join = $(`#joins .join[data-key="${CSS.escape(key)}"] .bubble`);
      if (!join) continue;
      seen.add(key);
      const cr = chip.getBoundingClientRect(), jr = join.getBoundingClientRect();
      if (cr.bottom < br.top || cr.top > br.bottom || !cr.width) continue;
      // along the bottom of the line, so the words above stay readable
      const x1 = cr.right - br.left, y1 = cr.bottom - br.top + 2 + (chip.classList.contains('box') ? -cr.height / 2 : (k % 3) * 2);
      const xm = pr.right - br.left + 10 + (k % 4) * 3;
      const x2 = jr.left - br.left - 2, y2 = jr.top + jr.height / 2 - br.top;
      const edge = pr.right - br.left;
      const onPaper = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      onPaper.setAttribute('d', `M${x1},${y1} H${edge}`);
      onPaper.setAttribute('class', 'on-paper');
      const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      path.setAttribute('d', `M${edge},${y1} H${xm} L${x2 - 8},${y2} H${x2}`);
      const len = Math.abs(xm - edge) + Math.hypot(x2 - 8 - xm, y2 - y1) + 8;
      if (!calloutsDrawn) { path.classList.add('draw'); path.style.setProperty('--len', len.toFixed(0)); path.style.setProperty('--delay', `${k * 40}ms`); }
      const dot = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
      dot.setAttribute('cx', x1); dot.setAttribute('cy', y1); dot.setAttribute('r', 2.5);
      svg.append(onPaper, path, dot);
      k++;
    }
    board.style.position = 'relative';
    board.append(svg);
    if (k && $('#a1').classList.contains('seen')) calloutsDrawn = true;
  });
}
