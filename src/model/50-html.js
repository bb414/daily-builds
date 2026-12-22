// ---------------------------------------------------------------------------
// Showing email HTML safely, and turning HTML into text and back

const DROP_WITH_CONTENT = new Set(['script', 'iframe', 'object', 'embed', 'applet', 'frame', 'frameset', 'noscript', 'template', 'title', 'xml', 'svg', 'math', 'video', 'audio']);
const DROP_TAG = new Set(['html', 'head', 'meta', 'link', 'base', 'form', 'input', 'button', 'select', 'option', 'textarea', 'o:p', 'param', 'source', 'track', 'portal']);
const URL_ATTRS = new Set(['href', 'src', 'background', 'poster', 'cite', 'action', 'xlink:href', 'longdesc', 'lowsrc', 'dynsrc', 'data', 'srcset', 'formaction']);
const TRACKER_URL = /\/(open|opened|track|tracking|pixel|beacon|o\.gif|wf\/open|e\/o)\b|[?&](open|track)=/i;

function decodeForCheck(v) {
  return v.replace(/&#x([0-9a-f]+);?/gi, (m, h) => String.fromCharCode(parseInt(h, 16)))
    .replace(/&#(\d+);?/g, (m, d) => String.fromCharCode(+d))
    .replace(/&colon;/gi, ':').replace(/&tab;|&newline;/gi, '').replace(/[\s\x00-\x1f]/g, '').toLowerCase();
}

function cidUri(opts, key) {
  return opts.cid && Object.prototype.hasOwnProperty.call(opts.cid, key) ? opts.cid[key] : '';
}

// CSS escapes (u\72l, \68ttp) are undone first, so nothing can be hidden from the checks.
function unescapeCss(css) {
  return css.replace(/\\([0-9a-fA-F]{1,6})[ \t\r\n\f]?/g, (m, hex) => {
    const cp = parseInt(hex, 16);
    return cp > 0 && cp < 0x110000 && !(cp >= 0xD800 && cp <= 0xDFFF) ? String.fromCodePoint(cp) : '\uFFFD';
  }).replace(/\\([^\r\n\f0-9a-fA-F])/g, '$1');
}

function sanitiseCss(css, opts, stats) {
  return unescapeCss(css)
    .replace(/@import[^;]*;?/gi, '')
    .replace(/expression\s*\(/gi, 'x(').replace(/behavior\s*:/gi, 'x:').replace(/-moz-binding/gi, 'x')
    .replace(/url\(\s*(['"]?)([^'")]*)\1\s*\)|(['"])\s*((?:https?:)?\/\/[^'"]*)\3/gi, (m, q, url, q2, bare) => {
      if (bare !== undefined) {
        stats.remote++;
        return opts.allowRemote ? m : '""';
      }
      const u = url.trim();
      const low = u.toLowerCase();
      if (low.startsWith('data:image/')) return m;
      if (low.startsWith('cid:')) {
        const uri = cidUri(opts, u.slice(4).replace(/[<>]/g, '').toLowerCase());
        return uri ? 'url("' + uri + '")' : 'none';
      }
      if (/^(https?:)?\/\//.test(low)) {
        stats.remote++;
        return opts.allowRemote ? m : 'none';
      }
      return 'none';
    });
}

function parseAttrs(s) {
  const out = [];
  const re = /([^\s"'>\/=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?/g;
  let m;
  while ((m = re.exec(s))) {
    out.push({ name: m[1].toLowerCase(), value: m[2] !== undefined ? m[2] : m[3] !== undefined ? m[3] : m[4] !== undefined ? m[4] : '' });
  }
  return out;
}

function attrQuote(v) { return '"' + v.replace(/"/g, '&quot;') + '"'; }

// opts: {cid: {lowercased content id: data URI}, allowRemote}
function sanitiseHtml(html, opts) {
  opts = opts || {};
  const stats = { remote: 0, tracking: 0, removed: 0 };
  const out = [];
  const len = html.length;
  let i = 0;
  while (i < len) {
    const lt = html.indexOf('<', i);
    if (lt < 0) { out.push(html.slice(i)); break; }
    out.push(html.slice(i, lt));
    if (html.startsWith('<!--', lt)) {
      const e = html.indexOf('-->', lt + 4);
      i = e < 0 ? len : e + 3;
      continue;
    }
    if (html[lt + 1] === '!' || html[lt + 1] === '?') {
      const gt = html.indexOf('>', lt);
      i = gt < 0 ? len : gt + 1;
      continue;
    }
    const m = /^<(\/?)([a-zA-Z][a-zA-Z0-9:-]*)/.exec(html.slice(lt, lt + 80));
    if (!m) { out.push('&lt;'); i = lt + 1; continue; }
    let j = lt + m[0].length, q = null;
    while (j < len) {
      const ch = html[j];
      if (q) { if (ch === q) q = null; } else if (ch === '"' || ch === "'") q = ch; else if (ch === '>') break;
      j++;
    }
    const inside = html.slice(lt + m[0].length, j);
    i = j + 1;
    const name = m[2].toLowerCase();
    const closing = m[1] === '/';
    if (DROP_WITH_CONTENT.has(name)) {
      if (!closing) {
        const re = new RegExp('</' + name.replace(':', '\\:') + '\\s*>', 'ig');
        re.lastIndex = i;
        const found = re.exec(html);
        i = found ? found.index + found[0].length : len;
        stats.removed++;
      }
      continue;
    }
    if (name === 'style') {
      if (closing) continue;
      const re = /<\/style\s*>/ig;
      re.lastIndex = i;
      const found = re.exec(html);
      const css = html.slice(i, found ? found.index : len);
      i = found ? found.index + found[0].length : len;
      out.push('<style>' + sanitiseCss(css, opts, stats).replace(/<\//g, '<\\/') + '</style>');
      continue;
    }
    if (DROP_TAG.has(name)) continue;
    const outName = name === 'body' ? 'div' : name;
    if (closing) { out.push('</' + outName + '>'); continue; }
    const attrs = parseAttrs(inside);
    const kept = [];
    let remote = null, w = '', h = '';
    for (const a of attrs) {
      if (a.name.startsWith('on') || a.name === 'srcdoc' || a.name === 'http-equiv' || a.name === 'formaction') { stats.removed++; continue; }
      if (outName === 'a' && (a.name === 'target' || a.name === 'rel')) continue; // links always open outside, with no way back
      if (a.name === 'width') w = a.value;
      if (a.name === 'height') h = a.value;
      if (a.name === 'style') { kept.push(['style', sanitiseCss(decodeEntities(a.value), opts, stats).replace(/&/g, '&amp;')]); continue; }
      if (URL_ATTRS.has(a.name)) {
        const low = decodeForCheck(a.value);
        if (/^(javascript|vbscript|livescript):/.test(low)) { stats.removed++; continue; }
        if (a.name === 'href') {
          if (/^(https?:|mailto:|tel:|#)/.test(low)) kept.push(['href', a.value]);
          continue;
        }
        if (a.name === 'src' || a.name === 'background' || a.name === 'poster') {
          if (low.startsWith('cid:')) {
            const uri = cidUri(opts, a.value.trim().slice(4).replace(/[<>]/g, '').toLowerCase());
            if (uri) kept.push([a.name, uri]);
            continue;
          }
          if (low.startsWith('data:image/')) { kept.push([a.name, a.value]); continue; }
          if (/^(https?:)?\/\//.test(low)) { remote = a; continue; }
        }
        continue;
      }
      kept.push([a.name, a.value]);
    }
    if (remote) {
      stats.remote++;
      const tiny = (/^[0-3](px)?$/.test(w.trim()) && /^[0-3](px)?$/.test(h.trim())) || TRACKER_URL.test(remote.value);
      if (tiny && outName === 'img') stats.tracking++;
      if (opts.allowRemote && !tiny) kept.push([remote.name, remote.value]);
      else if (outName === 'img') kept.push(['data-cc-remote', tiny ? 'tracker' : 'picture']);
    }
    if (outName === 'a') { kept.push(['target', '_blank']); kept.push(['rel', 'noopener noreferrer']); }
    if (name === 'body') kept.push(['class', 'cc-mailbody']);
    const selfClose = /\/\s*$/.test(inside);
    out.push('<' + outName + kept.map(([k, v]) => ' ' + k + '=' + attrQuote(v)).join('') + (selfClose ? ' /' : '') + '>');
  }
  return { html: out.join(''), stats };
}

const ENTITIES = {
  nbsp: ' ', amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", pound: '\u00A3', euro: '\u20AC', copy: '\u00A9',
  reg: '\u00AE', trade: '\u2122', hellip: '\u2026', ndash: '\u2013', mdash: '\u2014', lsquo: '\u2018', rsquo: '\u2019',
  ldquo: '\u201C', rdquo: '\u201D', bull: '\u2022', middot: '\u00B7', times: '\u00D7', deg: '\u00B0',
  eacute: '\u00E9', egrave: '\u00E8', aacute: '\u00E1', agrave: '\u00E0', ccedil: '\u00E7', uuml: '\u00FC',
  ouml: '\u00F6', auml: '\u00E4', szlig: '\u00DF', iacute: '\u00ED', oacute: '\u00F3', uacute: '\u00FA', ntilde: '\u00F1',
  zwnj: '', zwj: '', shy: '', lpar: '(', rpar: ')', colon: ':', sol: '/', bsol: '\\', semi: ';', comma: ',', period: '.',
  num: '#', excl: '!', quest: '?', lowbar: '_', lsqb: '[', rsqb: ']',
};

function decodeEntities(s) {
  return s.replace(/&(#x[0-9a-fA-F]+|#\d+|[a-zA-Z]+);/g, (m, e) => {
    if (e[0] === '#') {
      const code = e[1] === 'x' || e[1] === 'X' ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
      return code > 0 && code < 0x110000 ? String.fromCodePoint(code) : m;
    }
    const own = k => Object.prototype.hasOwnProperty.call(ENTITIES, k);
    return own(e) ? ENTITIES[e] : (own(e.toLowerCase()) ? ENTITIES[e.toLowerCase()] : m);
  });
}

// A readable text version of an HTML body, for search, previews and exports.
function htmlToText(html) {
  let s = html.replace(/<!--[\s\S]*?-->/g, '')
    .replace(/<(head|style|script|title|xml)\b[\s\S]*?<\/\1\s*>/gi, '')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/(p|div|tr|h[1-6]|li|table|blockquote|ul|ol|pre|section|article|header|footer)\s*>/gi, '\n')
    .replace(/<li\b[^>]*>/gi, '\n- ')
    .replace(/<(p|div|h[1-6]|table|blockquote|pre)\b[^>]*>/gi, '\n')
    .replace(/<t[dh]\b[^>]*>/gi, ' ')
    .replace(/<[^>]+>/g, '');
  s = decodeEntities(s).replace(/\u00A0/g, ' ').replace(/\r\n?/g, '\n');
  s = s.split('\n').map(l => l.replace(/[ \t]+/g, ' ').trim()).join('\n');
  return s.replace(/\n{3,}/g, '\n\n').trim();
}

// Links are found in the raw text, then everything is escaped, so <https://...> keeps its brackets outside.
function textToHtml(text) {
  const lines = text.split('\n').map(l => {
    let out = '', last = 0, m;
    const re = /\bhttps?:\/\/[^\s<>"]+[^\s<>".,;:!?)\]'>]/g;
    while ((m = re.exec(l))) {
      const url = escHtml(m[0]).replace(/"/g, '&quot;');
      out += escHtml(l.slice(last, m.index)) + '<a href="' + url + '" target="_blank" rel="noopener noreferrer">' + escHtml(m[0]) + '</a>';
      last = re.lastIndex;
    }
    out += escHtml(l.slice(last));
    return /^>/.test(l) ? '<span class="cc-quote">' + out + '</span>' : out;
  });
  return '<div class="cc-text">' + lines.join('\n') + '</div>';
}

function cidMap(msg) {
  const map = Object.create(null);
  for (const a of msg.attachments) {
    if (a.cid && /^image\//.test(a.type) && a.data && a.data.length < 8 * 1024 * 1024) {
      map[a.cid.toLowerCase()] = 'data:' + a.type + ';base64,' + base64Encode(a.data);
    }
  }
  return map;
}

const FRAME_STYLE = 'html{background:#fff}body{margin:0;padding:18px 20px;font:15px/1.55 -apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;color:#1f1b2d;word-wrap:break-word;overflow-wrap:anywhere}' +
  'img{max-width:100%;height:auto}table{max-width:100%}.cc-text{white-space:pre-wrap;font:inherit}.cc-quote{color:#6a6178}' +
  'img[data-cc-remote]{display:inline-block;min-width:18px;min-height:14px;background:repeating-linear-gradient(135deg,#f1dde2 0 6px,#fff 6px 12px);outline:1px dashed #c9a8b1}' +
  'img[data-cc-remote=tracker]{display:none}a{color:#3c3191}';

// The whole document a message is shown in, inside a sandboxed frame.
function frameDoc(msg, opts) {
  opts = opts || {};
  let body, stats = { remote: 0, tracking: 0, removed: 0 };
  if (msg.html && !opts.plain) {
    const r = sanitiseHtml(msg.html, { cid: cidMap(msg), allowRemote: !!opts.allowRemote });
    body = r.html; stats = r.stats;
  } else {
    body = textToHtml(msg.text || '');
  }
  const img = opts.allowRemote ? "data: https: http:" : 'data:';
  const csp = "default-src 'none'; img-src " + img + "; style-src 'unsafe-inline'; font-src data:; media-src data:";
  const doc = '<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="' + csp + '">' +
    '<meta name="viewport" content="width=device-width,initial-scale=1"><base target="_blank"><style>' + FRAME_STYLE + '</style></head><body>' + body + '</body></html>';
  return { doc, stats };
}
