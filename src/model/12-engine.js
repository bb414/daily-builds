// The engine room: opens files, remembers what it learnt about every page, and builds the pack.
// It runs inside a worker so the page never freezes; in Node.js the tests call it directly.
// `env.decode(bytes)` turns a JPEG or other picture into pixels, the one job left to the browser.

class Engine {
  constructor(fonts, env) { this.fonts = fonts; this.env = env; this.docs = new Map(); this.files = new Map(); this.looks = new Map(); this.ladders = new Map(); }

  forget(id) { this.docs.delete(id); this.files.delete(id); for (const k of [...this.looks.keys(), ...this.ladders.keys()]) if (k.startsWith(`${id}/`)) { this.looks.delete(k); this.ladders.delete(k); } }

  // Returns a plain record: { id, name, kind, size, hash, pages: [...], notes: [...] } or one with
  // `problem` (and `code`) when the file cannot be used.
  async open({ id, name, bytes, password = '' }) {
    const rec = { id, name, size: bytes.length, hash: `${bytes.length}.${Core.quickHash(bytes)}`, notes: [], pages: [], text: '' };
    const what = BringIn.kindOf(bytes, name);
    rec.kind = what.kind;
    try {
      let pdf = bytes, own = false;
      if (what.kind === 'empty') throw new PdfProblem('empty', 'This file is empty: 0 bytes. It may not have finished downloading or syncing.');
      if (what.kind === 'no') throw new PdfProblem('format', what.why);
      if (what.kind === 'office') throw new PdfProblem('office', `This is ${what.label}, which needs the program that made it. ${what.how}`);
      if (what.kind === 'docx') {
        const d = Word.toPdf(bytes, this.fonts);
        pdf = d.pdf; own = true; rec.notes.push(...d.notes);
      } else if (what.kind === 'text') { const t = BringIn.textPdf(what.text, this.fonts); ({ pdf } = t); own = true; rec.notes.push('Plain text, laid out on A4 pages.', ...t.notes); }
      else if (what.kind === 'tiff') {
        const t = BringIn.tiffPdf(bytes);
        pdf = t.pdf; own = true;
        if (t.skipped.length) rec.notes.push(`${Core.plural(t.skipped.length, 'page')} in this TIFF could not be read (number ${Core.listOf(t.skipped.map(String))}). Check nothing you need is missing.`);
      } else if (what.kind === 'jpeg') {
        const j = BringIn.jpegPdf(bytes);
        pdf = j.pdf; own = true;
        if (j.cut) rec.notes.push('This photo was cut off before it finished copying, so the bottom may be missing. Copy it from the phone again if you can.');
      } else if (what.kind !== 'pdf') {
        let img = what.kind === 'png' ? BringIn.readPng(bytes) : null;
        if (!img) {
          try { img = await this.env.decode(bytes); } catch (e) {
            throw new PdfProblem('format', what.kind === 'heic' ? 'This is an iPhone HEIC photo, which this browser cannot open. On the phone, share it to yourself by Mail (it arrives as a JPEG), or open this page in Safari.' : 'This picture could not be opened. It may be damaged; try saving it again as a JPEG or PNG.');
          }
        }
        pdf = BringIn.pixelsPdf(img); own = true;
      }
      const doc = new PdfDoc(pdf, password), root = doc.get(doc.trailer.get('Root'));
      rec.picture = ['jpeg', 'png', 'image', 'heic'].includes(what.kind);
      if (doc.repaired) rec.notes.push('This file was damaged. It has been rebuilt from the parts that survived, so check its pages are all there.');
      if (doc.locked) rec.notes.push('Unlocked with the password you gave. The copy in your pack has no password.');
      else if (doc.restricted) rec.notes.push('This file opens freely but asks not to be edited or copied from. Check you are allowed to reuse it.');
      const form = doc.get(root.get('AcroForm'));
      if (form instanceof Map) {
        if (form.has('XFA')) rec.notes.push('This is an older fill-in form that only Adobe can show properly. If its pages look wrong here, open it in Adobe Reader and print it to PDF first.');
        const signed = (list, depth) => (doc.get(list) || []).some((f) => { const d = doc.get(f); return d instanceof Map && ((isName(doc.get(d.get('FT')), 'Sig') && doc.get(d.get('V'))) || (depth < 4 && d.has('Kids') && signed(d.get('Kids'), depth + 1))); });
        if (signed(form.get('Fields'), 0)) rec.notes.push('This file carries a certificate-based digital signature. The pages will look the same in the pack, but the certificate cannot survive being combined, so keep the original and send it too if they need to verify it.');
        rec.form = true;
      }
      this.docs.set(id, doc);
      rec.outline = sourceOutline(doc).map(({ title, page }) => ({ title, page }));
      const list = doc.pages();
      let comments = 0, unseen = 0;
      for (let i = 0; i < list.length; i++) {
        const pg = list[i], look = Look.page(doc, pg);
        this.looks.set(`${id}/${i}`, look);
        const w = Core.round((pg.rotate % 180 ? pg.box[3] - pg.box[1] : pg.box[2] - pg.box[0]) * pg.unit, 2), h = Core.round((pg.rotate % 180 ? pg.box[2] - pg.box[0] : pg.box[3] - pg.box[1]) * pg.unit, 2);
        const big = look.images.slice().sort((a, b) => b.cover - a.cover)[0], strips = look.images.reduce((n, x) => n + x.cover, 0) > 0.5, scan = Boolean(big && (big.cover > 0.5 || strips) && look.text < 40);
        const annots = [].concat(doc.get(pg.dict.get('Annots')) || []).map((a) => doc.get(a)).filter((a) => a instanceof Map);
        const kinds = annots.map((a) => { const s = doc.get(a.get('Subtype')); return s instanceof Name ? s.name : ''; }), left = annots.filter((a, k) => kinds[k] && !['Link', 'Widget', 'Popup'].includes(kinds[k]));
        const marks = left.filter((a) => doc.get(a.get('AP')) instanceof Map).length;
        comments += marks; unseen += left.length - marks;
        const facts = { w, h, clear: Look.clear(look, pg), picture: rec.picture, blank: false, turn: Look.textTurn(look, pg.rotate), scan, comments: marks, chars: look.text, colour: look.colour };
        const answers = annots.filter((a, k) => kinds[k] === 'Widget').map((a) => textString(doc.get(a.get('V')) || doc.get((doc.get(a.get('Parent')) || new Map()).get('V')))).filter(Boolean);
        if (answers.length) facts.answers = answers.join('\n');
        if (!look.text && !look.hiddenText && !look.paints && !look.images.length && !kinds.length) facts.blank = true;
        if (scan) {
          facts.dpi = Math.round(big.dpi);
          const grey = big.cover > 0.5 ? await this.greyOf(doc, big, pg.rotate) : null;   // a scan in strips is judged whole, once drawn
          if (grey) Engine.judge(facts, grey, { ...look, full: big.cover > 0.9 && Math.abs(big.ctm[0] * big.ctm[1]) + Math.abs(big.ctm[2] * big.ctm[3]) < 1, alone: !look.text && !look.paints && look.images.length === 1 && !marks && !answers.length }); else facts.ask = true;        // the page will be drawn and judged then
        }
        rec.pages.push(facts);
        if (this.progress && i % 5 === 4) await this.progress({ step: 'read', name, done: i + 1, of: list.length });
      }
      if (comments) rec.notes.push(`${Core.plural(comments, 'comment or mark-up', 'comments or mark-ups')} ${comments === 1 ? 'is' : 'are'} in this file and will show. You can leave them out under Numbers.`);
      if (unseen) rec.notes.push(`${Core.plural(unseen, 'comment or mark-up', 'comments or mark-ups')} in this file ${unseen === 1 ? 'was' : 'were'} saved without a picture of ${unseen === 1 ? 'itself' : 'themselves'}, so ${unseen === 1 ? 'it' : 'they'} will not show in the pack.`);
      if (own || doc.locked || doc.repaired) rec.view = own ? pdf : this.clean(id);
    } catch (e) {
      rec.problem = e instanceof PdfProblem ? e.message : 'This file could not be read. It may be damaged; try opening it yourself and saving it again.';
      rec.code = e instanceof PdfProblem ? e.code : 'damaged';
      if (!(e instanceof PdfProblem)) rec.detail = String(e && e.message);
      rec.pages = [];
    }
    const keep = { ...rec }; delete keep.view;
    this.files.set(id, keep);
    return rec;
  }

