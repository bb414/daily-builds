/* MODEL START */
/*
 * Háček model: reading word lists, checking them, marking typed answers,
 * scheduling reviews (FSRS-5) and summarising the slips you keep making.
 * No DOM access here, so the same code runs in the page and in Node tests.
 * The Python companion (companion/hacek/model.py) mirrors it line for line.
 */
const Hacek = (function () {
  'use strict';

  const VERSION = 1;

  // ---------------------------------------------------------------- basics

  function nfc(s) { return String(s == null ? '' : s).normalize('NFC'); }
  function stripMarks(s) { return nfc(s).normalize('NFD').replace(/\p{M}+/gu, '').normalize('NFC'); }
  function squash(s) { return nfc(s).replace(/[\s\u00a0\u2000-\u200b\u3000]+/g, ' ').trim(); }
  function lower(s) { return nfc(s).toLowerCase(); }
  function round6(x) { return Math.round(x * 1e6) / 1e6; }

  function utf8(str) { return new TextEncoder().encode(str); }
  function fnv1a(str) {
    let h = 0x811c9dc5;
    const b = utf8(str);
    for (let i = 0; i < b.length; i++) { h ^= b[i]; h = Math.imul(h, 0x01000193) >>> 0; }
    return h.toString(16).padStart(8, '0');
  }

  function dayNum(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ''));
    if (!m) return null;
    return Math.round(Date.UTC(+m[1], +m[2] - 1, +m[3]) / 86400000);
  }
  function dayStr(n) { return new Date(n * 86400000).toISOString().slice(0, 10); }
  function addDays(iso, n) { return dayStr(dayNum(iso) + n); }

  // Optimal string alignment distance (Damerau-Levenshtein with adjacent swaps).
  function editDistance(a, b) {
    const s = Array.from(a), t = Array.from(b);
    const n = s.length, m = t.length;
    if (!n) return m; if (!m) return n;
    const d = [];
    for (let i = 0; i <= n; i++) { d.push(new Array(m + 1).fill(0)); d[i][0] = i; }
    for (let j = 0; j <= m; j++) d[0][j] = j;
    for (let i = 1; i <= n; i++) {
      for (let j = 1; j <= m; j++) {
        const cost = s[i - 1] === t[j - 1] ? 0 : 1;
        d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost);
        if (i > 1 && j > 1 && s[i - 1] === t[j - 2] && s[i - 2] === t[j - 1]) d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1);
      }
    }
    return d[n][m];
  }

  // Letters grouped as base plus its marks, so "ř" and "r" line up one to one.
  function clusters(s) {
    const out = [];
    for (const ch of nfc(s).normalize('NFD')) {
      if (/\p{M}/u.test(ch) && out.length) out[out.length - 1] += ch; else out.push(ch);
    }
    return out.map(c => c.normalize('NFC'));
  }
  function marksOf(cluster) { return Array.from(cluster.normalize('NFD')).filter(c => /\p{M}/u.test(c)).join(''); }
  function baseOf(cluster) { return Array.from(cluster.normalize('NFD')).filter(c => !/\p{M}/u.test(c)).join(''); }

  const MARK_NAMES = {
    '\u030c': 'háček', '\u0301': 'čárka', '\u030a': 'kroužek', '\u0308': 'umlaut', '\u0302': 'vokáň',
    '\u0300': 'grave', '\u0304': 'macron', '\u0303': 'tilde', '\u0327': 'cedilla', '\u0328': 'ogonek',
    '\u0307': 'dot', '\u030b': 'double acute'
  };
  function markName(marks) { return Array.from(marks).map(m => MARK_NAMES[m] || 'accent').join(' + '); }

  // Czech alphabetical order: ch after h, and č ř š ž as letters of their own.
  const COLLATE = {
    cs: ['a', 'b', 'c', 'č', 'd', 'e', 'f', 'g', 'h', 'ch', 'i', 'j', 'k', 'l', 'm', 'n', 'o', 'p', 'q', 'r', 'ř', 's', 'š', 't', 'u', 'v', 'w', 'x', 'y', 'z', 'ž'],
    sk: ['a', 'ä', 'b', 'c', 'č', 'd', 'e', 'f', 'g', 'h', 'ch', 'i', 'j', 'k', 'l', 'm', 'n', 'o', 'ô', 'p', 'q', 'r', 's', 'š', 't', 'u', 'v', 'w', 'x', 'y', 'z', 'ž']
  };
  function collationKey(term, lang) {
    const order = COLLATE[lang] || COLLATE.cs;
    const s = lower(term);
    const parts = [];
    const cl = clusters(s);
    for (let i = 0; i < cl.length; i++) {
      let c = cl[i];
      if (c === 'c' && cl[i + 1] === 'h') { c = 'ch'; i++; }
      let idx = order.indexOf(c);
      if (idx < 0) idx = order.indexOf(baseOf(c));
      if (idx < 0) {
        const cp = c.codePointAt(0);
        parts.push(cp < 128 ? 'A' + c : 'Z' + c);
      } else parts.push(String.fromCharCode(97 + Math.floor(idx / 26)) + String.fromCharCode(97 + idx % 26));
    }
    return parts.join('') + '|' + s;
  }
  function compareTerms(a, b, lang) {
    const ka = collationKey(a, lang), kb = collationKey(b, lang);
    return ka < kb ? -1 : ka > kb ? 1 : 0;
  }

  // ---------------------------------------------------------------- bytes to text

  const BYTE_TABLES = {};
  function byteTable(enc) {
    if (BYTE_TABLES[enc]) return BYTE_TABLES[enc];
    const dec = new TextDecoder(enc);
    const bytes = new Uint8Array(128);
    for (let i = 0; i < 128; i++) bytes[i] = 128 + i;
    const chars = Array.from(dec.decode(bytes));
    const map = {};
    chars.forEach((ch, i) => { if (ch !== '\ufffd') map[ch] = 128 + i; });
    BYTE_TABLES[enc] = map;
    return map;
  }

  function letterScore(text) {
    let good = 0, bad = 0;
    for (const ch of text) {
      if ('ěščřžýáíéůúťďňľĺŕôäĚŠČŘŽÝÁÍÉŮÚŤĎŇĽĹŔÔÄ'.includes(ch)) good++;
      else if ('ÃÂÅÄ\u0102\u0139\u0164\u00c2'.includes(ch) || ch === '\ufffd' || (ch >= '\u0080' && ch <= '\u009f')) bad++;
    }
    return good - 3 * bad;
  }

  // Bytes from a file: byte order marks, UTF-16 (Excel "Unicode text"), UTF-8,
  // then the two Windows code pages a Czech or Slovak spreadsheet is likely to use.
  function decodeBytes(bytes) {
    const b = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
    if (b[0] === 0xef && b[1] === 0xbb && b[2] === 0xbf) return { text: new TextDecoder('utf-8').decode(b.subarray(3)), encoding: 'UTF-8 with BOM' };
    if (b[0] === 0xff && b[1] === 0xfe) return { text: new TextDecoder('utf-16le').decode(b.subarray(2)), encoding: 'UTF-16 (Excel Unicode text)' };
    if (b[0] === 0xfe && b[1] === 0xff) return { text: new TextDecoder('utf-16be').decode(b.subarray(2)), encoding: 'UTF-16 big-endian' };
    let zerosOdd = 0;
    for (let i = 1; i < Math.min(b.length, 400); i += 2) if (b[i] === 0) zerosOdd++;
    if (b.length > 8 && zerosOdd > Math.min(b.length, 400) / 4) return { text: new TextDecoder('utf-16le').decode(b), encoding: 'UTF-16 (no byte order mark)' };
    try {
      return { text: new TextDecoder('utf-8', { fatal: true }).decode(b), encoding: 'UTF-8' };
    } catch (e) {
      const a = new TextDecoder('windows-1250').decode(b);
      const w = new TextDecoder('windows-1252').decode(b);
      return letterScore(a) >= letterScore(w)
        ? { text: a, encoding: 'Windows-1250 (Central European)' }
        : { text: w, encoding: 'Windows-1252 (Western)' };
    }
  }

  // Text that was UTF-8 but got read as a Windows code page ("dÄ›kuji").
  function repairMojibake(text) {
    if (!/[ÃÄÅĂĹ][\u0080-\u02ff\u2010-\u203a]/.test(text)) return { text, repaired: false };
    for (const enc of ['windows-1252', 'windows-1250']) {
      const table = byteTable(enc);
      const out = [];
      let ok = true;
      for (const ch of text) {
        const cp = ch.codePointAt(0);
        if (cp < 128) out.push(cp);
        else if (table[ch] !== undefined) out.push(table[ch]);
        else if (cp < 256) out.push(cp);
        else { ok = false; break; }
      }
      if (!ok) continue;
      try {
        const fixed = new TextDecoder('utf-8', { fatal: true }).decode(new Uint8Array(out));
        if (letterScore(fixed) > letterScore(text)) return { text: fixed, repaired: true };
      } catch (e) { /* not that code page */ }
    }
    return { text, repaired: false };
  }

  // ---------------------------------------------------------------- HTML and tidying

  const ENTITIES = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ', ndash: '\u2013', mdash: '\u2014', hellip: '\u2026', laquo: '\u00ab', raquo: '\u00bb', bdquo: '\u201e', ldquo: '\u201c', rdquo: '\u201d', lsquo: '\u2018', rsquo: '\u2019' };
  function decodeEntities(s) {
    return s.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (m, e) => {
      if (e[0] === '#') {
        const cp = e[1] === 'x' || e[1] === 'X' ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
        return cp > 0 && cp < 0x110000 ? String.fromCodePoint(cp) : m;
      }
      const k = e.toLowerCase();
      return Object.prototype.hasOwnProperty.call(ENTITIES, k) ? ENTITIES[k] : m;
    });
  }
  // Anki and Pleco fields: HTML, [sound:] tags, private-use formatting characters.
  function cleanField(s) {
    let t = String(s == null ? '' : s);
    t = t.replace(/\[sound:[^\]]*\]/gi, ' ');
    t = t.replace(/<\s*(br|\/div|\/p|\/li)\s*\/?\s*>/gi, '; ');
    t = t.replace(/<[^>]*>/g, ' ');
    t = decodeEntities(t);
    t = t.replace(/[\ue000-\uf8ff]/g, ' ');
    t = t.replace(/[\u200b-\u200f\ufeff]/g, '');
    t = squash(t);
    t = t.replace(/\s*;\s*(;\s*)+/g, '; ').replace(/^[;\s]+|[;\s]+$/g, '');
    return t;
  }

  // ---------------------------------------------------------------- delimited text

  function parseDelimited(text, delim, quotes) {
    const useQuotes = quotes !== false;
    const rows = [];
    let row = [], field = '', inQ = false, line = 1, rowLine = 1, quotedStart = 0;
    for (let i = 0; i < text.length; i++) {
      const c = text[i];
      if (inQ) {
        if (c === '"') {
          if (text[i + 1] === '"') { field += '"'; i++; } else inQ = false;
          continue;
        }
        if (c === '\n') line++;
        if (c !== '\r') field += c;
        continue;
      }
      if (useQuotes && c === '"' && field.trim() === '') { inQ = true; field = ''; quotedStart = line; continue; }
      if (c === delim) { row.push(field); field = ''; continue; }
      if (c === '\r') continue;
      if (c === '\n') { row.push(field); rows.push({ line: rowLine, cells: row }); row = []; field = ''; line++; rowLine = line; continue; }
      field += c;
    }
    if (inQ) return { rows: parseDelimited(text, delim, false).rows, unclosed: quotedStart };
    if (field !== '' || row.length) { row.push(field); rows.push({ line: rowLine, cells: row }); }
    return { rows, unclosed: 0 };
  }

  function countOutside(line, d) {
    let n = 0, q = false;
    for (const c of line) { if (c === '"') q = !q; else if (c === d && !q) n++; }
    return n;
  }
  function sniffDelimiter(text) {
    const lines = text.split('\n').filter(l => l.trim() && !l.startsWith('#') && !l.startsWith('//')).slice(0, 40);
    if (!lines.length) return null;
    let best = null, bestScore = 0;
    for (const d of ['\t', ';', ',', '|']) {
      const counts = lines.map(l => countOutside(l, d));
      const withAny = counts.filter(c => c > 0);
      if (!withAny.length) continue;
      const freq = {};
      withAny.forEach(c => { freq[c] = (freq[c] || 0) + 1; });
      const mode = Math.max(...Object.values(freq));
      const score = (withAny.length / lines.length) * (mode / withAny.length) * (d === '\t' ? 1.3 : d === ';' ? 1.1 : 1);
      if (score > bestScore) { bestScore = score; best = d; }
    }
    return bestScore >= 0.45 ? best : null;
  }

  // ---------------------------------------------------------------- pinyin

  const SYLLABLES = new Set(('a ai an ang ao ba bai ban bang bao bei ben beng bi bian biao bie bin bing bo bu ca cai can cang cao ce cen ceng cha chai chan chang chao che chen cheng chi chong chou chu chua chuai chuan chuang chui chun chuo ci cong cou cu cuan cui cun cuo da dai dan dang dao de dei den deng di dia dian diao die ding diu dong dou du duan dui dun duo e ei en eng er fa fan fang fei fen feng fo fou fu ga gai gan gang gao ge gei gen geng gong gou gu gua guai guan guang gui gun guo ha hai han hang hao he hei hen heng hm hng hong hou hu hua huai huan huang hui hun huo ji jia jian jiang jiao jie jin jing jiong jiu ju juan jue jun ka kai kan kang kao ke kei ken keng kong kou ku kua kuai kuan kuang kui kun kuo la lai lan lang lao le lei leng li lia lian liang liao lie lin ling liu lo long lou lu luan lun luo lü lüe m ma mai man mang mao me mei men meng mi mian miao mie min ming miu mo mou mu n na nai nan nang nao ne nei nen neng ng ni nian niang niao nie nin ning niu nong nou nu nuan nun nuo nü nüe o ou pa pai pan pang pao pei pen peng pi pian piao pie pin ping po pou pu qi qia qian qiang qiao qie qin qing qiong qiu qu quan que qun ran rang rao re ren reng ri rong rou ru rua ruan rui run ruo sa sai san sang sao se sen seng sha shai shan shang shao she shei shen sheng shi shou shu shua shuai shuan shuang shui shun shuo si song sou su suan sui sun suo ta tai tan tang tao te tei teng ti tian tiao tie ting tong tou tu tuan tui tun tuo wa wai wan wang wei wen weng wo wu xi xia xian xiang xiao xie xin xing xiong xiu xu xuan xue xun ya yan yang yao ye yi yin ying yo yong you yu yuan yue yun za zai zan zang zao ze zei zen zeng zha zhai zhan zhang zhao zhe zhei zhen zheng zhi zhong zhou zhu zhua zhuai zhuan zhuang zhui zhun zhuo zi zong zou zu zuan zui zun zuo').split(' '));
  const TONE_MARKS = { '\u0304': 1, '\u0301': 2, '\u030c': 3, '\u0300': 4 };
  const TONE_CHAR = { 1: '\u0304', 2: '\u0301', 3: '\u030c', 4: '\u0300' };

  function validBase(base) {
    if (SYLLABLES.has(base)) return true;
    return base.length > 1 && base.endsWith('r') && base !== 'er' && SYLLABLES.has(base.slice(0, -1));
  }
  // One written syllable to {base, tone}: tone 1-4, 5 for neutral, null if not marked.
  function splitTone(sub) {
    let tone = null, marks = 0;
    let base = '';
    for (const ch of nfc(sub).normalize('NFD')) {
      if (TONE_MARKS[ch]) { tone = TONE_MARKS[ch]; marks++; } else base += ch;
    }
    base = base.normalize('NFC');
    return { base, tone, marks };
  }
  function prepPinyin(s) {
    return nfc(s).toLowerCase().replace(/u:/g, 'ü').replace(/v/g, 'ü').replace(/[\u2019\u2018`]/g, "'");
  }
  function segmentChunk(chunk) {
    const chars = Array.from(chunk);
    const n = chars.length;
    const best = new Array(n + 1).fill(null);
    best[0] = { cost: 0, prev: -1 };
    for (let i = 0; i < n; i++) {
      if (!best[i]) continue;
      for (let j = i + 1; j <= Math.min(n, i + 8); j++) {
        const sub = chars.slice(i, j).join('');
        const info = splitTone(sub);
        if (info.marks > 1 || !validBase(info.base)) continue;
        const cost = best[i].cost + 1 + (i > 0 && /^[aoe]/.test(info.base) ? 1 : 0);
        if (!best[j] || cost < best[j].cost) best[j] = { cost, prev: i };
      }
    }
    if (!best[n]) return null;
    const cuts = [];
    for (let j = n; j > 0; j = best[j].prev) cuts.unshift([best[j].prev, j]);
    return cuts.map(([a, b]) => chars.slice(a, b).join(''));
  }
  // Pinyin in any of the forms people type: nǐ hǎo, ni3hao3, nihao, Bei3jing1, lü4 / lv4 / lu:4, yidianr.
  function parsePinyin(text) {
    const raw = String(text || '');
    const caps = [];
    const s = prepPinyin(raw);
    const syllables = [];
    const bad = [];
    const words = s.split(/[\s,;.!?·\-–]+/).filter(Boolean);
    const rawWords = nfc(raw).split(/[\s,;.!?·\-–]+/).filter(Boolean);
    words.forEach((word, wi) => {
      const rw = rawWords[wi] || '';
      const pieces = word.split("'").filter(Boolean);
      let first = true;
      for (const piece of pieces) {
        const re = /([^0-9]+)([0-5]?)/g;
        let m;
        while ((m = re.exec(piece))) {
          const letters = m[1];
          const digit = m[2];
          const prevSy = syllables[syllables.length - 1];
          if (letters === 'r' && prevSy && prevSy.word === wi && validBase(prevSy.base + 'r')) { prevSy.base += 'r'; continue; }
          const segs = segmentChunk(letters);
          if (!segs) { bad.push(letters); continue; }
          segs.forEach((seg, k) => {
            const info = splitTone(seg);
            let tone = info.tone;
            if (k === segs.length - 1 && digit !== '') tone = digit === '0' || digit === '5' ? 5 : +digit;
            syllables.push({ base: info.base, tone, word: wi, start: first });
            first = false;
          });
        }
      }
      caps.push(/^\p{Lu}/u.test(rw));
    });
    syllables.forEach(sy => { sy.cap = caps[sy.word] && sy.start; });
    return { syllables, bad, ok: bad.length === 0 && syllables.length > 0 };
  }
  function looksLikePinyin(text) {
    const t = squash(text);
    if (!t || /[^a-zA-Z0-9\s'’:üÜāáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜĀÁǍÀĒÉĚÈĪÍǏÌŌÓǑÒŪÚǓÙ\-]/.test(t)) return false;
    const p = parsePinyin(t);
    if (!p.ok) return false;
    const toned = p.syllables.filter(x => x.tone).length;
    return toned > 0 || /\d/.test(t);
  }
  function markVowelIndex(base) {
    const stem = base.length > 1 && base.endsWith('r') && base !== 'er' && !SYLLABLES.has(base) ? base.slice(0, -1) : base;
    const ch = Array.from(stem);
    let i = ch.indexOf('a');
    if (i < 0) i = ch.indexOf('e');
    if (i < 0 && stem.includes('ou')) i = ch.indexOf('o');
    if (i < 0) { for (let k = ch.length - 1; k >= 0; k--) if ('iouü'.includes(ch[k])) { i = k; break; } }
    if (i < 0) for (let k = ch.length - 1; k >= 0; k--) if ('mn'.includes(ch[k])) { i = k; break; }
    return i;
  }
  function syllableWithMark(base, tone) {
    const ch = Array.from(base);
    if (tone >= 1 && tone <= 4) {
      const i = markVowelIndex(base);
      if (i >= 0) ch[i] = (ch[i] + TONE_CHAR[tone]).normalize('NFC');
    }
    return ch.join('');
  }
  function joinSyllables(syllables, render) {
    const words = [];
    syllables.forEach((sy, idx) => {
      let piece = render(sy);
      if (sy.cap) piece = piece.charAt(0).toUpperCase() + piece.slice(1);
      if (!words.length || sy.word !== syllables[idx - 1].word) words.push(piece);
      else words[words.length - 1] += (/^[aoeāáǎàēéěèōóǒò]/.test(piece) ? "'" : '') + piece;
    });
    return words.join(' ');
  }
  function pinyinMarks(text) {
    const p = parsePinyin(text);
    if (!p.ok) return nfc(text);
    return joinSyllables(p.syllables, sy => syllableWithMark(sy.base, sy.tone));
  }
  function pinyinNumbers(text) {
    const p = parsePinyin(text);
    if (!p.ok) return nfc(text);
    return p.syllables.map(sy => (sy.cap ? sy.base.charAt(0).toUpperCase() + sy.base.slice(1) : sy.base) + (sy.tone ? String(sy.tone) : '')).join(' ');
  }

  // ---------------------------------------------------------------- languages

  const CS_ONLY = 'ěřůĚŘŮ', SK_ONLY = 'äôľĺŕÄÔĽĹŔ', SHARED = 'áčďéíňóšťúýžÁČĎÉÍŇÓŠŤÚÝŽ';
  const CJK = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/;
  const CJK_G = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/g;
  const LANGS = {
    cs: { name: 'Czech', names: ['czech', 'cestina', 'cesky', 'cz', 'cs', 'cesky jazyk'] },
    sk: { name: 'Slovak', names: ['slovak', 'slovencina', 'slovensky', 'sk', 'slovenstina'] },
    zh: { name: 'Mandarin', names: ['chinese', 'chinese (simplified)', 'chinese (traditional)', 'mandarin', 'hanzi', 'characters', 'simplified', 'traditional', 'zhongwen', 'zh', '中文', '汉字', 'cinstina'] },
    en: { name: 'English', names: ['english', 'anglicky', 'anglictina', 'en', 'anglictina/english'] },
    de: { name: 'German', names: ['german', 'deutsch', 'nemecky', 'nemcina', 'de'] },
    fr: { name: 'French', names: ['french', 'francais', 'francouzsky', 'fr'] },
    es: { name: 'Spanish', names: ['spanish', 'espanol', 'spanelsky', 'es'] },
    it: { name: 'Italian', names: ['italian', 'italiano', 'it'] },
    pl: { name: 'Polish', names: ['polish', 'polski', 'polsky', 'pl'] },
    ru: { name: 'Russian', names: ['russian', 'rusky', 'ru'] },
    uk: { name: 'Ukrainian', names: ['ukrainian', 'uk'] },
    hu: { name: 'Hungarian', names: ['hungarian', 'magyar', 'madarsky', 'hu'] },
    pt: { name: 'Portuguese', names: ['portuguese', 'portugues', 'pt'] },
    ja: { name: 'Japanese', names: ['japanese', 'ja'] },
    xx: { name: 'Other', names: [] }
  };
  function langName(code) { return (LANGS[code] || LANGS.xx).name; }
  function langFromName(name) {
    const raw = lower(stripMarks(squash(name)));
    const k = raw.replace(/[^a-z()/ \u4e00-\u9fff]/g, '').trim();
    for (const code of Object.keys(LANGS)) if (LANGS[code].names.includes(k)) return code;
    // Codes with a region: zh-CN, zh_Hans, cs-CZ, sk-SK.
    const m = /^([a-z]{2})[-_][a-z]{2,4}$/.exec(raw.trim());
    if (m && LANGS[m[1]] && m[1] !== 'xx') return m[1];
    return null;
  }
  function letterSignals(text) {
    const t = nfc(text);
    let cs = 0, sk = 0, shared = 0, cjk = 0;
    for (const ch of t) {
      if (CS_ONLY.includes(ch)) cs++;
      else if (SK_ONLY.includes(ch)) sk++;
      else if (SHARED.includes(ch)) shared++;
      else if (CJK.test(ch)) cjk++;
    }
    return { cs, sk, shared, cjk };
  }
  function guessLang(text) {
    const s = letterSignals(text);
    if (s.cjk) return 'zh';
    if (s.cs && !s.sk) return 'cs';
    if (s.sk && !s.cs) return 'sk';
    if (s.cs && s.sk) return s.cs >= s.sk ? 'cs' : 'sk';
    return null;
  }
  const EN_WORDS = new Set('the a an to of and or in on at for with is are be it this that you your my his her we they i me not do does have has go come what where when who how why which there here very good bad big small new old day time year one two three please thank thanks hello goodbye yes no man woman child water food house work'.split(' '));
  function englishScore(text) {
    const t = lower(stripMarks(text));
    if (!t || CJK.test(text)) return 0;
    const sig = letterSignals(text);
    if (sig.cs || sig.sk || sig.shared) return 0;
    const words = t.split(/[^a-z']+/).filter(Boolean);
    if (!words.length) return 0;
    const hits = words.filter(w => EN_WORDS.has(w)).length;
    return 0.4 + 0.6 * hits / words.length;
  }
  function targetScore(text) {
    const s = letterSignals(text);
    return s.cjk ? 3 : (s.cs + s.sk) * 1.5 + s.shared;
  }

  // ---------------------------------------------------------------- reading sources

  const PINYIN_ONLY = 'āēīōūǖǎǐǒǔǚàèìòùǜĀĒĪŌŪǍǏǑǓÀÈÌÒÙ';
  function hasPinyinOnlyMarks(t) { for (const ch of nfc(t)) if (PINYIN_ONLY.includes(ch)) return true; return false; }

  const GRAMMAR = new Set(['m', 'f', 'n', 'ž', 's', 'mn', 'pl', 'sg', 'pf', 'impf', 'dok', 'nedok', 'adj', 'adv', 'v', 'vb', 'prep', 'pron', 'conj', 'num', 'interj', 'živ', 'neživ', 'anim', 'inanim', 'perf', 'imperf', 'noun', 'verb', 'pomn', 'mask', 'fem', 'neut']);
  function isGrammarList(inner) {
    const toks = lower(inner).split(/[\s,;/]+/).map(x => x.replace(/\.+$/, '')).filter(Boolean);
    return toks.length > 0 && toks.length <= 4 && toks.every(t => GRAMMAR.has(t));
  }
  // "kniha (f.)", "dělat [impf]", "hrad, m." -> term plus grammar note
  function splitGrammar(term) {
    let t = squash(term);
    const notes = [];
    for (let guard = 0; guard < 3; guard++) {
      let m = /^(.*\S)\s*[([]([^()[\]]{1,24})[)\]]\s*$/.exec(t);
      if (m && isGrammarList(m[2])) { notes.unshift(squash(m[2])); t = m[1].replace(/[,;]\s*$/, ''); continue; }
      m = /^(.*\S),\s*([a-zžA-Z. ]{1,14}\.)$/.exec(t);
      if (m && isGrammarList(m[2])) { notes.unshift(squash(m[2])); t = m[1]; continue; }
      break;
    }
    return { term: t, grammar: notes.join('; ') };
  }

  const HEADER_ROLES = [
    ['reading', ['pinyin', 'reading', 'pronunciation', 'romanisation', 'romanization', 'vyslovnost', 'transcription', 'zhuyin', '拼音', 'výslovnost', 'pinyin with tones', 'pinyin (tone numbers)']],
    ['meaning', ['meaning', 'definition', 'definitions', 'translation', 'back', 'preklad', 'vyznam', 'gloss', 'answer', 'definice', '意思', '释义', '英文', '翻译', '解释', 'english meaning', 'meaning in english', 'english translation']],
    ['notes', ['notes', 'note', 'example', 'examples', 'sentence', 'comment', 'comments', 'poznamka', 'poznamky', 'priklad', 'grammar', 'gender', 'info', 'context', 'usage', 'extra', 'hint']],
    ['tags', ['tags', 'tag', 'lesson', 'lekce', 'topic', 'tema', 'category', 'kategorie', 'unit', 'chapter', 'deck', 'set', 'list', 'group', 'skupina', 'week', 'kapitola']],
    ['term', ['term', 'word', 'front', 'slovo', 'vyraz', 'phrase', 'fraze', 'question', 'target', 'foreign', 'vocab', 'vocabulary', 'headword', 'slovicko', 'slovicka', 'simplified', '生词', '词语', '单词', '词汇']],
    ['lang', ['language', 'lang', 'jazyk']],
    ['ignore', ['id', 'guid', 'date', 'added', 'date added', 'created', 'last reviewed', 'last seen', '#', 'no', 'no.', 'number', 'cislo', 'score', 'stars', 'starred', 'status', 'due', 'interval', 'ease', 'reps', 'lapses', 'source', 'datum', 'pridano']]
  ];
  function headerRole(cell) {
    const k = lower(stripMarks(squash(cell))).replace(/[_*]+/g, ' ').replace(/\s*\(.*\)\s*$/, '').trim();
    if (!k) return null;
    for (const [role, names] of HEADER_ROLES) if (names.includes(k) || names.includes(lower(squash(cell)))) return { role };
    // "Czech word", "English meaning", "Slovak phrase"
    const parts = k.split(/\s+/);
    if (parts.length === 2) {
      const pl = langFromName(parts[0]);
      if (pl && pl !== 'en' && ['word', 'words', 'term', 'phrase', 'vocab'].includes(parts[1])) return { role: 'term', lang: pl };
      if (pl === 'en' && ['meaning', 'translation', 'definition', 'word', 'gloss'].includes(parts[1])) return { role: 'meaning', lang: 'en' };
    }
    const lang = langFromName(k) || langFromName(lower(squash(cell)));
    if (lang === 'en') return { role: 'meaning', lang: 'en' };
    if (lang) return { role: 'term', lang };
    return null;
  }

  function columnStats(rows, col) {
    let n = 0, cjk = 0, pin = 0, tgt = 0, eng = 0, len = 0;
    const distinct = new Set();
    for (const r of rows) {
      const v = squash(r[col] || '');
      if (!v) continue;
      n++; len += v.length; distinct.add(v);
      if (CJK.test(v)) cjk++;
      else if (looksLikePinyin(v)) pin++;
      tgt += targetScore(v) > 0 ? 1 : 0;
      eng += englishScore(v);
    }
    return { n, cjk: n ? cjk / n : 0, pin: n ? pin / n : 0, tgt: n ? tgt / n : 0, eng: n ? eng / n : 0, len: n ? len / n : 0, distinct: n ? distinct.size / n : 1 };
  }

  // Decide what each column holds, from its header if it has one, otherwise from what is in it.
  function mapColumns(header, rows, width) {
    const roles = new Array(width).fill(null).map(() => ({ role: 'ignore', lang: null, from: 'content' }));
    if (header) {
      header.forEach((h, i) => { const r = headerRole(h); if (r && i < width) roles[i] = { role: r.role, lang: r.lang || null, from: 'header' }; });
      const terms = roles.filter(r => r.role === 'term');
      if (terms.length > 1) {
        // Two language columns, e.g. "Czech" and "Chinese": keep the first, the rest become notes.
        terms.slice(1).forEach(r => { r.role = 'notes'; });
      }
    }
    const stats = [];
    for (let c = 0; c < width; c++) stats.push(columnStats(rows, c));
    const free = c => roles[c].role === 'ignore' && roles[c].from !== 'header' && stats[c].n > 0;
    const pick = (fn, min) => {
      let best = -1, score = min;
      for (let c = 0; c < width; c++) if (free(c) && fn(stats[c]) > score) { score = fn(stats[c]); best = c; }
      return best;
    };
    if (!roles.some(r => r.role === 'term')) {
      let c = pick(s => s.cjk, 0.5);
      if (c >= 0) roles[c] = { role: 'term', lang: 'zh', from: 'content' };
    }
    if (!roles.some(r => r.role === 'reading')) {
      const c = pick(s => s.pin, 0.5);
      if (c >= 0) roles[c] = { role: 'reading', lang: null, from: 'content' };
    }
    if (!roles.some(r => r.role === 'term')) {
      let c = pick(s => s.tgt - s.eng * 0.5, 0.15);
      if (c < 0) for (let k = 0; k < width; k++) if (free(k)) { c = k; break; }
      if (c >= 0) roles[c] = { role: 'term', lang: null, from: 'content' };
    }
    if (!roles.some(r => r.role === 'meaning')) {
      let c = pick(s => s.eng + 0.01, 0.05);
      if (c < 0) for (let k = 0; k < width; k++) if (free(k)) { c = k; break; }
      if (c >= 0) roles[c] = { role: 'meaning', lang: null, from: 'content' };
    }
    if (!roles.some(r => r.role === 'tags')) {
      for (let c = 0; c < width; c++) if (free(c) && rows.length >= 5 && stats[c].distinct <= 0.3 && stats[c].len <= 30) { roles[c] = { role: 'tags', lang: null, from: 'content' }; break; }
    }
    for (let c = 0; c < width; c++) if (free(c)) roles[c] = { role: 'notes', lang: null, from: 'content' };
    // A list written English first ("Thursday, čtvrtek"): swap the word and meaning columns.
    let swapped = false;
    const ti = roles.findIndex(r => r.role === 'term'), mi = roles.findIndex(r => r.role === 'meaning');
    if (ti >= 0 && mi >= 0 && roles[ti].from === 'content' && roles[mi].from === 'content') {
      const st = stats[ti], sm = stats[mi];
      const tScore = st.cjk * 3 + st.tgt - st.eng, mScore = sm.cjk * 3 + sm.tgt - sm.eng;
      if (mScore > tScore + 0.2) {
        const tmp = roles[ti]; roles[ti] = roles[mi]; roles[mi] = tmp;
        if (sm.cjk >= 0.5) roles[mi].lang = 'zh';
        swapped = true;
      }
    }
    return { roles, swapped };
  }

  function isHeaderRow(cells) {
    const hits = cells.filter(c => headerRole(c)).length;
    return hits >= 1 && hits >= Math.min(2, cells.filter(c => squash(c)).length);
  }

  function entriesFromTable(rows, opts) {
    // rows: [{line, cells}]
    const problems = [];
    const data = rows.filter(r => r.cells.some(c => squash(c)));
    if (!data.length) return { entries: [], problems, columns: [], swapped: false, header: null, joined: 0 };
    let header = null;
    if (isHeaderRow(data[0].cells)) header = data.shift().cells;
    const width = Math.max(header ? header.length : 0, ...data.map(r => r.cells.length));
    const cleanRows = data.map(r => r.cells.map(cleanField));
    let mapped = mapColumns(header, cleanRows, width);
    if (opts && opts.roles) mapped = { roles: opts.roles.map(r => Object.assign({ from: 'you' }, r)), swapped: false };
    const roles = mapped.roles;
    const idx = role => roles.map((r, i) => (r.role === role ? i : -1)).filter(i => i >= 0);
    const ti = idx('term')[0], mi = idx('meaning')[0], ri = idx('reading')[0];
    const li = idx('lang')[0];
    const twoCols = !header && width >= 3 && ti === 0 && mi === 1 && opts && opts.joinExtra;
    const entries = [];
    let joined = 0;
    data.forEach((r, k) => {
      const cells = cleanRows[k];
      let term = ti === undefined ? '' : cells[ti] || '';
      let meaning = mi === undefined ? '' : cells[mi] || '';
      if (twoCols && cells.length > 2) meaning = cells.slice(1).filter(Boolean).join(', ');
      if (header && opts && opts.joinExtra && mi === header.length - 1 && cells.length > header.length && cells.slice(header.length).some(Boolean)) {
        // An unquoted comma split the meaning: "to do, to make" became two cells.
        meaning = cells.slice(mi).filter(Boolean).join(', ');
        joined++;
      }
      const reading = ri === undefined ? '' : cells[ri] || '';
      const notes = idx('notes').map(i => cells[i]).filter(Boolean).join('; ');
      // A lesson column holding bare numbers ("Lekce: 4") becomes "Lekce 4".
      const tags = idx('tags').flatMap(i => splitTags(cells[i]).map(t => (/^\d{1,3}$/.test(t) && header && squash(header[i] || '') ? squash(header[i]) + ' ' + t : t)));
      const lang = (li !== undefined && langFromName(cells[li] || '')) || (ti !== undefined && roles[ti].lang) || null;
      if (!term && !meaning) return;
      if (!term) { problems.push({ line: r.line, reason: 'No word in the word column', text: r.cells.join(' | ') }); return; }
      if (!meaning) { problems.push({ line: r.line, reason: 'No meaning given for "' + term + '"', text: r.cells.join(' | ') }); return; }
      entries.push({ term, meaning, reading, notes, tags, lang, line: r.line });
    });
    const columns = roles.slice(0, header ? Math.max(header.length, 1) : width).map((r, i) => ({ index: i, header: header ? squash(header[i] || '') : '', role: r.role, lang: r.lang, from: r.from }));
    return { entries, problems, columns, swapped: mapped.swapped, header, joined };
  }

  function splitTags(s) {
    return squash(s || '').split(/\s*[,;]\s*/).map(t => t.replace(/^#/, '').trim()).filter(Boolean);
  }

  function readAnki(text) {
    const lines = text.split('\n');
    const meta = {};
    let start = 0;
    while (start < lines.length && lines[start].startsWith('#')) {
      const m = /^#([a-z ]+):(.*)$/i.exec(lines[start].replace(/\r$/, ''));
      if (m) meta[m[1].trim().toLowerCase()] = m[2].trim();
      start++;
    }
    const sepNames = { tab: '\t', comma: ',', semicolon: ';', pipe: '|', space: ' ', colon: ':' };
    const sepRaw = meta.separator || 'tab';
    const sep = sepNames[sepRaw.toLowerCase()] || sepRaw.charAt(0) || '\t';
    const body = lines.slice(start).join('\n');
    const parsed = parseDelimited(body, sep);
    const col = k => (meta[k] ? parseInt(meta[k], 10) - 1 : -1);
    const special = { tags: col('tags column'), notetype: col('notetype column'), deck: col('deck column'), guid: col('guid column') };
    const skip = new Set(Object.values(special).filter(i => i >= 0));
    const entries = [], problems = [];
    let html = 0;
    const deckTag = meta.deck ? meta.deck.split('::').pop() : '';
    const deckLang = meta.deck ? langFromName(meta.deck.split('::')[0]) : null;
    const fieldsPerRow = parsed.rows.map(r => r.cells.filter((c, i) => !skip.has(i)));
    // Pick a reading column if one of the extra fields is pinyin on most rows.
    let readingIdx = -1;
    const width = Math.max(0, ...fieldsPerRow.map(f => f.length));
    for (let c = 2; c < width; c++) {
      const vals = fieldsPerRow.map(f => cleanField(f[c] || '')).filter(Boolean);
      if (vals.length && vals.filter(looksLikePinyin).length / vals.length >= 0.6) { readingIdx = c; break; }
    }
    if (readingIdx < 0 && width >= 2) {
      const vals = fieldsPerRow.map(f => cleanField(f[1] || '')).filter(Boolean);
      if (vals.length && vals.filter(looksLikePinyin).length / vals.length >= 0.6 && width >= 3) readingIdx = 1;
    }
    parsed.rows.forEach((r, k) => {
      const f = fieldsPerRow[k];
      if (!f.some(c => squash(c))) return;
      if (f.some(c => /<[a-z/][^>]*>|&[a-z]+;|\[sound:/i.test(c))) html++;
      const clean = f.map(cleanField);
      let term = clean[0] || '';
      let rest = clean.slice(1);
      let reading = '';
      if (readingIdx >= 1) { reading = clean[readingIdx] || ''; rest = clean.filter((x, i) => i !== 0 && i !== readingIdx); }
      const meaning = rest[0] || '';
      const notes = rest.slice(1).filter(Boolean).join('; ');
      const tags = [];
      if (special.tags >= 0) tags.push(...squash(r.cells[special.tags] || '').split(/\s+/).filter(Boolean).map(t => t.replace(/_/g, ' ').split('::').pop()));
      let lang = deckLang;
      if (special.deck >= 0) {
        const d = squash(r.cells[special.deck] || '');
        if (d) { tags.push(d.split('::').pop()); lang = langFromName(d.split('::')[0]) || lang; }
      } else if (deckTag) tags.push(deckTag);
      if (!term) { problems.push({ line: start + r.line, reason: 'Empty front field', text: f.join(' | ') }); return; }
      if (!meaning) { problems.push({ line: start + r.line, reason: 'Empty back field for "' + term + '"', text: f.join(' | ') }); return; }
      entries.push({ term, meaning, reading, notes, tags: Array.from(new Set(tags)), lang, line: start + r.line });
    });
    return { entries, problems, html, meta };
  }

  function readPleco(text) {
    const entries = [], problems = [];
    let tag = '', trad = 0;
    text.split('\n').forEach((raw, i) => {
      const line = raw.replace(/\r$/, '');
      if (!line.trim()) return;
      if (line.startsWith('//')) { tag = squash(line.replace(/^\/+/, '').split('/').pop()); return; }
      const f = line.split('\t');
      if (f.length < 2) { problems.push({ line: i + 1, reason: 'Expected headword, pinyin and definition separated by tabs', text: line }); return; }
      let head = squash(f[0]);
      const m = /^([^[\]]+)\[([^[\]]+)\]$/.exec(head);
      let notes = '';
      if (m) { head = m[1].trim(); if (m[2].trim() !== head) { notes = 'Traditional: ' + m[2].trim(); trad++; } }
      const reading = squash(f[1]);
      const meaning = cleanField(f.slice(2).join(' '));
      if (!meaning) { problems.push({ line: i + 1, reason: 'No definition for ' + head, text: line }); return; }
      entries.push({ term: head, reading, meaning, notes, tags: tag ? [tag] : [], lang: 'zh', line: i + 1 });
    });
    return { entries, problems, trad };
  }

  // Pleco's XML flashcard export: <plecoflash><cards><card><entry><headword charset="sc">...</headword>
  // <pron type="hypy">ni3hao3</pron><defn>...</defn></entry><catassign category="HSK 1"/></card>
  function readPlecoXml(text) {
    const entries = [], problems = [];
    let n = 0, trad = 0;
    const cardRe = /<card\b[^>]*>([\s\S]*?)<\/card>/g;
    let m;
    while ((m = cardRe.exec(text))) {
      n++;
      const inner = m[1];
      let sc = '', tc = '';
      const hwRe = /<headword\b([^>]*)>([\s\S]*?)<\/headword>/g;
      let h;
      while ((h = hwRe.exec(inner))) {
        const cs = /charset="([^"]*)"/.exec(h[1]);
        const v = squash(xmlText(h[2]));
        if (cs && cs[1] === 'tc') { if (!tc) tc = v; } else if (!sc) sc = v;
      }
      const pron = squash(xmlText((/<pron\b[^>]*>([\s\S]*?)<\/pron>/.exec(inner) || [])[1] || ''));
      const defn = cleanField(xmlText((/<defn\b[^>]*>([\s\S]*?)<\/defn>/.exec(inner) || [])[1] || '').replace(/\n+/g, '; '));
      const cats = [];
      const catRe = /<catassign\b[^>]*category="([^"]*)"/g;
      let c;
      while ((c = catRe.exec(inner))) cats.push(squash(decodeEntities(c[1]).split('/').pop()));
      const term = sc || tc;
      if (!term) { problems.push({ line: n, reason: 'Card ' + n + ' has no headword', text: squash(xmlText(inner)).slice(0, 60) }); continue; }
      if (!defn) { problems.push({ line: n, reason: 'No definition for ' + term, text: term }); continue; }
      if (tc && tc !== term) trad++;
      entries.push({ term, reading: pron, meaning: defn, notes: tc && tc !== term ? 'Traditional: ' + tc : '', tags: cats.filter(Boolean), lang: 'zh', line: n });
    }
    return { entries, problems, trad };
  }

  function readPhrasebook(rows) {
    const entries = [], problems = [];
    const counts = {};
    rows.forEach(r => [0, 1].forEach(i => { const l = langFromName(r.cells[i] || ''); if (l && l !== 'en') counts[l] = (counts[l] || 0) + 1; }));
    rows.forEach(r => {
      const [a, b, x, y] = r.cells.map(c => cleanField(c || ''));
      const la = langFromName(a), lb = langFromName(b);
      if (!la || !lb) { if (r.cells.some(c => squash(c))) problems.push({ line: r.line, reason: 'Expected: from-language, to-language, text, translation', text: r.cells.join(' | ') }); return; }
      if (!x || !y) { problems.push({ line: r.line, reason: 'Missing text or translation', text: r.cells.join(' | ') }); return; }
      if (la === 'en' && lb !== 'en') entries.push({ term: y, meaning: x, reading: '', notes: '', tags: ['Google Translate'], lang: lb, line: r.line });
      else if (lb === 'en' && la !== 'en') entries.push({ term: x, meaning: y, reading: '', notes: '', tags: ['Google Translate'], lang: la, line: r.line });
      else if (la !== 'en' && lb !== 'en') entries.push({ term: y, meaning: x, reading: '', notes: langName(la) + ' original', tags: ['Google Translate'], lang: lb, line: r.line });
      else problems.push({ line: r.line, reason: 'Both sides are English', text: r.cells.join(' | ') });
    });
    return { entries, problems };
  }

  const NOTE_SEPS = [/\t/, /\s+=+\s+|=/, /\s+(?:->|=>|→)\s+|->|→/, /\s+[-\u2013\u2014]+\s+/, /\s*:\s+/];
  function readNotebook(text) {
    const entries = [], problems = [];
    let tag = '', numbered = 0, lang = null;
    const heading = h => {
      tag = squash(h).replace(/:$/, '');
      const l = langFromName(tag);
      lang = l && l !== 'en' ? l : (/^(lesson|lekce|unit|chapter|week|topic|t[ée]ma|kapitola|hsk)\b/i.test(tag) ? lang : null);
    };
    text.split('\n').forEach((raw, i) => {
      let line = raw.replace(/\r$/, '').trim();
      if (!line) return;
      if (/^#+\s*/.test(line)) { heading(line.replace(/^#+/, '')); return; }
      if (/^(lesson|lekce|unit|chapter|week|topic|t[ée]ma|kapitola|hsk)\s*\d/i.test(line) && line.length <= 50) { heading(line); return; }
      const before = line;
      line = line.replace(/^(?:[-*•·]\s+|\(?\d{1,3}[.)]\s+)/, '');
      if (line !== before) numbered++;
      let parts = null;
      for (const re of NOTE_SEPS) {
        const m = re.exec(line);
        if (m && m.index > 0) { parts = [line.slice(0, m.index), line.slice(m.index + m[0].length)]; break; }
      }
      if (!parts || !squash(parts[1])) {
        const words = line.replace(/:$/, '').split(/\s+/);
        if ((line.endsWith(':') || /^(lesson|lekce|unit|chapter|week|topic|téma|tema|kapitola|hsk)\b/i.test(line) || (words.length <= 3 && /^\p{Lu}/u.test(line) && !/[.!?]$/.test(line))) && line.length <= 40) {
          heading(line);
          return;
        }
        problems.push({ line: i + 1, reason: 'No separator (such as " - " or " = ") between word and meaning', text: raw.trim() });
        return;
      }
      entries.push({ term: cleanField(parts[0]), meaning: cleanField(parts[1]), reading: '', notes: '', tags: tag ? [tag] : [], lang, line: i + 1 });
    });
    return { entries, problems, numbered };
  }

  function detectFormat(name, text) {
    const t = text.replace(/^﻿/, '');
    const head = t.slice(0, 4000);
    if (/^\s*\{/.test(t) && /"format"\s*:\s*"hacek-project"/.test(head)) return 'project';
    if (/^#(separator|html|tags column|notetype|deck|columns|guid column)\s*:/im.test(head)) return 'anki';
    if (/<plecoflash\b/i.test(head)) return 'pleco-xml';
    const lines = t.split('\n').map(l => l.replace(/\r$/, '')).filter(l => l.trim());
    const data = lines.filter(l => !l.startsWith('//'));
    if (data.length) {
      const pleco = data.filter(l => { const f = l.split('\t'); return f.length >= 2 && CJK.test(f[0]) && /^[a-zA-Zü:0-9\s'’,]+$/.test(f[1].trim()) && /\d/.test(f[1]); }).length;
      if (pleco / data.length >= 0.6) return 'pleco';
    }
    const delim = sniffDelimiter(t);
    if (delim === ',' || delim === '\t' || delim === ';') {
      const rows = parseDelimited(t, delim).rows.filter(r => r.cells.some(c => squash(c)));
      const pb = rows.filter(r => r.cells.length >= 4 && langFromName(r.cells[0]) && langFromName(r.cells[1])).length;
      if (rows.length && pb / rows.length >= 0.6) return 'phrasebook';
    }
    if (lines.length <= 3 && (t.match(/;/g) || []).length >= 3) {
      const segs = t.split(';').filter(s => s.trim());
      if (segs.length >= 3 && segs.filter(s => /\t|,/.test(s)).length / segs.length >= 0.8) return 'quizlet-rows';
    }
    if (delim) return 'table';
    return 'notebook';
  }

  const FORMAT_LABELS = {
    project: 'Háček project file', anki: 'Anki notes export (plain text)', pleco: 'Pleco flashcard export',
    phrasebook: 'Google Translate saved phrases', 'pleco-xml': 'Pleco flashcard export (XML)', ods: 'OpenDocument spreadsheet (.ods)', 'quizlet-rows': 'Quizlet export (custom separators)',
    table: 'Spreadsheet or list with columns', quizlet: 'Quizlet export', notebook: 'Typed list (word - meaning)',
    xlsx: 'Excel workbook'
  };

  // One file or pasted text -> entries (not yet cards) with a report of what was decided.
  function readText(name, text, opts) {
    opts = opts || {};
    const rep = repairMojibake(text);
    // Old Mac files end lines with a bare carriage return; treat every kind of line ending alike.
    let t = rep.text.replace(/^\ufeff/, '').replace(/\r\n?/g, '\n');
    const format = opts.format || detectFormat(name, t);
    const out = { name, format, label: FORMAT_LABELS[format], entries: [], problems: [], columns: [], swapped: false, notes: [], changes: {} };
    if (rep.repaired) out.changes.mojibake = 1;
    if (format === 'project') { out.project = t; return out; }
    if (format === 'anki') {
      const r = readAnki(t);
      Object.assign(out, { entries: r.entries, problems: r.problems });
      if (r.html) out.changes.html = r.html;
    } else if (format === 'pleco') {
      const r = readPleco(t);
      Object.assign(out, { entries: r.entries, problems: r.problems });
      if (r.trad) out.changes.trad = r.trad;
    } else if (format === 'pleco-xml') {
      const r = readPlecoXml(t);
      Object.assign(out, { entries: r.entries, problems: r.problems });
      if (r.trad) out.changes.trad = r.trad;
      if (!r.entries.length && !r.problems.length) out.notes.push('No <card> entries found in this Pleco file.');
    } else if (format === 'phrasebook') {
      const r = readPhrasebook(parseDelimited(t, sniffDelimiter(t)).rows);
      Object.assign(out, { entries: r.entries, problems: r.problems });
    } else if (format === 'quizlet-rows') {
      const inner = /\t/.test(t) ? '\t' : ',';
      const rows = t.split(';').map((s, i) => ({ line: i + 1, cells: s.replace(/^\s*\n|\n\s*$/g, '').split(inner) })).filter(r => r.cells.some(c => squash(c)));
      const r = entriesFromTable(rows, { joinExtra: true, roles: opts.roles });
      Object.assign(out, { entries: r.entries, problems: r.problems, columns: r.columns, swapped: r.swapped });
      out.label = FORMAT_LABELS.quizlet;
    } else if (format === 'table') {
      const delim = opts.delimiter || sniffDelimiter(t);
      const parsed = parseDelimited(t, delim);
      if (parsed.unclosed) out.notes.push('A quote opened on line ' + parsed.unclosed + ' never closed, so quotes were read as ordinary characters.');
      const r = entriesFromTable(parsed.rows, { joinExtra: delim === ',', roles: opts.roles });
      Object.assign(out, { entries: r.entries, problems: r.problems, columns: r.columns, swapped: r.swapped, delimiter: delim });
      if (r.joined) out.changes.joinedCells = r.joined;
      if (!r.header && r.columns.length === 2 && delim === '\t') out.label = FORMAT_LABELS.quizlet;
    } else {
      const r = readNotebook(t);
      Object.assign(out, { entries: r.entries, problems: r.problems });
      if (r.numbered) out.changes.numbering = r.numbered;
    }
    if (out.swapped) out.changes.swapped = 1;
    return out;
  }

  // ---------------------------------------------------------------- Excel (.xlsx)

  function xmlText(s) { return decodeEntities(String(s || '').replace(/<[^>]*>/g, '')); }
  function colIndex(ref) {
    const m = /^([A-Z]+)/.exec(ref || '');
    if (!m) return -1;
    let n = 0;
    for (const ch of m[1]) n = n * 26 + (ch.charCodeAt(0) - 64);
    return n - 1;
  }
  // parts: { 'xl/workbook.xml': text, 'xl/_rels/workbook.xml.rels': text, 'xl/sharedStrings.xml': text, 'xl/worksheets/sheet1.xml': text, ... }
  function xlsxSheets(parts) {
    const shared = [];
    const ss = parts['xl/sharedStrings.xml'] || '';
    ss.replace(/<si>([\s\S]*?)<\/si>/g, (m, inner) => {
      const noPh = inner.replace(/<rPh[\s\S]*?<\/rPh>/g, '');
      let txt = '';
      noPh.replace(/<t(?:\s[^>]*)?>([\s\S]*?)<\/t>/g, (mm, tt) => { txt += decodeEntities(tt); return mm; });
      shared.push(txt);
      return m;
    });
    const rels = {};
    (parts['xl/_rels/workbook.xml.rels'] || '').replace(/<Relationship\b([^>]*)\/?>/g, (m, attrs) => {
      const id = /\bId="([^"]+)"/.exec(attrs), target = /\bTarget="([^"]+)"/.exec(attrs);
      if (id && target) rels[id[1]] = target[1].replace(/^\/?xl\//, '').replace(/^\//, '');
      return m;
    });
    const sheets = [];
    (parts['xl/workbook.xml'] || '').replace(/<sheet\b([^>]*)\/?>/g, (m, attrs) => {
      const nm = /\bname="([^"]*)"/.exec(attrs), rid = /\br:id="([^"]+)"/.exec(attrs);
      if (nm && rid && rels[rid[1]]) sheets.push({ name: decodeEntities(nm[1]), path: 'xl/' + rels[rid[1]] });
      return m;
    });
    if (!sheets.length) Object.keys(parts).filter(k => /^xl\/worksheets\/sheet\d+\.xml$/.test(k)).sort().forEach((k, i) => sheets.push({ name: 'Sheet' + (i + 1), path: k }));
    return sheets.map(sh => {
      const xml = parts[sh.path] || '';
      const rows = [];
      xml.replace(/<row\b([^>]*)>([\s\S]*?)<\/row>/g, (m, rattrs, inner) => {
        const rn = /\br="(\d+)"/.exec(rattrs);
        const cells = [];
        inner.replace(/<c\b([^>]*?)(?:\/>|>([\s\S]*?)<\/c>)/g, (mc, cattrs, cinner) => {
          const ref = /\br="([A-Z]+\d+)"/.exec(cattrs);
          const type = /\bt="([^"]+)"/.exec(cattrs);
          let v = '';
          if (type && type[1] === 'inlineStr') v = xmlText((/<is>([\s\S]*?)<\/is>/.exec(cinner || '') || [])[1]);
          else {
            const vm = /<v>([\s\S]*?)<\/v>/.exec(cinner || '');
            v = vm ? decodeEntities(vm[1]) : '';
            if (type && type[1] === 's') v = shared[parseInt(v, 10)] || '';
          }
          const ci = ref ? colIndex(ref[1]) : cells.length;
          while (cells.length < ci) cells.push('');
          cells[ci] = v;
          return mc;
        });
        rows.push({ line: rn ? parseInt(rn[1], 10) : rows.length + 1, cells });
        return m;
      });
      return { name: sh.name, rows };
    });
  }

  // OpenDocument spreadsheets (.ods, from LibreOffice or Google Sheets): content.xml holds every sheet.
  function odsSheets(xml) {
    const sheets = [];
    const tableRe = /<table:table\b([^>]*)>([\s\S]*?)<\/table:table>/g;
    let tm;
    while ((tm = tableRe.exec(xml))) {
      const nm = /table:name="([^"]*)"/.exec(tm[1]);
      const rows = [];
      let line = 0;
      const rowRe = /<table:table-row\b([^>]*?)(?:\/>|>([\s\S]*?)<\/table:table-row>)/g;
      let rm;
      while ((rm = rowRe.exec(tm[2]))) {
        const rrep = parseInt((/table:number-rows-repeated="(\d+)"/.exec(rm[1]) || [])[1] || '1', 10);
        const cells = [];
        const cellRe = /<table:(?:covered-)?table-cell\b([^>]*?)(?:\/>|>([\s\S]*?)<\/table:(?:covered-)?table-cell>)/g;
        let cm;
        while ((cm = cellRe.exec(rm[2] || ''))) {
          const crep = Math.min(parseInt((/table:number-columns-repeated="(\d+)"/.exec(cm[1]) || [])[1] || '1', 10), 256);
          let v = '';
          if (cm[2]) {
            const ps = [];
            const pRe = /<text:p\b[^>]*>([\s\S]*?)<\/text:p>/g;
            let pm;
            while ((pm = pRe.exec(cm[2]))) ps.push(xmlText(pm[1].replace(/<text:s\b[^>]*\/>/g, ' ').replace(/<text:(line-break|tab)\b[^>]*\/>/g, ' ')));
            v = ps.join(' ');
          } else {
            const val = /office:(?:string-)?value="([^"]*)"/.exec(cm[1]);
            v = val ? decodeEntities(val[1]) : '';
          }
          for (let k = 0; k < crep; k++) cells.push(v);
        }
        while (cells.length && !squash(cells[cells.length - 1])) cells.pop();
        if (!cells.length) { line += rrep; continue; }
        for (let k = 0; k < Math.min(rrep, 1000); k++) { line++; rows.push({ line, cells: cells.slice() }); }
      }
      sheets.push({ name: nm ? decodeEntities(nm[1]) : 'Sheet' + (sheets.length + 1), rows });
    }
    return sheets;
  }

  // Zip directory reader: the caller inflates each entry (DecompressionStream in the page, zlib in Node).
  function zipEntries(bytes) {
    const b = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
    const dv = new DataView(b.buffer, b.byteOffset, b.byteLength);
    let eocd = -1;
    for (let i = b.length - 22; i >= Math.max(0, b.length - 66000); i--) if (dv.getUint32(i, true) === 0x06054b50) { eocd = i; break; }
    if (eocd < 0) throw new Error('This file is not a readable zip (.xlsx) file.');
    const count = dv.getUint16(eocd + 10, true);
    let p = dv.getUint32(eocd + 16, true);
    const out = [];
    for (let k = 0; k < count; k++) {
      if (dv.getUint32(p, true) !== 0x02014b50) break;
      const method = dv.getUint16(p + 10, true);
      const csize = dv.getUint32(p + 20, true);
      const nlen = dv.getUint16(p + 28, true), elen = dv.getUint16(p + 30, true), clen = dv.getUint16(p + 32, true);
      const local = dv.getUint32(p + 42, true);
      const name = new TextDecoder().decode(b.subarray(p + 46, p + 46 + nlen));
      const lnlen = dv.getUint16(local + 26, true), lelen = dv.getUint16(local + 28, true);
      const start = local + 30 + lnlen + lelen;
      out.push({ name, method, data: b.subarray(start, start + csize) });
      p += 46 + nlen + elen + clen;
    }
    return out;
  }

  function readSheets(name, sheets, opts) {
    const fmt = opts && opts.format === 'ods' ? 'ods' : 'xlsx';
    const out = { name, format: fmt, label: FORMAT_LABELS[fmt], entries: [], problems: [], columns: [], swapped: false, notes: [], changes: {}, sheets: [] };
    sheets.forEach(sh => {
      if (!sh.rows.some(r => r.cells.some(c => squash(c)))) return;
      const r = entriesFromTable(sh.rows, { roles: opts && opts.roles });
      const tagFromSheet = sheets.length > 1 && !/^(sheet|list)\s*\d+$/i.test(sh.name) ? sh.name : '';
      // A sheet named after a language ("Slovenčina", "Chinese") files its words under it.
      const sheetLang = langFromName(sh.name);
      r.entries.forEach(e => { if (tagFromSheet && !e.tags.length) e.tags = [tagFromSheet]; if (!e.lang && sheetLang && sheetLang !== 'en') e.lang = sheetLang; e.sheet = sh.name; });
      r.problems.forEach(p => { p.sheet = sh.name; });
      out.entries.push(...r.entries);
      out.problems.push(...r.problems);
      if (!out.columns.length) { out.columns = r.columns; out.swapped = r.swapped; }
      out.sheets.push({ name: sh.name, rows: r.entries.length });
    });
    if (out.swapped) out.changes.swapped = 1;
    return out;
  }

  // ---------------------------------------------------------------- cards and the deck

  function termKey(t) { return lower(squash(t)); }
  function meaningKey(m) { return lower(squash(m)).replace(/[.!?;,]+$/, ''); }
  function cardKey(c) { return c.lang + '\u0001' + termKey(c.term) + '\u0001' + meaningKey(c.meaning); }

  function emptyProject(today) {
    return { format: 'hacek-project', version: VERSION, asAt: today || null, settings: defaultSettings(), cards: [], states: {}, log: [], sources: [] };
  }
  function defaultSettings() {
    return { newPerDay: 10, maxReviews: 150, directions: 'both', slipGrade: 2, zhAnswer: 'pinyin', showPinyin: true, markTones: true, retention: 0.9, leechLapses: 4, defaultLang: 'cs', reminderTime: '19:30', langs: [], tags: [] };
  }

  // Entries from one source -> cards, filing each under a language and tidying pinyin and grammar notes.
  function entriesToCards(read, opts) {
    opts = opts || {};
    const changes = Object.assign({}, read.changes);
    const examples = {};
    const note = (kind, ex) => { changes[kind] = (changes[kind] || 0) + 1; if (ex) { examples[kind] = examples[kind] || []; if (examples[kind].length < 4) examples[kind].push(ex); } };
    const isZh = e => CJK.test(e.term) || hasPinyinOnlyMarks(e.term);
    const guesses = {};
    read.entries.forEach(e => {
      const g = e.lang || (isZh(e) ? 'zh' : guessLang(e.term));
      if (g) guesses[g] = (guesses[g] || 0) + 1;
    });
    const top = keys => { let best = 0, out = null; keys.forEach(k => { if ((guesses[k] || 0) > best) { best = guesses[k]; out = k; } }); return out; };
    const main = opts.lang || top(Object.keys(guesses).sort()) || opts.defaultLang || 'cs';
    // Words with no telling letters ("kolo", "voda") go with the file's main Latin-script language.
    const latin = main !== 'zh' ? main : (top(Object.keys(guesses).filter(k => k !== 'zh').sort()) || (opts.defaultLang && opts.defaultLang !== 'zh' ? opts.defaultLang : 'cs'));
    const cards = [];
    read.entries.forEach(e => {
      let term = squash(e.term), reading = squash(e.reading || ''), meaning = squash(e.meaning), notes = squash(e.notes || '');
      let lang = opts.lang || null;
      if (!lang) {
        if (isZh(e) || (e.lang === 'zh' && (looksLikePinyin(term) || !term))) lang = 'zh';
        else {
          const declared = e.lang && e.lang !== 'zh' ? e.lang : null;
          const g = guessLang(term);
          lang = declared || latin;
          if (g && g !== 'zh' && g !== lang && (g === 'cs' || g === 'sk') && (lang === 'cs' || lang === 'sk')) {
            note('langSplit', term + ' (' + langName(g) + ')');
            lang = g;
          }
        }
      }
      if (lang !== 'zh' && (lang === 'cs' || lang === 'sk') && !opts.lang) {
        // A line written meaning first ("Thursday - čtvrtek"): turn it round.
        const ms = letterSignals(coreMeaning(meaning)), ts = letterSignals(term);
        if (ms.cs + ms.sk + ms.shared > 0 && ts.cs + ts.sk + ts.shared + ts.cjk === 0 && englishScore(term) >= 0.4) {
          const tmp = term; term = meaning; meaning = tmp;
          note('swappedRows', term + ' = ' + meaning);
          const g2 = guessLang(term);
          if (g2 === 'cs' || g2 === 'sk') lang = g2;
        }
      }
      if (lang === 'zh' && !reading) {
        // Anki backs written as "pinyin<br>meaning".
        const parts = meaning.split(/\s*;\s*/);
        if (parts.length > 1 && looksLikePinyin(parts[0])) { reading = parts[0]; meaning = parts.slice(1).join('; '); note('readingSplit', term + ': ' + reading); }
      }
      if (lang !== 'zh') {
        const g = splitGrammar(term);
        if (g.grammar) { term = g.term; notes = notes ? g.grammar + '; ' + notes : g.grammar; note('grammar', term + ' (' + g.grammar + ')'); }
        // A second line on an Anki back such as "učit = to teach" is a note, not another meaning.
        const parts = meaning.split(/\s*;\s*/);
        if (parts.length > 1) {
          const keep = [], move = [];
          parts.forEach((x, i) => { const sg = letterSignals(x); if (i > 0 && (x.includes('=') || sg.cs + sg.sk + sg.shared > 0)) move.push(x); else keep.push(x); });
          if (move.length) { meaning = keep.join('; '); notes = notes ? notes + '; ' + move.join('; ') : move.join('; '); note('notesSplit', term + ': ' + move.join('; ')); }
        }
      } else {
        if (!CJK.test(term) && !reading && looksLikePinyin(term)) reading = term;
        if (reading && /\d/.test(reading) && parsePinyin(reading).ok) {
          const conv = pinyinMarks(reading);
          if (conv !== reading) note('pinyin', reading + ' → ' + conv);
          reading = conv;
          if (!CJK.test(term) && looksLikePinyin(term)) term = conv;
        }
      }
      cards.push({
        id: '', lang, term, reading, meaning, notes,
        tags: Array.from(new Set((e.tags || []).map(squash).filter(Boolean))),
        source: read.name, line: e.line, added: opts.today || null
      });
    });
    return { cards, changes, examples, mainLang: main };
  }

  function newId(card, used) {
    let id = 'c' + fnv1a(cardKey(card));
    let k = 2;
    while (used.has(id)) id = 'c' + fnv1a(cardKey(card) + '#' + k++);
    return id;
  }

  // Add cards to a project; a card already in the deck keeps its history and gains any new tags.
  // A card merged away, combined or edited keeps its old spelling as an alias, so bringing the same
  // export in again next week does not bring it back.
  function aliasCard(project, card) {
    if (!project.aliases) project.aliases = {};
    project.aliases[cardKey(card)] = card.id;
  }
  function mergeCards(project, cards) {
    const byKey = new Map(project.cards.map(c => [cardKey(c), c]));
    const aliases = project.aliases || {};
    const byId = new Map(project.cards.map(c => [c.id, c]));
    Object.keys(aliases).forEach(k => { if (!byKey.has(k) && byId.has(aliases[k])) byKey.set(k, byId.get(aliases[k])); });
    const used = new Set(project.cards.map(c => c.id));
    let added = 0, known = 0, inFile = 0;
    const seenThisFile = new Set();
    cards.forEach(c => {
      const key = cardKey(c);
      const have = byKey.get(key);
      if (have) {
        if (seenThisFile.has(key)) inFile++; else known++;
        c.tags.forEach(t => { if (!have.tags.includes(t)) have.tags.push(t); });
        if (c.notes && !have.notes.includes(c.notes)) have.notes = have.notes ? have.notes + '; ' + c.notes : c.notes;
        if (!have.reading && c.reading) have.reading = c.reading;
      } else {
        const card = Object.assign({}, c, { id: newId(c, used) });
        used.add(card.id);
        project.cards.push(card);
        byKey.set(key, card);
        added++;
      }
      seenThisFile.add(key);
    });
    return { added, known, inFile };
  }

  // Everything that happens when a file is brought in, with the report shown in "Words in".
  function importText(project, name, text, opts) {
    opts = opts || {};
    const read = readText(name, text, opts);
    if (read.format === 'project') return { kind: 'project', project: parseProject(read.project) };
    return finishImport(project, read, opts);
  }
  function importSheets(project, name, sheets, opts) {
    return finishImport(project, readSheets(name, sheets, opts || {}), opts || {});
  }
  function finishImport(project, read, opts) {
    const built = entriesToCards(read, { lang: opts.lang, defaultLang: project.settings.defaultLang, today: opts.today || project.asAt });
    const merged = mergeCards(project, built.cards);
    if (merged.inFile) built.changes.duplicates = merged.inFile;
    const report = {
      name: read.name, format: read.format, label: read.label, encoding: opts.encoding || 'UTF-8',
      lang: built.mainLang, rows: read.entries.length + read.problems.length, read: read.entries.length,
      added: merged.added, known: merged.known, problems: read.problems, columns: read.columns,
      changes: built.changes, examples: built.examples, notes: read.notes, sheets: read.sheets || null, at: opts.today || project.asAt
    };
    project.sources = project.sources.filter(s => s.name !== read.name).concat([report]);
    return { kind: 'words', report, read };
  }

  // ---------------------------------------------------------------- checks

  // "to do, to make" is two meanings; "the bill, please" (účet, prosím) is one.
  function meaningAlts(m, term) {
    const out = [];
    let depth = 0, cur = '';
    const s = nfc(m);
    const commas = !(term && /,/.test(term)) && !/[?!]\s*$/.test(s);
    for (let i = 0; i < s.length; i++) {
      const ch = s[i];
      if (ch === '(' || ch === '[') depth++;
      if (ch === ')' || ch === ']') depth = Math.max(0, depth - 1);
      if (depth === 0 && (ch === ';' || (ch === ',' && commas) || ch === '/')) { out.push(cur); cur = ''; continue; }
      if (depth === 0 && s.slice(i, i + 4).toLowerCase() === ' or ' ) { out.push(cur); cur = ''; i += 3; continue; }
      cur += ch;
    }
    out.push(cur);
    return out.map(squash).filter(Boolean);
  }
  function termAlts(t) {
    const out = [];
    let depth = 0, cur = '';
    for (const ch of nfc(t)) {
      if (ch === '(') depth++;
      if (ch === ')') depth = Math.max(0, depth - 1);
      if (depth === 0 && (ch === '/' || ch === ';')) { out.push(cur); cur = ''; continue; }
      cur += ch;
    }
    out.push(cur);
    return out.map(squash).filter(Boolean);
  }
  function coreMeaning(m) {
    return lower(m).replace(/\([^)]*\)|\[[^\]]*\]/g, ' ').replace(/^(to|a|an|the)\s+/, '').replace(/[.!?,;:"'“”‘’]/g, '').replace(/\s+/g, ' ').trim();
  }

  function runChecks(project) {
    const issues = [];
    const cards = project.cards.filter(c => !c.suspended);
    const add = (kind, severity, ids, message, fix) => issues.push({ id: kind + ':' + ids.join(','), kind, severity, cards: ids, message, fix: fix || null });
    const groups = new Map();
    cards.forEach(c => { const k = c.lang + '\u0001' + termKey(c.term); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(c); });
    groups.forEach(list => {
      if (list.length < 2) return;
      const ms = new Set(list.map(c => meaningKey(c.meaning)));
      if (ms.size === 1) add('duplicate', 'fix', list.map(c => c.id), '"' + list[0].term + '" is in the deck ' + list.length + ' times with the same meaning.', { type: 'merge', keep: list[0].id });
      else add('same-word', 'fix', list.map(c => c.id), '"' + list[0].term + '" has ' + list.length + ' cards with different meanings (' + list.map(c => '"' + c.meaning + '"').join(' and ') + '). One card with both meanings drills better.', { type: 'combine', keep: list[0].id });
    });
    const bare = new Map();
    cards.forEach(c => { if (c.lang === 'zh') return; const k = c.lang + '\u0001' + lower(stripMarks(squash(c.term))); if (!bare.has(k)) bare.set(k, []); bare.get(k).push(c); });
    bare.forEach(list => {
      const terms = new Set(list.map(c => termKey(c.term)));
      if (terms.size < 2) return;
      const plain = list.filter(c => stripMarks(c.term) === c.term);
      const marked = list.filter(c => stripMarks(c.term) !== c.term);
      if (!plain.length || !marked.length) return;
      const overlap = plain.some(p => marked.some(m => meaningAlts(m.meaning, m.term).some(a => meaningAlts(p.meaning, p.term).map(coreMeaning).includes(coreMeaning(a)))));
      if (overlap) add('accent-twin', 'fix', plain.map(c => c.id).concat(marked.map(c => c.id)), '"' + plain[0].term + '" looks like "' + marked[0].term + '" typed without its accents.', { type: 'merge', keep: marked[0].id });
      else add('minimal-pair', 'info', list.map(c => c.id), list.map(c => '"' + c.term + '" (' + c.meaning + ')').join(' and ') + ' differ only by accents. Good ones to drill side by side.', null);
    });
    cards.forEach(c => {
      const sig = letterSignals(c.term);
      if (c.lang === 'cs' && sig.sk && !sig.cs) add('language-mix', 'fix', [c.id], '"' + c.term + '" has Slovak letters but is filed as Czech.', { type: 'lang', lang: 'sk' });
      if (c.lang === 'sk' && sig.cs && !sig.sk) add('language-mix', 'fix', [c.id], '"' + c.term + '" has Czech letters but is filed as Slovak.', { type: 'lang', lang: 'cs' });
      if (c.lang !== 'zh' && sig.cjk) add('language-mix', 'fix', [c.id], '"' + c.term + '" is written in Chinese characters but filed as ' + langName(c.lang) + '.', { type: 'lang', lang: 'zh' });
      const ts = targetScore(c.term), ms = targetScore(c.meaning);
      if (ms > 0 && ts === 0 && englishScore(c.term) >= 0.4 && englishScore(c.meaning) === 0) add('reversed', 'fix', [c.id], '"' + c.term + ' = ' + c.meaning + '" looks back to front: the meaning is in ' + langName(c.lang === 'xx' ? (guessLang(c.meaning) || 'xx') : c.lang) + '.', { type: 'swap' });
      if (c.lang === 'zh') {
        if (!c.reading) add('no-reading', 'check', [c.id], c.term + ' has no pinyin, so writing drills can only ask for the characters.', null);
        else {
          const p = parsePinyin(c.reading);
          if (!p.ok) add('pinyin-invalid', 'check', [c.id], '"' + c.reading + '" (' + c.term + ') has syllables that are not Mandarin: ' + p.bad.join(', ') + '.', null);
          else {
            if (!p.syllables.some(s => s.tone && s.tone !== 5)) add('pinyin-tones', 'check', [c.id], '"' + c.reading + '" (' + c.term + ') has no tone marks, so tones cannot be checked.', null);
            const han = (c.term.match(CJK_G) || []).length;
            const erhua = p.syllables.filter(s => s.base.length > 1 && s.base.endsWith('r') && s.base !== 'er').length;
            if (han && han !== p.syllables.length + erhua && han !== p.syllables.length) add('pinyin-count', 'check', [c.id], c.term + ' has ' + han + ' characters but "' + c.reading + '" has ' + p.syllables.length + ' syllables.', null);
          }
        }
      }
      if (c.lang === 'xx') add('unknown-lang', 'check', [c.id], 'Pick a language for "' + c.term + '" so the right accent keys and checks apply.', null);
      if (meaningAlts(c.meaning, c.term).length > 5 || Array.from(c.term).length > 45) add('long-answer', 'info', [c.id], '"' + c.term + '" is long to type. Splitting it into smaller cards makes drills fairer.', null);
    });
    const byMeaning = new Map();
    cards.forEach(c => meaningAlts(c.meaning, c.term).map(coreMeaning).filter(Boolean).forEach(m => {
      const k = c.lang + '\u0001' + m;
      if (!byMeaning.has(k)) byMeaning.set(k, new Set());
      byMeaning.get(k).add(c.id);
    }));
    const seen = new Set();
    byMeaning.forEach((ids, k) => {
      if (ids.size < 2) return;
      const list = Array.from(ids).sort();
      const key = list.join(',');
      if (seen.has(key)) return;
      seen.add(key);
      const cs = list.map(id => cards.find(c => c.id === id));
      if (new Set(cs.map(c => termKey(c.term))).size < 2) return;
      if (new Set(cs.map(c => lower(stripMarks(squash(c.term))))).size < 2) return;
      add('synonyms', 'info', list, cs.map(c => '"' + c.term + '"').join(' and ') + ' both mean "' + k.split('\u0001')[1] + '". When you write one for the other, the drill asks again instead of marking it wrong.', null);
    });
    const order = { fix: 0, check: 1, info: 2 };
    // Fixes run language first, then direction, then duplicates, so a Slovak word is never merged into its Czech look-alike.
    const kindOrder = ['language-mix', 'reversed', 'duplicate', 'same-word', 'accent-twin'];
    const ko = k => (kindOrder.includes(k) ? kindOrder.indexOf(k) : 99);
    issues.sort((a, b) => order[a.severity] - order[b.severity] || ko(a.kind) - ko(b.kind) || (a.kind < b.kind ? -1 : a.kind > b.kind ? 1 : 0) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
    return issues;
  }

  function mergeInto(project, keepId, ids, combineMeanings) {
    const keep = project.cards.find(c => c.id === keepId);
    if (!keep) return project;
    aliasCard(project, keep);
    ids.filter(id => id !== keepId).forEach(id => {
      const other = project.cards.find(c => c.id === id);
      if (!other) return;
      if (!project.aliases) project.aliases = {};
      project.aliases[cardKey(other)] = keepId;
      Object.keys(project.aliases).forEach(k => { if (project.aliases[k] === id) project.aliases[k] = keepId; });
      other.tags.forEach(t => { if (!keep.tags.includes(t)) keep.tags.push(t); });
      if (other.notes && !keep.notes.includes(other.notes)) keep.notes = keep.notes ? keep.notes + '; ' + other.notes : other.notes;
      if (combineMeanings) {
        const have = meaningAlts(keep.meaning, keep.term).map(coreMeaning);
        meaningAlts(other.meaning, other.term).forEach(a => { if (!have.includes(coreMeaning(a))) { keep.meaning += '; ' + a; have.push(coreMeaning(a)); } });
      }
      const sk = project.states[keepId] || {}, so = project.states[id] || {};
      ['recall', 'produce'].forEach(d => { if (so[d] && (!sk[d] || (so[d].reps || 0) > (sk[d].reps || 0))) sk[d] = so[d]; });
      if (Object.keys(sk).length) project.states[keepId] = sk;
      delete project.states[id];
      project.log.forEach(e => { if (e.c === id) e.c = keepId; });
      project.cards = project.cards.filter(c => c.id !== id);
    });
    return project;
  }

  function applyFix(project, issue) {
    const f = issue.fix;
    if (!f) return project;
    if (f.type === 'merge') return mergeInto(project, f.keep, issue.cards, false);
    if (f.type === 'combine') return mergeInto(project, f.keep, issue.cards, true);
    issue.cards.forEach(id => {
      const c = project.cards.find(x => x.id === id);
      if (!c) return;
      aliasCard(project, c);
      if (f.type === 'lang') c.lang = f.lang;
      if (f.type === 'swap') {
        const t = c.term; c.term = c.meaning; c.meaning = t;
        if (c.lang === 'xx') c.lang = guessLang(c.term) || c.lang;
      }
    });
    return project;
  }
  function applySafeFixes(project) {
    let n = 0;
    for (let guard = 0; guard < 500; guard++) {
      const next = runChecks(project).find(i => i.severity === 'fix' && i.fix);
      if (!next) break;
      applyFix(project, next);
      n++;
    }
    return n;
  }

  // ---------------------------------------------------------------- marking typed answers

  function normTarget(s) {
    return lower(squash(s)).replace(/[.!?¿¡,;:"„“”'’‘«»。！？，]+/g, ' ').replace(/\s+/g, ' ').trim();
  }
  function targetVariants(term) {
    const out = [];
    termAlts(term).forEach(alt => {
      const without = normTarget(alt.replace(/\([^)]*\)/g, ' '));
      const inline = normTarget(alt.replace(/[()]/g, ' '));
      [without, inline].forEach(v => { if (v && !out.some(o => o.norm === v)) out.push({ shown: alt, norm: v }); });
    });
    return out;
  }
  function iyFold(s) { return s.replace(/y/g, 'i'); }

  function alignSlips(expected, typed) {
    const e = clusters(expected), t = clusters(typed);
    if (e.length !== t.length) return null;
    const slips = [];
    for (let i = 0; i < e.length; i++) {
      if (e[i] === t[i]) continue;
      const be = baseOf(e[i]), bt = baseOf(t[i]), me = marksOf(e[i]), mt = marksOf(t[i]);
      if (be !== bt) {
        if ((be === 'i' && bt === 'y') || (be === 'y' && bt === 'i')) slips.push(['iy', e[i], t[i]]);
        else return null;
      } else if (me && !mt) slips.push(['dropped', e[i], t[i]]);
      else if (!me && mt) slips.push(['added', e[i], t[i]]);
      else slips.push(['swapped', e[i], t[i]]);
    }
    return slips;
  }

  function overlapMeaning(a, b) {
    const x = meaningAlts(a.meaning, a.term).map(coreMeaning).filter(Boolean);
    const y = new Set(meaningAlts(b.meaning, b.term).map(coreMeaning));
    return x.some(m => y.has(m));
  }

  function findOtherCard(project, card, typedNorm, pinyinBases) {
    for (const o of project.cards) {
      if (o.id === card.id || o.suspended || !overlapMeaning(card, o)) continue;
      if (o.lang === 'zh' && pinyinBases !== null) {
        const p = parsePinyin(o.reading || '');
        if (p.ok && p.syllables.map(s => s.base).join(' ') === pinyinBases) return o;
        continue;
      }
      if (targetVariants(o.term).some(v => v.norm === typedNorm || stripMarks(v.norm) === stripMarks(typedNorm))) return o;
    }
    return null;
  }

  function result(verdict, extra) {
    return Object.assign({ verdict, slips: [], notes: [], matched: null, other: null }, extra || {});
  }

  function markProduceLatin(project, card, typed) {
    const t = normTarget(typed);
    if (!t) return result('blank');
    const alts = targetVariants(card.term);
    const others = alts.map(a => a.shown).filter((v, i, arr) => arr.indexOf(v) === i);
    const also = matched => others.filter(o => o !== matched);
    let a = alts.find(x => x.norm === t);
    if (a) return result('right', { matched: a.norm, notes: also(a.shown).length ? ['Also: ' + also(a.shown).join(', ')] : [] });
    a = alts.find(x => stripMarks(x.norm) === stripMarks(t));
    if (a) {
      const slips = alignSlips(a.norm, t);
      if (slips && slips.length) return result('accent', { matched: a.norm, slips });
    }
    a = alts.find(x => iyFold(stripMarks(x.norm)) === iyFold(stripMarks(t)));
    if (a) {
      const slips = alignSlips(a.norm, t);
      if (slips && slips.length) return result('spelling', { matched: a.norm, slips });
    }
    const other = findOtherCard(project, card, t, null);
    if (other) return result(other.lang === card.lang ? 'synonym' : 'other-language', { other: { id: other.id, term: other.term, lang: other.lang } });
    const bare = stripMarks(t);
    a = alts.find(x => {
      const xb = stripMarks(x.norm);
      const len = Array.from(xb).length;
      const allowed = len >= 9 ? 2 : len >= 4 ? 1 : 0;
      return allowed && editDistance(xb, bare) <= allowed;
    });
    if (a) return result('typo', { matched: a.norm });
    return result('wrong');
  }

  function sandhiNote(i, exp, typ, han) {
    const et = exp[i].tone, ty = typ[i].tone;
    const next = exp[i + 1] ? (exp[i + 1].tone || 5) : null;
    const ch = han ? han[i] : null;
    if (et === 3 && ty === 2 && next === 3) return 'third-tone change before another third tone';
    if (ch === '不' && et === 4 && ty === 2 && next === 4) return '不 becomes bú before a fourth tone';
    if (ch === '一' && et === 1 && ((ty === 2 && next === 4) || (ty === 4 && next && next !== 4 && next !== 5))) return '一 changes tone before the next syllable';
    // The card may be written with the changed tone (bú kèqi, yí gè): the dictionary tone is right too.
    if (ch === '不' && et === 2 && ty === 4 && next === 4) return '不 is bù in the dictionary';
    if (ch === '一' && (et === 2 || et === 4) && ty === 1) return '一 is yī in the dictionary';
    return null;
  }

  function markProduceZh(project, card, typed, settings) {
    const raw = squash(typed);
    if (!raw) return result('blank');
    const han = (card.term.match(CJK_G) || []);
    if (CJK.test(raw)) {
      const t = raw.replace(/\s+/g, '');
      const alts = termAlts(card.term).map(x => x.replace(/\s+/g, ''));
      if (alts.includes(t)) return result('right', { matched: t });
      if (alts.some(x => Array.from(x).length >= 3 && editDistance(x, t) === 1)) return result('typo', { matched: alts[0] });
      return result('wrong');
    }
    if (settings.zhAnswer === 'hanzi') return result('wrong', { notes: ['This deck asks for the characters.'] });
    if (!card.reading) return result('wrong', { notes: ['This card has no pinyin, so write the characters.'] });
    const exp = parsePinyin(card.reading), typ = parsePinyin(raw);
    const expBases = exp.syllables.map(s => s.base).join(' ');
    if (typ.ok && typ.syllables.map(s => s.base).join(' ') === expBases) {
      const anyTone = exp.syllables.some(s => s.tone && s.tone !== 5);
      const slips = [], notes = [];
      const hanAligned = han.length === exp.syllables.length ? han : null;
      if (anyTone && settings.markTones !== false) {
        exp.syllables.forEach((s, i) => {
          const et = s.tone || 5, ty = typ.syllables[i].tone;
          if (et === 5) return;
          if (ty === null) { slips.push(['tone-missing', et, 0, s.base]); return; }
          if (ty === et) return;
          const sn = sandhiNote(i, exp.syllables, typ.syllables, hanAligned);
          if (sn) { notes.push('Accepted ' + syllableWithMark(s.base, ty) + ': ' + sn + '.'); return; }
          slips.push(['tone', et, ty, s.base]);
        });
      } else if (!anyTone) notes.push('This card has no tone marks, so only the letters were checked.');
      return result(slips.length ? 'tone' : 'right', { matched: card.reading, slips, notes });
    }
    if (typ.ok) {
      const other = findOtherCard(project, card, normTarget(raw), typ.syllables.map(s => s.base).join(' '));
      if (other) return result(other.lang === card.lang ? 'synonym' : 'other-language', { other: { id: other.id, term: other.term, lang: other.lang } });
    }
    const flat = x => stripMarks(prepPinyin(x)).replace(/[^a-zü]/g, '');
    const eb = flat(card.reading), tb = flat(raw);
    if (eb.length >= 4 && editDistance(eb, tb) <= 1) return result('typo', { matched: card.reading });
    return result('wrong');
  }

  function markRecall(project, card, typed) {
    const t = coreMeaning(typed);
    if (!t) return result('blank');
    const alts = meaningAlts(card.meaning, card.term).map(coreMeaning).filter(Boolean);
    alts.push(coreMeaning(card.meaning));
    if (alts.includes(t)) return result('right', { matched: t });
    const parts = meaningAlts(typed).map(coreMeaning).filter(Boolean);
    if (parts.length > 1 && parts.every(p => alts.includes(p))) return result('right', { matched: t });
    const near = alts.find(a => {
      const len = a.length;
      const allowed = len >= 9 ? 2 : len >= 4 ? 1 : 0;
      return allowed && editDistance(a, t) <= allowed;
    });
    if (near) return result('typo', { matched: near });
    const words = s => s.split(' ').filter(w => w.length > 2);
    const same = (a, b) => a === b || (a.length >= 5 && b.length >= 5 && a.slice(0, 5) === b.slice(0, 5));
    const tw = words(t);
    const close = alts.find(a => {
      const aw = words(a);
      if (!aw.length || !tw.length) return false;
      let shared = 0; tw.forEach(w => { if (aw.some(x => same(x, w))) shared++; });
      return shared / Math.max(aw.length, tw.length) >= 0.5;
    });
    if (close) return result('close', { matched: close, notes: ['Close to "' + close + '". If you meant the same thing, press "I was right".'] });
    return result('wrong');
  }

  const SUGGEST = { right: 3, override: 3, accent: 2, spelling: 2, tone: 2, typo: 2, close: 2, wrong: 1, blank: 1 };
  function markAnswer(project, card, dir, typed, opts) {
    const settings = Object.assign(defaultSettings(), project.settings || {}, opts || {});
    let r;
    if (dir === 'recall') r = markRecall(project, card, typed);
    else if (card.lang === 'zh') r = markProduceZh(project, card, typed, settings);
    else r = markProduceLatin(project, card, typed);
    r.retry = r.verdict === 'synonym' || r.verdict === 'other-language';
    let g = r.retry ? null : SUGGEST[r.verdict];
    if (g === 2 && ['accent', 'spelling', 'tone'].includes(r.verdict)) g = settings.slipGrade;
    if (g && settings.hinted) g = Math.min(g, 2);
    r.grade = g;
    r.expected = dir === 'recall' ? card.meaning : (card.lang === 'zh' ? (card.reading ? card.reading + '  ' + card.term : card.term) : card.term);
    return r;
  }

  // ---------------------------------------------------------------- scheduling (FSRS-5, in whole days)

  const W = [0.4072, 1.1829, 3.1262, 15.4722, 7.2102, 0.5316, 1.0651, 0.0234, 1.616, 0.1544, 1.0824, 1.9813, 0.0953, 0.2975, 2.2042, 0.2407, 2.9466, 0.5034, 0.6567];
  const DECAY = -0.5;
  const FACTOR = Math.pow(0.9, 1 / DECAY) - 1;
  function initStability(g) { return Math.max(W[g - 1], 0.1); }
  function initDifficulty(g) { return Math.min(Math.max(W[4] - Math.exp(W[5] * (g - 1)) + 1, 1), 10); }
  function forgetting(elapsed, s) { return Math.pow(1 + FACTOR * elapsed / s, DECAY); }
  function nextInterval(s, retention) {
    const i = s / FACTOR * (Math.pow(retention, 1 / DECAY) - 1);
    return Math.min(Math.max(Math.round(i), 1), 36500);
  }
  function nextDifficulty(d, g) {
    const next = d - W[6] * (g - 3);
    return Math.min(Math.max(W[7] * initDifficulty(4) + (1 - W[7]) * next, 1), 10);
  }
  function shortTerm(s, g) { return s * Math.exp(W[17] * (g - 3 + W[18])); }
  function recallStability(d, s, r, g) {
    return s * (1 + Math.exp(W[8]) * (11 - d) * Math.pow(s, -W[9]) * (Math.exp((1 - r) * W[10]) - 1) * (g === 2 ? W[15] : 1) * (g === 4 ? W[16] : 1));
  }
  function forgetStability(d, s, r) {
    return W[11] * Math.pow(d, -W[12]) * (Math.pow(s + 1, W[13]) - 1) * Math.exp((1 - r) * W[14]);
  }

  // st uses day numbers: {st, s, d, reps, lapses, last, due, ivl}
  function reviewState(st, g, today, retention) {
    const ret = retention || 0.9;
    const prev = st && st.st && st.st !== 'new' ? st : { st: 'new', reps: 0, lapses: 0 };
    const out = { st: prev.st, s: prev.s, d: prev.d, reps: (prev.reps || 0) + 1, lapses: prev.lapses || 0, last: today, due: today, ivl: 0 };
    if (prev.st === 'new') {
      out.d = initDifficulty(g); out.s = initStability(g);
      if (g === 4) { out.st = 'review'; out.ivl = nextInterval(out.s, ret); } else out.st = 'learning';
    } else if (prev.st === 'learning' || prev.st === 'relearning') {
      out.d = nextDifficulty(prev.d, g); out.s = shortTerm(prev.s, g);
      if (g <= 2) out.st = prev.st;
      else if (g === 3) { out.st = 'review'; out.ivl = nextInterval(out.s, ret); }
      else { out.st = 'review'; out.ivl = Math.max(nextInterval(out.s, ret), nextInterval(shortTerm(prev.s, 3), ret) + 1); }
    } else {
      const r = forgetting(Math.max(0, today - prev.last), prev.s);
      out.d = nextDifficulty(prev.d, g);
      if (g === 1) { out.s = forgetStability(prev.d, prev.s, r); out.st = 'relearning'; out.lapses++; }
      else {
        const sh = recallStability(prev.d, prev.s, r, 2), sg = recallStability(prev.d, prev.s, r, 3), se = recallStability(prev.d, prev.s, r, 4);
        let hard = nextInterval(sh, ret), good = nextInterval(sg, ret);
        hard = Math.min(hard, good); good = Math.max(good, hard + 1);
        const easy = Math.max(nextInterval(se, ret), good + 1);
        out.st = 'review';
        out.s = g === 2 ? sh : g === 3 ? sg : se;
        out.ivl = g === 2 ? hard : g === 3 ? good : easy;
      }
    }
    out.s = round6(out.s); out.d = round6(out.d);
    out.due = today + out.ivl;
    return out;
  }
  function toDays(st) {
    if (!st) return null;
    return Object.assign({}, st, { last: st.last ? dayNum(st.last) : null, due: st.due ? dayNum(st.due) : null });
  }
  function toIso(st) { return Object.assign({}, st, { last: dayStr(st.last), due: dayStr(st.due) }); }
  function getState(project, id, dir) {
    const s = project.states[id];
    return s && s[dir] ? s[dir] : null;
  }
  function previewIntervals(project, id, dir, today) {
    const st = toDays(getState(project, id, dir));
    const T = dayNum(today);
    const out = {};
    [1, 2, 3, 4].forEach(g => { out[g] = reviewState(st, g, T, project.settings.retention).ivl; });
    return out;
  }
  function retrievability(st, today) {
    if (!st || !st.st || st.st === 'new' || !st.s) return null;
    return forgetting(Math.max(0, dayNum(today) - dayNum(st.last)), st.s);
  }

  function dirsFor(settings) { return settings.directions === 'recall' ? ['recall'] : settings.directions === 'produce' ? ['produce'] : ['recall', 'produce']; }
  function inScope(card, settings) {
    if (card.suspended) return false;
    if (settings.langs && settings.langs.length && !settings.langs.includes(card.lang)) return false;
    if (settings.tags && settings.tags.length && !card.tags.some(t => settings.tags.includes(t))) return false;
    return true;
  }

  // New words take turns between your languages, in the order each list was brought in.
  function alternate(list) {
    const groups = new Map();
    list.forEach(x => { if (!groups.has(x.lang)) groups.set(x.lang, []); groups.get(x.lang).push(x); });
    const out = [];
    const gs = Array.from(groups.values());
    const longest = Math.max(0, ...gs.map(g => g.length));
    for (let i = 0; i < longest; i++) gs.forEach(g => { if (i < g.length) out.push(g[i]); });
    return out;
  }

  // Today's drill: what is due, then a few new words mixed in. Writing a word unlocks the day after you first read it.
  function buildQueue(project, today) {
    const settings = Object.assign(defaultSettings(), project.settings || {});
    const T = dayNum(today);
    const dirs = dirsFor(settings);
    const due = [], fresh = [], unlocked = [];
    const newToday = project.log.filter(e => e.t === today && e.st === 'n' && e.d === 'r').length;
    const newWritten = project.log.filter(e => e.t === today && e.st === 'n' && e.d === 'p').length;
    project.cards.forEach((card, order) => {
      if (!inScope(card, settings)) return;
      dirs.forEach(dir => {
        const st = toDays(getState(project, card.id, dir));
        if (!st || st.st === 'new') {
          if (dir === 'recall') fresh.push({ id: card.id, dir, kind: 'new', order, lang: card.lang });
          else {
            const rec = toDays(getState(project, card.id, 'recall'));
            if (!dirs.includes('recall') || (rec && rec.st !== 'new' && rec.last < T)) unlocked.push({ id: card.id, dir, kind: 'new', order });
          }
        } else if (st.due <= T) due.push({ id: card.id, dir, kind: st.st, due: st.due, key: fnv1a(card.id + dir + today) });
      });
    });
    const rank = k => (k === 'learning' || k === 'relearning' ? 0 : 1);
    due.sort((a, b) => rank(a.kind) - rank(b.kind) || a.due - b.due || (a.key < b.key ? -1 : a.key > b.key ? 1 : 0));
    const reviews = due.slice(0, settings.maxReviews).map(x => ({ id: x.id, dir: x.dir, kind: x.kind }));
    const allowance = Math.max(0, settings.newPerDay - newToday);
    const news = unlocked.slice(0, Math.max(0, settings.newPerDay - newWritten)).concat(alternate(fresh).slice(0, allowance)).map(x => ({ id: x.id, dir: x.dir, kind: 'new' }));
    const queue = [];
    let ri = 0, ni = 0;
    while (ri < reviews.length || ni < news.length) {
      for (let k = 0; k < 3 && ri < reviews.length; k++) queue.push(reviews[ri++]);
      if (ni < news.length) queue.push(news[ni++]);
    }
    return queue;
  }

  // Record an answer: new memory state for the card, plus one line in the review log.
  // Extra practice (weak letters, stubborn words) is logged for Patterns but leaves the schedule alone.
  function gradeItem(project, item, grade, today, mark, typed, practice, mode) {
    const prev = getState(project, item.id, item.dir);
    const before = prev ? prev.st : 'new';
    if (practice) {
      const pe = { t: today, c: item.id, d: item.dir === 'recall' ? 'r' : 'p', g: grade, v: mark ? mark.verdict : 'self', st: 'p' };
      if (mode) pe.m = mode;
      if (typed !== undefined && typed !== null && String(typed).trim()) pe.a = squash(typed).slice(0, 80);
      if (mark && item.dir === 'produce' && mark.matched) pe.e = mark.matched;
      if (mark && mark.slips && mark.slips.length) pe.sl = mark.slips;
      project.log.push(pe);
      return { state: prev, requeue: false };
    }
    const next = reviewState(toDays(prev), grade, dayNum(today), project.settings.retention);
    project.states[item.id] = project.states[item.id] || {};
    project.states[item.id][item.dir] = toIso(next);
    const entry = { t: today, c: item.id, d: item.dir === 'recall' ? 'r' : 'p', g: grade, v: mark ? mark.verdict : 'self', st: { new: 'n', learning: 'l', review: 'r', relearning: 'x' }[before] };
    if (typed !== undefined && typed !== null && String(typed).trim()) entry.a = squash(typed).slice(0, 80);
    if (mark && item.dir === 'produce' && mark.matched) entry.e = mark.matched;
    if (mark && mark.slips && mark.slips.length) entry.sl = mark.slips;
    project.log.push(entry);
    return { state: project.states[item.id][item.dir], requeue: next.st === 'learning' || next.st === 'relearning' };
  }

  // ---------------------------------------------------------------- words in something you are reading

  function textTokens(text) {
    const out = [];
    const re = /[\p{L}\p{M}]+/gu;
    let m;
    while ((m = re.exec(text))) out.push({ w: m[0], i: m.index });
    return out;
  }
  function sentenceAt(text, i) {
    const stop = '.!?。！？\n';
    let a = i, b = i;
    while (a > 0 && !stop.includes(text[a - 1])) a--;
    while (b < text.length && !stop.includes(text[b])) b++;
    return squash(text.slice(a, Math.min(text.length, b + 1))).slice(0, 160);
  }
  // Which words in a text you are not drilling yet. Czech and Slovak words change their endings, so a word
  // counts as known when its first letters match a word in your deck ("vlakem" is "vlak"). Mandarin is split
  // by the longest words your deck knows; unknown characters next to each other are kept together.
  function wordsInText(project, text, lang) {
    const t = nfc(text);
    const L = lang || guessLang(t) || project.settings.defaultLang || 'cs';
    const cards = project.cards.filter(c => c.lang === L && !c.suspended);
    const known = new Map(), unknown = new Map();
    let total = 0;
    const add = (map, word, i, cardId) => {
      const e = map.get(word);
      if (e) e.n++; else map.set(word, { word, n: 1, at: i, sentence: sentenceAt(t, i), card: cardId || null });
    };
    if (L === 'zh') {
      const words = new Map();
      cards.forEach(c => termAlts(c.term).forEach(w => { const x = w.replace(/\s+/g, ''); if (CJK.test(x) && !words.has(x)) words.set(x, c.id); }));
      const longest = Math.max(1, ...Array.from(words.keys()).map(w => Array.from(w).length));
      const re = /[㐀-䶿一-鿿豈-﫿]+/g;
      let m;
      while ((m = re.exec(t))) {
        const run = Array.from(m[0]);
        let i = 0, pending = '', pendingAt = 0;
        const flush = () => { if (pending) { add(unknown, pending, pendingAt); total++; pending = ''; } };
        while (i < run.length) {
          let hit = 0;
          for (let n = Math.min(longest, run.length - i); n > 0; n--) if (words.has(run.slice(i, i + n).join(''))) { hit = n; break; }
          if (hit) { flush(); const w = run.slice(i, i + hit).join(''); add(known, w, m.index + i, words.get(w)); total++; i += hit; }
          else { if (!pending) pendingAt = m.index + i; pending += run[i]; i++; if (Array.from(pending).length >= 4) flush(); }
        }
        flush();
      }
    } else {
      const stems = new Map();
      cards.forEach(c => termAlts(c.term).forEach(w => textTokens(lower(w)).forEach(tok => {
        const b = stripMarks(tok.w);
        const ch = Array.from(b);
        const k = ch.length > 5 ? ch.slice(0, 5).join('') : b;
        if (!stems.has(k)) stems.set(k, c.id);
        // káva -> kávu, kávy: a short word is also known by its stem without the last letter.
        if (ch.length >= 4 && ch.length <= 5 && !stems.has(ch.slice(0, -1).join(''))) stems.set(ch.slice(0, -1).join(''), c.id);
      })));
      const match = key => {
        if (stems.has(key)) return stems.get(key);
        const ch = Array.from(key);
        for (let k = Math.min(5, ch.length); k > 2; k--) if (ch.length - k <= 4 && stems.has(ch.slice(0, k).join(''))) return stems.get(ch.slice(0, k).join(''));
        return null;
      };
      textTokens(t).forEach(tok => {
        const w = lower(tok.w);
        if (Array.from(w).length < 2) return;
        total++;
        const id = match(stripMarks(w));
        if (id) add(known, w, tok.i, id); else add(unknown, w, tok.i);
      });
    }
    const order = (a, b) => b.n - a.n || a.at - b.at;
    const kn = Array.from(known.values()).sort(order), un = Array.from(unknown.values()).sort(order);
    const knownCount = kn.reduce((n, x) => n + x.n, 0);
    return { lang: L, tokens: total, knownTokens: knownCount, share: total ? round6(knownCount / total) : 0, known: kn, unknown: un };
  }

  // ---------------------------------------------------------------- ready by a date

  // A small seeded random number generator, identical in the Python companion.
  function mulberry32(seed) {
    let a = seed >>> 0;
    return function () {
      a = (a + 0x6d2b79f5) >>> 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a) >>> 0;
      t = ((t + Math.imul(t ^ (t >>> 7), 61 | t)) >>> 0) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  // How to know a list of words by a date (an exam, a trip, the end of a course). New words are spread over the
  // days before it, leaving a few days at the end for revision only; then the schedule is played forward many
  // times, remembering each word with the chance FSRS gives it, to estimate the daily load and how much of the
  // list you would recall on the day. About 8 seconds an answer.
  function planForDate(project, today, opts) {
    const o = Object.assign({ target: null, lang: '', tag: '', minutes: 20, perDay: 0, runs: 16, secondsPerAnswer: 8 }, opts || {});
    const T0 = dayNum(today), T1 = dayNum(o.target);
    if (T1 === null) return { error: 'Choose the date you want to be ready by.' };
    const days = T1 - T0;
    if (days < 1) return { error: 'Choose a date after today.' };
    if (days > 730) return { error: 'Choose a date within two years.' };
    const retention = project.settings.retention || 0.9;
    const scope = project.cards.filter(c => !c.suspended && (!o.lang || c.lang === o.lang) && (!o.tag || c.tags.includes(o.tag)));
    if (!scope.length) return { error: 'No words match that choice.' };
    const dirs = dirsFor(project.settings);
    const isNew = c => { const s = toDays(getState(project, c.id, dirs[0])); return !s || s.st === 'new'; };
    const fresh = alternate(scope.filter(isNew).map(c => ({ id: c.id, lang: c.lang })));
    const spare = Math.min(7, Math.floor(days / 4));
    const learnDays = Math.max(1, days - spare);
    const perDay = o.perDay > 0 ? Math.round(o.perDay) : Math.ceil(fresh.length / learnDays);
    const newDays = perDay ? Math.ceil(fresh.length / perDay) : 0;
    const daily = [];
    for (let d = 0; d <= days; d++) daily.push({ date: dayStr(T0 + d), new: 0, reviews: 0, answers: 0 });
    let recallSum = 0;
    const rng = mulberry32(parseInt(fnv1a(today + '|' + o.target + '|' + scope.length), 16));
    const runs = Math.max(1, o.runs);
    for (let run = 0; run < runs; run++) {
      const sim = new Map();
      scope.forEach(c => {
        const started = dirs.some(dir => { const st = toDays(getState(project, c.id, dir)); return st && st.st !== 'new'; });
        dirs.forEach(dir => {
          const st = toDays(getState(project, c.id, dir));
          if (st && st.st !== 'new') sim.set(c.id + '|' + dir, Object.assign({}, st));
          else if (started) sim.set(c.id + '|' + dir, { st: 'new', due: T0, pending: true });
        });
      });
      for (let d = 0; d <= days; d++) {
        const day = T0 + d;
        const row = daily[d];
        sim.forEach((st, key) => {
          if (st.due > day) return;
          const p = st.st === 'review' ? forgetting(Math.max(0, day - st.last), st.s) : 0.85;
          let g = rng() < p ? 3 : 1;
          let next = reviewState(st, g, day, retention);
          row.reviews += 1 / runs; row.answers += 1 / runs;
          // A miss or a word still being learnt comes back the same day until it sticks.
          for (let k = 0; k < 3 && (next.st === 'learning' || next.st === 'relearning'); k++) { next = reviewState(next, rng() < 0.85 ? 3 : 1, day, retention); row.answers += 1 / runs; }
          if (next.st !== 'review') next = Object.assign({}, next, { due: day + 1 });
          sim.set(key, next);
        });
        if (d < learnDays) {
          fresh.slice(d * perDay, (d + 1) * perDay).forEach(f => {
            dirs.forEach((dir, k) => {
              const key = f.id + '|' + dir;
              if (k > 0) { sim.set(key, { st: 'new', due: day + 1, pending: true }); return; }
              let st = reviewState(null, 3, day, retention);
              st = reviewState(st, 3, day, retention);
              sim.set(key, st);
              row.new += 1 / runs; row.answers += 2 / runs;
            });
          });
        }
        // Writing a word starts the day after you first read it.
        sim.forEach((st, key) => {
          if (!st.pending || st.due > day) return;
          let s2 = reviewState(null, 3, day, retention);
          s2 = reviewState(s2, 3, day, retention);
          sim.set(key, s2);
          row.answers += 2 / runs;
        });
      }
      let r = 0, n = 0;
      sim.forEach(st => { if (st.st && st.st !== 'new' && !st.pending) { r += forgetting(Math.max(0, T1 - st.last), st.s); n++; } });
      const total = scope.length * dirs.length;
      recallSum += n ? r / total : 0;
    }
    const secs = o.secondsPerAnswer;
    const out = daily.map(x => ({ date: x.date, new: Math.round(x.new), reviews: Math.round(x.reviews), answers: Math.round(x.answers), minutes: Math.round(x.answers * secs / 60) }));
    const minutes = out.map(x => x.minutes);
    const peak = out.reduce((a, b) => (b.minutes > a.minutes ? b : a), out[0]);
    const avg = round6(minutes.reduce((a, b) => a + b, 0) / out.length);
    const lastNew = newDays ? dayStr(T0 + Math.min(newDays, learnDays) - 1) : null;
    const reach = perDay ? Math.min(fresh.length, perDay * learnDays) : 0;
    return {
      target: o.target, today, days, words: scope.length, newWords: fresh.length, started: scope.length - fresh.length,
      perDay, newDays: Math.min(newDays, learnDays), lastNewDate: lastNew, spareDays: days - Math.min(newDays, learnDays), reach,
      readiness: round6(recallSum / runs), avgMinutes: avg, peakMinutes: peak.minutes, peakDate: peak.date,
      budget: o.minutes, fits: avg <= o.minutes, daily: out, lang: o.lang || null, tag: o.tag || null
    };
  }
  function planIcs(plan, opts) {
    const o = Object.assign({ time: '19:30' }, opts || {});
    const hm = /^(\d{1,2}):(\d{2})$/.exec(o.time) || [0, '19', '30'];
    const hh = String(Math.min(23, +hm[1])).padStart(2, '0'), mm = String(Math.min(59, +hm[2])).padStart(2, '0');
    const what = (plan.tag || (plan.lang ? langName(plan.lang) : 'your words'));
    const lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Hacek//Study plan//EN', 'CALSCALE:GREGORIAN', icsFold('X-WR-CALNAME:' + icsText('Háček plan: ' + what))];
    plan.daily.forEach(d => {
      if (!d.answers) return;
      const ds = d.date.replace(/-/g, '');
      const len = Math.max(10, Math.min(120, d.minutes + 5));
      const endMin = +hh * 60 + +mm + len;
      const endDate = dayStr(dayNum(d.date) + Math.floor(endMin / 1440)).replace(/-/g, '');
      const eh = String(Math.floor((endMin % 1440) / 60)).padStart(2, '0'), em = String(endMin % 60).padStart(2, '0');
      const summary = 'Háček: ' + (d.new ? d.new + ' new + ' : '') + 'about ' + d.reviews + ' review' + (d.reviews === 1 ? '' : 's') + ' (' + (d.minutes ? d.minutes : 'under 1') + ' min)';
      lines.push('BEGIN:VEVENT', 'UID:hacek-plan-' + ds + '-' + fnv1a(plan.target + what + ds) + '@hacek.invalid', 'DTSTAMP:' + plan.today.replace(/-/g, '') + 'T000000Z',
        'DTSTART:' + ds + 'T' + hh + mm + '00', 'DTEND:' + endDate + 'T' + eh + em + '00', icsFold('SUMMARY:' + icsText(summary)),
        icsFold('DESCRIPTION:' + icsText('Plan to know ' + what + ' by ' + longDate(plan.target) + '. Estimated, not exact: open Háček for the real count.')), 'END:VEVENT');
    });
    lines.push('END:VCALENDAR');
    return lines.join('\r\n') + '\r\n';
  }

  // ---------------------------------------------------------------- patterns in your answers

  function analyse(project, today) {
    const settings = Object.assign(defaultSettings(), project.settings || {});
    const T = dayNum(today);
    const byId = new Map(project.cards.map(c => [c.id, c]));
    const letters = {}, added = {};
    let iy = 0, iyOpp = 0;
    const toneOpp = { 1: 0, 2: 0, 3: 0, 4: 0 };
    const conf = {};
    [1, 2, 3, 4].forEach(e => { conf[e] = { 0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0 }; });
    const verdicts = {};
    project.log.forEach(e => {
      verdicts[e.v] = (verdicts[e.v] || 0) + 1;
      const card = byId.get(e.c);
      if (!card || e.d !== 'p' || !e.e) return;
      if (card.lang === 'zh') {
        if (!['right', 'tone', 'override'].includes(e.v)) return;
        const p = parsePinyin(e.e);
        if (!p.ok) return;
        p.syllables.forEach(s => { if (s.tone && s.tone !== 5) toneOpp[s.tone]++; });
        (e.sl || []).forEach(s => { if ((s[0] === 'tone' || s[0] === 'tone-missing') && conf[s[1]]) conf[s[1]][s[2]]++; });
        return;
      }
      if (!['right', 'accent', 'spelling', 'override'].includes(e.v)) return;
      clusters(e.e).forEach(cl => {
        const b = baseOf(cl);
        if (b === 'i' || b === 'y') iyOpp++;
        if (!marksOf(cl)) return;
        if (!letters[cl]) letters[cl] = { letter: cl, mark: markName(marksOf(cl)), opp: 0, dropped: 0, swapped: 0, words: {} };
        letters[cl].opp++;
      });
      (e.sl || []).forEach(s => {
        if (s[0] === 'dropped' || s[0] === 'swapped') {
          const L = letters[s[1]];
          if (!L) return;
          L[s[0]]++;
          L.words[card.term] = (L.words[card.term] || 0) + 1;
          if (s[0] === 'swapped') { L.swaps = L.swaps || {}; L.swaps[s[2]] = (L.swaps[s[2]] || 0) + 1; }
        } else if (s[0] === 'added') added[s[2]] = (added[s[2]] || 0) + 1;
        else if (s[0] === 'iy') iy++;
      });
    });
    const letterList = Object.values(letters).map(L => {
      const slips = L.dropped + L.swapped;
      const words = Object.keys(L.words).sort((a, b) => L.words[b] - L.words[a] || (a < b ? -1 : 1)).slice(0, 5);
      const swapTo = L.swaps ? Object.keys(L.swaps).sort((a, b) => L.swaps[b] - L.swaps[a] || (a < b ? -1 : 1))[0] : null;
      return { letter: L.letter, mark: L.mark, opp: L.opp, dropped: L.dropped, swapped: L.swapped, swapTo, slips, rate: L.opp ? round6(slips / L.opp) : 0, words };
    }).sort((a, b) => b.slips - a.slips || b.rate - a.rate || (a.letter < b.letter ? -1 : 1));
    const marks = {};
    letterList.forEach(L => { const m = marks[L.mark] || (marks[L.mark] = { mark: L.mark, opp: 0, slips: 0 }); m.opp += L.opp; m.slips += L.slips; });
    const toneTotal = Object.values(toneOpp).reduce((a, b) => a + b, 0);
    const toneSlips = [];
    [1, 2, 3, 4].forEach(e => [0, 1, 2, 3, 4, 5].forEach(t => { if (conf[e][t]) toneSlips.push({ e, t, n: conf[e][t] }); }));
    toneSlips.sort((a, b) => b.n - a.n || a.e - b.e || a.t - b.t);

    // Retention: first answer of the day on cards that were already learnt.
    const seen = new Set();
    const ret = { all: [0, 0], recall: [0, 0], produce: [0, 0] };
    const retLang = {};
    project.log.forEach(e => {
      if (e.st !== 'r') return;
      const k = e.c + e.d + e.t;
      if (seen.has(k)) return;
      seen.add(k);
      const card = byId.get(e.c);
      const ok = e.g >= 2 ? 1 : 0;
      const dir = e.d === 'r' ? 'recall' : 'produce';
      ret.all[0]++; ret.all[1] += ok; ret[dir][0]++; ret[dir][1] += ok;
      if (card) { const r = retLang[card.lang] || (retLang[card.lang] = [0, 0]); r[0]++; r[1] += ok; }
    });

    const fails = {}, reviews = {};
    project.log.forEach(e => { reviews[e.c] = (reviews[e.c] || 0) + 1; if (e.g === 1) fails[e.c] = (fails[e.c] || 0) + 1; });
    const leeches = [];
    project.cards.forEach(c => {
      const s = project.states[c.id] || {};
      const lapses = Math.max(s.recall ? s.recall.lapses || 0 : 0, s.produce ? s.produce.lapses || 0 : 0);
      const f = fails[c.id] || 0, n = reviews[c.id] || 0;
      if (lapses >= settings.leechLapses || (n >= 6 && f / n >= 0.5)) leeches.push({ id: c.id, term: c.term, meaning: c.meaning, lang: c.lang, lapses, fails: f, reviews: n, suspended: !!c.suspended });
    });
    leeches.sort((a, b) => b.fails - a.fails || b.lapses - a.lapses || (a.term < b.term ? -1 : 1));

    const forecast = [];
    for (let i = 0; i < 30; i++) forecast.push({ date: dayStr(T + i), due: 0 });
    let learnt = 0, rSum = 0, rN = 0, started = 0;
    project.cards.forEach(c => {
      if (c.suspended) return;
      const s = project.states[c.id] || {};
      let any = false;
      ['recall', 'produce'].forEach(dir => {
        const st = s[dir];
        if (!st || st.st === 'new') return;
        any = true;
        const due = dayNum(st.due);
        const i = Math.max(due, T) - T;
        if (i < 30) forecast[i].due++;
        if (st.st === 'review') { learnt++; const r = retrievability(st, today); if (r !== null) { rSum += r; rN++; } }
      });
      if (any) started++;
    });
    const activity = [];
    const byDay = {};
    project.log.forEach(e => { const d = byDay[e.t] || (byDay[e.t] = { n: 0, ok: 0 }); d.n++; if (e.g >= 3) d.ok++; });
    for (let i = 27; i >= 0; i--) { const d = dayStr(T - i); activity.push({ date: d, reviews: byDay[d] ? byDay[d].n : 0, right: byDay[d] ? byDay[d].ok : 0 }); }
    const days = Object.keys(byDay).sort();
    let streak = 0;
    for (let i = byDay[today] ? 0 : 1; byDay[dayStr(T - i)]; i++) streak++;
    const langs = {};
    project.cards.forEach(c => { if (!c.suspended) langs[c.lang] = (langs[c.lang] || 0) + 1; });
    const queue = buildQueue(project, today);
    // The headline letter: the highest slip rate among letters you have written often enough to judge.
    const judged = letterList.filter(L => L.opp >= 15 && L.slips >= 3);
    const top = judged.slice().sort((a, b) => b.rate - a.rate || b.slips - a.slips || (a.letter < b.letter ? -1 : 1))[0] || letterList.find(L => L.opp >= 3 && L.slips > 0) || null;
    return {
      cards: project.cards.filter(c => !c.suspended).length, suspended: project.cards.filter(c => c.suspended).length,
      langs, started, learnt, meanRecall: rN ? round6(rSum / rN) : null,
      dueToday: queue.filter(q => q.kind !== 'new').length, newToday: queue.filter(q => q.kind === 'new').length,
      answers: project.log.length, daysActive: days.length, firstDay: days[0] || null, lastDay: days[days.length - 1] || null, streak,
      verdicts, letters: letterList, marks: Object.values(marks).sort((a, b) => b.slips - a.slips || (a.mark < b.mark ? -1 : 1)),
      added: Object.keys(added).sort().map(k => ({ letter: k, n: added[k] })), iy: { slips: iy, opp: iyOpp },
      tones: { opp: toneOpp, total: toneTotal, matrix: conf, slips: toneSlips },
      retention: { all: ret.all, recall: ret.recall, produce: ret.produce, byLang: retLang },
      leeches, forecast, activity, top
    };
  }

  // ---------------------------------------------------------------- things to take away

  function esc(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }
  function flat(s) { return squash(String(s || '').replace(/[\t\r\n]+/g, ' ')); }
  function ankiField(s) { return /["\t\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; }
  function pickCards(project, filter) {
    const f = filter || {};
    return project.cards.filter(c => !c.suspended && (!f.lang || c.lang === f.lang) && (!f.tag || c.tags.includes(f.tag)));
  }
  function toAnki(project, filter) {
    const lines = ['#separator:tab', '#html:true', '#notetype:Basic (and reversed card)', '#deck column:3', '#tags column:4'];
    pickCards(project, filter).forEach(c => {
      const front = esc(flat(c.term)) + (c.reading ? '<br>' + esc(flat(c.reading)) : '');
      const back = esc(flat(c.meaning)) + (c.notes ? '<br><small>' + esc(flat(c.notes)) + '</small>' : '');
      const deck = 'H\u00e1\u010dek::' + langName(c.lang);
      const tags = ['hacek'].concat(c.tags.map(t => flat(t).replace(/\s+/g, '_'))).join(' ');
      lines.push([front, back, deck, tags].map(ankiField).join('\t'));
    });
    return lines.join('\n') + '\n';
  }
  function toQuizlet(project, filter) {
    return pickCards(project, filter).map(c => flat(c.term) + (c.reading ? ' (' + flat(c.reading) + ')' : '') + '\t' + flat(c.meaning)).join('\n') + '\n';
  }
  function csvCell(v) {
    let s = v === null || v === undefined ? '' : String(v);
    if (/^([=+@]|-[\d=+@(])/.test(s)) s = "'" + s;
    return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }
  function toCsv(project, filter) {
    const head = ['id', 'language', 'word', 'pinyin', 'meaning', 'notes', 'tags', 'source', 'added', 'recall_state', 'recall_due', 'recall_stability_days', 'write_state', 'write_due', 'write_stability_days', 'lapses', 'suspended'];
    const rows = [head];
    pickCards(project, Object.assign({ all: true }, filter)).concat((filter && filter.withSuspended) ? project.cards.filter(c => c.suspended) : []).forEach(c => {
      const s = project.states[c.id] || {}, r = s.recall || {}, p = s.produce || {};
      rows.push([c.id, langName(c.lang), c.term, c.reading, c.meaning, c.notes, c.tags.join('; '), c.source, c.added || '', r.st || 'new', r.due || '', r.s === undefined ? '' : r.s, p.st || 'new', p.due || '', p.s === undefined ? '' : p.s, Math.max(r.lapses || 0, p.lapses || 0), c.suspended ? 'yes' : '']);
    });
    return '\ufeff' + rows.map(r => r.map(csvCell).join(',')).join('\r\n') + '\r\n';
  }
  function icsText(s) { return String(s).replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\n/g, '\\n'); }
  function icsFold(line) {
    const out = [];
    let cur = '', bytes = 0;
    for (const ch of line) {
      const n = utf8(ch).length;
      if (bytes + n > 74) { out.push(cur); cur = ' '; bytes = 1; }
      cur += ch; bytes += n;
    }
    out.push(cur);
    return out.join('\r\n');
  }
  function toIcs(project, today, opts) {
    const o = Object.assign({ time: project.settings.reminderTime || '19:30', days: 14, minutes: 15 }, opts || {});
    const a = analyse(project, today);
    const hm = /^(\d{1,2}):(\d{2})$/.exec(o.time) || [0, '19', '30'];
    const hh = String(Math.min(23, +hm[1])).padStart(2, '0'), mm = String(Math.min(59, +hm[2])).padStart(2, '0');
    const endMin = +hh * 60 + +mm + o.minutes;
    const endDays = Math.floor(endMin / 1440);
    const eh = String(Math.floor((endMin % 1440) / 60)).padStart(2, '0'), em = String(endMin % 60).padStart(2, '0');
    const stamp = today.replace(/-/g, '') + 'T000000Z';
    const lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Hacek//Vocabulary reviews//EN', 'CALSCALE:GREGORIAN', 'X-WR-CALNAME:H\u00e1\u010dek reviews'];
    let events = 0;
    a.forecast.slice(0, o.days).forEach((f, i) => {
      const extra = i === 0 ? a.newToday : project.settings.newPerDay;
      if (!f.due && !extra) return;
      const d = f.date.replace(/-/g, '');
      const summary = 'H\u00e1\u010dek: ' + f.due + ' review' + (f.due === 1 ? '' : 's') + (extra ? ' + up to ' + extra + ' new' : '');
      lines.push('BEGIN:VEVENT', 'UID:hacek-' + d + '-' + fnv1a(project.cards.length + ':' + d) + '@hacek.invalid', 'DTSTAMP:' + stamp,
        'DTSTART:' + d + 'T' + hh + mm + '00', 'DTEND:' + dayStr(dayNum(f.date) + endDays).replace(/-/g, '') + 'T' + eh + em + '00', icsFold('SUMMARY:' + icsText(summary)),
        icsFold('DESCRIPTION:' + icsText('Open your H\u00e1\u010dek deck and drill. Count worked out on ' + today + '; it changes as you review.')),
        'BEGIN:VALARM', 'ACTION:DISPLAY', 'TRIGGER:PT0M', icsFold('DESCRIPTION:' + icsText(summary)), 'END:VALARM', 'END:VEVENT');
      events++;
    });
    lines.push('END:VCALENDAR');
    return { text: lines.join('\r\n') + '\r\n', events };
  }

  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  function longDate(iso) { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || ''); return m ? (+m[3]) + ' ' + MONTHS[+m[2] - 1] + ' ' + m[1] : String(iso); }

  const TONE_WORDS = { 0: 'no tone mark', 1: 'tone 1', 2: 'tone 2', 3: 'tone 3', 4: 'tone 4', 5: 'neutral tone' };
  function slipLabel(s) {
    if (s[0] === 'dropped') return markName(marksOf(s[1])) + ' missing on ' + s[1];
    if (s[0] === 'swapped') return s[1] + ' written as ' + s[2];
    if (s[0] === 'added') return 'extra accent: ' + s[2] + ' for ' + s[1];
    if (s[0] === 'iy') return s[1] + ' written as ' + s[2];
    if (s[0] === 'tone') return syllableWithMark(s[3], s[1]) + ' written with ' + TONE_WORDS[s[2]];
    if (s[0] === 'tone-missing') return syllableWithMark(s[3], s[1]) + ' written with no tone mark';
    return s.join(' ');
  }
  function sessionSummary(project, today) {
    const byId = new Map(project.cards.map(c => [c.id, c]));
    const todays = project.log.filter(e => e.t === today);
    if (!todays.length) return 'No answers yet on ' + longDate(today) + '.';
    const first = new Map();
    todays.forEach(e => { const k = e.c + e.d; if (!first.has(k)) first.set(k, e); });
    const firsts = Array.from(first.values());
    const ok = firsts.filter(e => e.g >= 3).length;
    const news = Array.from(new Set(todays.filter(e => e.st === 'n').map(e => e.c))).map(id => byId.get(id)).filter(Boolean);
    const slipCount = {};
    todays.forEach(e => (e.sl || []).forEach(s => { const k = slipLabel(s); slipCount[k] = (slipCount[k] || 0) + 1; }));
    const shaky = Array.from(new Set(todays.filter(e => e.g === 1).map(e => e.c))).map(id => byId.get(id)).filter(Boolean);
    const lines = ['H\u00e1\u010dek, ' + longDate(today) + ': ' + todays.length + ' answers, ' + ok + ' of ' + firsts.length + ' right first time (' + Math.round(100 * ok / firsts.length) + '%).'];
    if (news.length) lines.push('New words: ' + news.length + ' (' + news.slice(0, 8).map(c => c.term).join(', ') + (news.length > 8 ? ', ...' : '') + ').');
    const sl = Object.keys(slipCount).sort((a, b) => slipCount[b] - slipCount[a] || (a < b ? -1 : 1));
    if (sl.length) lines.push('Slips: ' + sl.slice(0, 5).map(k => k + (slipCount[k] > 1 ? ' (' + slipCount[k] + ' times)' : '')).join('; ') + (sl.length > 5 ? '; and ' + (sl.length - 5) + ' more' : '') + '.');
    if (shaky.length) lines.push('Still shaky: ' + shaky.slice(0, 8).map(c => c.term).join(', ') + '.');
    return lines.join('\n');
  }
  function sheetRows(project, filter) {
    // Each sort key is worked out once: thousands of words sort in a blink.
    const keyed = pickCards(project, filter).map(c => ({ c, k: c.lang + '\u0000' + collationKey(c.term, c.lang) }));
    keyed.sort((a, b) => (a.k < b.k ? -1 : a.k > b.k ? 1 : 0));
    return keyed.map(({ c }) => ({ id: c.id, lang: c.lang, term: c.term, reading: c.reading, meaning: c.meaning, notes: c.notes, tags: c.tags }));
  }
  // Practice words for your weakest letters: the ones you slipped on first, then others from your deck.
  function practiceSets(project, analysis, limit) {
    const n = limit || 4;
    return analysis.letters.filter(L => L.slips > 0).slice(0, n).map(L => {
      const words = L.words.slice();
      project.cards.forEach(c => { if (!c.suspended && c.lang !== 'zh' && clusters(lower(c.term)).includes(L.letter) && !words.includes(c.term) && words.length < 10) words.push(c.term); });
      return { letter: L.letter, mark: L.mark, slips: L.slips, opp: L.opp, words };
    });
  }
  function templateCsv() {
    return '\ufeffword,pinyin,meaning,notes,tags,language\r\n'
      + 'd\u011bkuji,,thank you,formal,Lesson 1,Czech\r\n'
      + '\u0159eka,,river,f.,Lesson 2,Czech\r\n'
      + '\u010fakujem,,thank you,,Phrases,Slovak\r\n'
      + '\u8c22\u8c22,xie4xie5,thank you,,HSK 1,Mandarin\r\n';
  }

  // ---------------------------------------------------------------- project files

  function serialiseProject(project) { return JSON.stringify(project, null, 1) + '\n'; }
  function parseProject(text) {
    let p;
    try { p = JSON.parse(String(text).replace(/^\ufeff/, '')); } catch (e) { throw new Error('This file is not valid JSON, so it cannot be a H\u00e1\u010dek deck.'); }
    if (!p || p.format !== 'hacek-project') throw new Error('This file is not a saved H\u00e1\u010dek deck. To add words from it, bring it in under Words in instead.');
    if (p.version > VERSION) throw new Error('This deck was saved by a newer version of H\u00e1\u010dek.');
    const out = emptyProject(p.asAt || null);
    out.settings = Object.assign(defaultSettings(), p.settings || {});
    out.cards = Array.isArray(p.cards) ? p.cards.filter(c => c && c.id && c.term).map(c => Object.assign({ lang: 'xx', reading: '', meaning: '', notes: '', tags: [], source: '', line: 0, added: null }, c)) : [];
    out.states = p.states && typeof p.states === 'object' && !Array.isArray(p.states) ? p.states : {};
    out.log = Array.isArray(p.log) ? p.log.filter(e => e && e.c && e.t) : [];
    out.sources = Array.isArray(p.sources) ? p.sources : [];
    if (p.aliases && typeof p.aliases === 'object' && !Array.isArray(p.aliases)) out.aliases = p.aliases;
    return out;
  }
  // Move every date in a saved deck by the same number of days (the bundled sample is kept current this way).
  function rebaseProject(project, today) {
    if (!project.asAt) { project.asAt = today; return project; }
    const shift = dayNum(today) - dayNum(project.asAt);
    if (!shift) return project;
    const mv = d => (d ? addDays(d, shift) : d);
    Object.values(project.states).forEach(s => ['recall', 'produce'].forEach(dir => { if (s[dir]) { s[dir].due = mv(s[dir].due); s[dir].last = mv(s[dir].last); } }));
    project.log.forEach(e => { e.t = mv(e.t); });
    project.cards.forEach(c => { c.added = mv(c.added); });
    project.sources.forEach(s => { s.at = mv(s.at); });
    project.asAt = today;
    return project;
  }

  return {
    VERSION, nfc, stripMarks, squash, fnv1a, dayNum, dayStr, addDays, editDistance, clusters, markName, collationKey, compareTerms,
    decodeBytes, repairMojibake, cleanField, parseDelimited, sniffDelimiter,
    parsePinyin, pinyinMarks, pinyinNumbers, looksLikePinyin, syllableWithMark, SYLLABLES,
    guessLang, langName, langFromName, letterSignals, LANGS,
    detectFormat, readText, readSheets, xlsxSheets, odsSheets, zipEntries, splitGrammar, mapColumns,
    emptyProject, defaultSettings, entriesToCards, mergeCards, importText, importSheets, cardKey,
    runChecks, applyFix, applySafeFixes, aliasCard, meaningAlts, termAlts, coreMeaning,
    markAnswer, normTarget, reviewState, previewIntervals, retrievability, buildQueue, gradeItem, getState, nextInterval,
    analyse, sessionSummary, longDate, wordsInText, planForDate, planIcs, mulberry32, slipLabel, toAnki, toQuizlet, toCsv, toIcs, sheetRows, practiceSets, templateCsv,
    serialiseProject, parseProject, rebaseProject, FORMAT_LABELS
  };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = Hacek;
/* MODEL END */