  // full: the picture is the whole page; alone: there is nothing else on it.
  static judge(facts, grey, look = { hiddenText: 0, full: true, alone: true }) {   // blank? lying on its side?
    const found = Look.ink(grey);
    if (found.box && look.full) facts.ink = found.box;
    if (Look.isBlankInk(found)) { if (look.alone && !(look.hiddenText > 20)) facts.blank = true; return facts; }
    if (!facts.turn && Look.isSpread(grey, found)) facts.spread = true;
    if (look.hiddenText > 40 || facts.turn) return facts; // the hidden text of a searchable scan already says
    const t = Look.scanTurn(grey, found);
    if (t.turn) { facts.turn = t.turn; facts.sure = t.sure; delete facts.spread; }
    return facts;
  }

  // A small grey copy of a scan, turned the way the page shows it.
  async greyOf(doc, im, rotate) {
    const img = await this.pixels(doc, im.stream);
    if (!img) return null;
    const g = Look.shrinkGrey(img), ccw = ((Math.round(Math.atan2(im.ctm[1], im.ctm[0]) / (Math.PI / 2)) * 90) + 360) % 360;
    return Engine.turnGrey(g, (rotate - ccw + 360) % 360);
  }

  static turnGrey(g, turn) {
    if (!turn) return g;
    const { w, h, data } = g, W = turn % 180 ? h : w, H = turn % 180 ? w : h, out = new Float32Array(W * H);
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      const [sx, sy] = turn === 90 ? [y, h - 1 - x] : turn === 180 ? [w - 1 - x, h - 1 - y] : [w - 1 - y, x];
      out[y * W + x] = data[sy * w + sx];
    }
    return { w: W, h: H, data: out };
  }

  async pixels(doc, stream) {
    const { data, codec, parms } = doc.open(stream);
    if (!codec) return Pictures.unpackRaw(doc, stream, data);
    if (codec === 'CCITTFaxDecode' && (parms.get('K') || 0) < 0) {
      const w = parms.get('Columns') || 1728, h = doc.get(stream.dict.get('Height')), g = Pictures.decodeG4(data, w, h), grey = new Uint8Array(w * h), ink = parms.get('BlackIs1') ? 255 : 0;
      for (let y = 0, o = 0; y < h; y++) for (let x = 0; x < w; x++) grey[o++] = g.bits[y * g.row + (x >> 3)] & (128 >> (x & 7)) ? ink : 255 - ink;
      return { w, h, n: 1, data: grey };
    }
    if (codec !== 'DCTDecode') return null;
    const info = Pictures.jpegInfo(data);
    if (!info || info.n === 4 || info.w * info.h > 120e6) return null;
    try { return await this.env.decode(data); } catch (e) { return null; }
  }

  // A tidy, unlocked copy of one file, for showing on screen.
  clean(id) {
    const doc = this.docs.get(id);
    const { out, root } = assemble(new Map([[id, doc]]), doc.pages().map((_, index) => ({ kind: 'page', file: id, index, turn: 0, place: null })), { fonts: this.fonts, comments: 'keep' });
    return out.finish(root, null);
  }

  // The strengths of one picture. Each is worked out only when the choice calls for it, and then
  // remembered: `steps` fills up as it goes, and `top` is the furthest this picture can be taken.
  ladder(fileId, pic, want) {
    const key = `${fileId}/${pic.num}/${Math.round(pic.dpi)}/${want.grey ? 'g' : ''}${want.mono ? 'm' : ''}${want.colour ? 'c' : ''}`;
    if (this.ladders.has(key)) return this.ladders.get(key);
    const doc = this.docs.get(fileId), { stream } = pic, raw = stream.raw, d = stream.dict;
    const bits = doc.get(d.get('BitsPerComponent')), cs = Pictures.colourSpace(doc, d.get('ColorSpace'));
    const out = { steps: [{ raw, dict: null, dpi: pic.dpi }], top: 0, grey: Boolean(cs ? cs.n === 1 && !cs.palette : d.get('ImageMask')), looked: true };
    this.ladders.set(key, out);
    const decode = doc.get(d.get('Decode')), plain = !Array.isArray(decode) || decode.every((v, i) => doc.get(v) === i % 2), { data, codec } = doc.open(stream);
    if (!codec && bits === 1 && cs && cs.n === 1 && !cs.palette && plain && !d.has('SMask')) {        // already black and white: fax coding loses nothing
      const row = (pic.w + 7) >> 3;
      if (data.length >= row * pic.h) {
        const packed = Pictures.encodeG4({ w: pic.w, h: pic.h, row, bits: data.slice(0, row * pic.h).map((v) => v ^ 255) });
        if (packed.length < raw.length) out.steps[0] = { raw: packed, dict: Engine.faxDict(pic.w, pic.h), dpi: pic.dpi };
      }
      return out;
    }
    if ((raw.length < 5000 && !want.grey) || d.has('Mask') || !plain || (codec && codec !== 'DCTDecode') || (codec && (!cs || cs.palette))) return out;
    const info = codec ? Pictures.jpegInfo(data) : null, extra = d.has('SMask');
    if (codec && (!info || info.n === 4 || info.w * info.h > 120e6)) return out;
    const must = want.mono || (want.grey && !out.grey), task = { w: pic.w, h: pic.h, dpi: pic.dpi, grey: want.grey, mono: want.mono && !extra, colour: want.colour };
    out.top = Shrink.LEVELS.length - 1;
    out.looked = !must;
    out.compute = async (levels) => {
      const job = { ...task, levels: levels.filter((l) => !out.steps[l] || (l === 0 && !out.looked)) };
      let made;
      try {
        if (codec && this.env.squeeze) made = await this.env.squeeze(data, job);
        else { const img = codec ? await this.env.decode(data) : Pictures.unpackRaw(doc, stream, data); made = img ? Engine.squeeze(img, job) : null; }
      } catch (e) { made = null; }
      out.looked = true;
      if (!made) { out.top = 0; return; }                 // cannot be opened after all: it goes in as it is
      out.faded = !out.grey && !made.colour && !want.grey && !want.mono;       // a faint tint went with it
      out.grey = !made.colour;
      if (made.fax) { out.steps = [{ raw: made.fax.raw, dict: Engine.faxDict(made.fax.w, made.fax.h), dpi: pic.dpi * made.fax.w / pic.w }]; out.top = 0; return; }
      for (const m of made.steps) {
        const dict = BringIn.imageDict(m.w, m.h, m.n);
        if (m.n === 3 && codec && d.get('ColorSpace') instanceof Ref) dict.set('ColorSpace', d.get('ColorSpace'));
        dict.set('Filter', N('DCTDecode'));
        if (extra) dict.set('SMask', d.get('SMask'));
        out.steps[m.level] = { raw: m.raw, dict, dpi: pic.dpi * m.w / pic.w };
      }
    };
    return out;
  }

  // The heavy part, free of everything else so that it can run on a spare worker.
  static squeeze(img, { w, h, dpi, grey, mono, colour, levels }) {
    const tint = img.n > 1 && (colour || Pictures.hasColour(img)) && !grey;
    if (mono && !tint && Pictures.looksLikeText(img)) {
      const k = Math.min(1, 300 / dpi), g = Pictures.resize(img, Math.round(w * k), Math.round(h * k), true);
      return { colour: false, fax: { raw: Pictures.encodeG4(Pictures.threshold(g)), w: g.w, h: g.h } };
    }
    const steps = [];
    let prev = null;
    for (const level of levels.slice().sort((a, b) => a - b)) {
      if (level === 0 && (!grey || img.n === 1)) continue;                          // 0 only changes when colour has to go
      const [tw, th] = level ? Shrink.target({ w, h, dpi }, level) : [w, h], from = prev && prev.w >= tw * 1.6 ? prev : img;
      const small = prev && prev.w === tw && prev.h === th ? prev : Pictures.resize(from, tw, th, !tint);
      prev = small;
      steps.push({ level, raw: Pictures.encodeJpeg(small, level ? Shrink.LEVELS[level][1] : 88, dpi * tw / w), w: tw, h: th, n: small.n });
    }
    return { colour: tint, steps };
  }

  static faxDict(w, h) {
    const d = BringIn.imageDict(w, h, 1, 1);
    d.set('Filter', N('CCITTFaxDecode'));
    d.set('DecodeParms', new Map([['K', -1], ['Columns', w], ['Rows', h]]));
    return d;
  }

  // Build one PDF from a job. Returns { bytes, report }.
  async build(job, only = null) {
    const lay = only && only.pages ? only : Plan.layout(job, only), { size } = job;
    const { out, root, info, lost } = assemble(this.docs, lay.pages, { fonts: this.fonts, outline: lay.outline, labels: lay.labels, title: (only && only.title) || job.title || '', comments: job.marks.comments });
    // Which pictures does the pack show, how big, and on whose pages?
    out.mergeTwins();
    const pics = new Map();
    lay.pages.forEach((p, i) => {
      if (p.kind !== 'page') return;
      const doc = this.docs.get(p.file), memo = out.memo.get(doc), look = this.looks.get(`${p.file}/${p.index}`), k = p.place ? p.place.scale : 1;
      for (const im of look.images) {
        const ref = im.num > 0 && memo ? memo.get(im.num) : null;
        if (!ref) continue;
        const key = out.find(ref.num), dpi = im.dpi / k;    // the same picture in two files counts once
        const e = pics.get(key) || { file: p.file, num: im.num, refs: new Set(), stream: im.stream, w: im.pw, h: im.ph, dpi: Infinity, area: 0, sections: new Set(), pages: [] };
        e.refs.add(ref.num); e.dpi = Math.min(e.dpi, dpi); e.area = Math.max(e.area, im.w * im.h * k * k / 1000); e.sections.add(p.section); e.pages.push(i);
        pics.set(key, e);
      }
    });
    const list = [...pics.values()], before = list.reduce((n, p) => n + p.stream.raw.length, 0);
    let bytes = out.finish(root, info);
    const plain = bytes.length, limit = size.limit || 0, want = { grey: Boolean(size.grey), mono: Boolean(size.mono), colour: Boolean(size.colour) };
    let colourLeft = 0, picked = list.map(() => 0), fits = !limit || plain <= limit, steps = null, level = 0;
    const must = size.mode === 'small' || want.grey || want.mono || (size.mode === 'limit' && !fits);
    if (must && list.length) {
      const room = (total) => total - (plain - before) - Math.round(total * 0.004), ladders = list.map((p) => this.ladder(p.file, p, want)), top = Shrink.LEVELS.length - 1;
      const work = async (jobs) => {                      // a few at a time: each one holds a whole picture open
        let next = 0, done = 0;
        const lane = async () => { while (next < jobs.length) { const [i, levels] = jobs[next++]; await ladders[i].compute(levels); done++; if (this.progress) await this.progress({ step: 'shrink', done, of: jobs.length }); } };
        await Promise.all(Array.from({ length: Math.min(this.env.lanes || 1, jobs.length) }, lane));
      };
      await work(ladders.flatMap((l, i) => (l.looked ? [] : [[i, [0]]])));
      const open = list.map((p, i) => i).filter((i) => ladders[i].top), probe = open.slice().sort((a, b) => list[b].stream.raw.length - list[a].stream.raw.length)[0];
      if (probe !== undefined) await work([[probe, Array.from({ length: top }, (_, l) => l + 1)]]);
      // One picture tried at every strength says roughly what the rest will come to, so only the
      // strengths near the answer are worked out for them.
      const guess = (i, l) => {
        const known = ladders[i].steps[l], like = ladders[probe], box = (k) => Shrink.target({ w: list[k].w, h: list[k].h, dpi: list[k].dpi }, l).reduce((n, v) => n * v, 1);
        return known ? known.raw.length : Math.min(ladders[i].steps[0].raw.length, Math.round(like.steps[l].raw.length * box(i) / box(probe)));
      };
      const choose = async (total) => {
        for (;;) {
          const inputs = list.map((p, i) => ({ sizes: Array.from({ length: ladders[i].top + 1 }, (_, l) => guess(i, l)), area: p.area, keep: [...p.sections].some((s) => size.keep.includes(s)) }));
          if (size.mode === 'small') { level = 5; picked = inputs.map((p) => Shrink.cheapest(p.sizes)[Math.min(p.keep ? Shrink.GENTLE : level, p.sizes.length - 1)]); } else if (total) { const c = Shrink.choose(inputs, room(total)); picked = c.pick; level = c.level; fits = c.fits; }
          const missing = picked.flatMap((l, i) => (ladders[i].steps[l] ? [] : [[i, l > 1 && !ladders[i].steps[l - 1] ? [l, l - 1] : [l]]]));
          if (!missing.length) return;
          await work(missing);
        }
      };
      steps = ladders;
      let total = size.mode === 'limit' && limit ? limit : 0;
      for (let tries = 0; tries < 4; tries++) {
        await choose(total);
        list.forEach((p, i) => {
          const s = steps[i].steps[picked[i]], dict = s.dict ? new Map([...s.dict].map(([k, v]) => [k, v instanceof Ref ? out.take(this.docs.get(p.file), v) : v])) : null;
          const was = out.take(this.docs.get(p.file), p.stream).dict;
          if (dict) for (const k of ['OC', 'Interpolate', 'Intent']) if (was.has(k)) dict.set(k, was.get(k));
          for (const n of p.refs) out.objs[n - 1] = new Stream(dict || was, s.raw);
        });
        out.mergeTwins();
        bytes = out.finish(root, info);
        if (size.mode === 'small') { fits = !limit || bytes.length <= limit; break; }
        if (!total || bytes.length <= limit || !fits) break;
        total -= bytes.length - limit + 2000;
      }
      colourLeft = ladders.filter((l) => !l.grey).length;
      if (limit) fits = bytes.length <= limit;
    }
    // Read the finished file back: what is reported is what is really in it.
    const check = new PdfDoc(bytes), made = check.pages();
    if (made.length !== lay.pages.length) throw new Error(`Expected ${lay.pages.length} pages and found ${made.length}`);
    const sections = new Map(job.sections.map((s) => [s.id, { before: 0, after: 0 }]));
    const weights = lay.pages.map(() => 0);
    list.forEach((p, i) => {
      const a = steps ? steps[i].steps[picked[i]].raw.length : p.stream.raw.length;
      for (const s of p.sections) { const e = sections.get(s); if (e) { e.before += p.stream.raw.length / p.sections.size; e.after += a / p.sections.size; } }
      for (const i2 of p.pages) weights[i2] += a / p.pages.length;
    });
    const rest = Math.max(0, bytes.length - weights.reduce((n, v) => n + v, 0));
    for (let i = 0; i < weights.length; i++) weights[i] += rest / weights.length;
    const shown = list.map((p, i) => {
      const s = steps ? steps[i].steps[picked[i]] : null;
      return { page: p.pages[0], section: [...p.sections][0], dpi: Math.round(s ? s.dpi : p.dpi), was: Math.round(p.dpi), level: picked[i], before: p.stream.raw.length, after: s ? s.raw.length : p.stream.raw.length, cover: p.area, faded: Boolean(s && s.dict && steps[i].faded), fax: Boolean(steps && !steps[i].top && steps[i].steps[0].dict) };
    });
    const scans = shown.filter((p) => p.cover > 120), found = {};
    lay.rows.forEach((r, i) => { const s = job.sections.filter((x) => x.pages.length && (!only || !only.section || x.id === only.section))[i]; const n = lay.pages.filter((p) => p.section === s.id && p.kind !== 'title').length, t = lay.pages.filter((p) => p.section === s.id && p.kind === 'title').length; found[s.id] = [r.number + t, r.number + t + n - 1]; });
    return {
      bytes,
      report: {
        bytes: bytes.length, plain, fits, colourLeft, lost, inColour: lay.pages.some((p) => p.kind === 'page' && this.looks.get(`${p.file}/${p.index}`).colour), level, pages: made.length, sizes: made.map((p) => { const w = p.box[2] - p.box[0], h = p.box[3] - p.box[1]; return (p.rotate % 180 ? [h, w] : [w, h]).map((v) => Core.round(v * p.unit, 1)); }),
        sections: Object.fromEntries([...sections].map(([k, v]) => [k, { before: Math.round(v.before), after: Math.round(v.after) }])), weights: weights.map(Math.round), pictures: shown,
        dpi: scans.length ? Math.min(...scans.map((p) => p.dpi)) : 0, changed: shown.filter((p) => p.after !== p.before).length, found, layout: lay.pages.map((p) => ({ kind: p.kind, section: p.section, file: p.file, index: p.index, turn: p.turn, crop: p.crop })),
      },
    };
  }
}
