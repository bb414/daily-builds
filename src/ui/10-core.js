(function () {
'use strict';

// ---------------------------------------------------------------------------
// Helpers

const $ = (s, el) => (el || document).querySelector(s);
const $$ = (s, el) => Array.from((el || document).querySelectorAll(s));

function h(tag, attrs) {
  const el = document.createElement(tag);
  if (attrs) {
    for (const k in attrs) {
      const v = attrs[k];
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'text') el.textContent = v;
      else if (k === 'html') el.innerHTML = v;
      else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
      else if (k === 'style') el.setAttribute('style', v);
      else el.setAttribute(k, v === true ? '' : v);
    }
  }
  for (let i = 2; i < arguments.length; i++) {
    const c = arguments[i];
    if (c === null || c === undefined || c === false) continue;
    if (Array.isArray(c)) c.forEach(x => x && el.append(x)); else el.append(c);
  }
  return el;
}

const plural = (n, one, many) => n + ' ' + (n === 1 ? one : (many || one + 's'));
const reduced = () => window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

const store = {
  get(k, d) { try { const v = window.localStorage.getItem('carbon-copy:' + k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } },
  set(k, v) { try { window.localStorage.setItem('carbon-copy:' + k, JSON.stringify(v)); return true; } catch (e) { return false; } },
};

let toastTimer = null;
function toast(text) {
  const t = $('#toast');
  t.textContent = text;
  t.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(hideToast, 4200);
}
function hideToast() { clearTimeout(toastTimer); $('#toast').classList.remove('show'); }

function download(name, data, type) {
  const blob = data instanceof Blob ? data : new Blob(Array.isArray(data) ? data : [data], { type: type || 'application/octet-stream' });
  const url = URL.createObjectURL(blob);
  const a = h('a', { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
  return blob.size;
}

function progress(fraction, text) {
  const p = $('#progress');
  if (fraction === null) { p.hidden = true; return; }
  p.hidden = false;
  $('#progress-fill').style.width = Math.round(Math.max(0, Math.min(1, fraction)) * 100) + '%';
  $('#progress-text').textContent = text;
}

const onPhone = () => !!window.matchMedia && window.matchMedia('(max-width: 860px)').matches;

const pause = () => new Promise(r => setTimeout(r, 0));

const LONG_DATE = { weekday: 'short', day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit' };
function fmtDate(msg, short) {
  if (msg.dateMs === null) return 'no date';
  const d = new Date(msg.dateMs);
  if (short) {
    const now = new Date();
    const sameYear = d.getFullYear() === now.getFullYear();
    return d.toLocaleDateString('en-GB', sameYear ? { day: 'numeric', month: 'short' } : { day: 'numeric', month: 'short', year: '2-digit' });
  }
  return d.toLocaleString('en-GB', LONG_DATE);
}

function kindOf(att) {
  const n = att.name.toLowerCase(), t = (att.type || '').toLowerCase();
  if (att.nested || t === 'message/rfc822' || /\.(eml|msg)$/.test(n)) return 'Messages';
  if (/^image\//.test(t) || /\.(png|jpe?g|gif|webp|heic|bmp|tiff?)$/.test(n)) return 'Pictures';
  if (/calendar|ics/.test(t) || /\.ics$/.test(n)) return 'Invitations';
  if (/\.(csv|xlsx?|ods|numbers|tsv)$/.test(n) || /spreadsheet|excel|csv/.test(t)) return 'Spreadsheets';
  if (/\.(pdf|docx?|odt|rtf|txt|pages|pptx?|odp|md)$/.test(n) || /pdf|word|text\/plain|presentation/.test(t)) return 'Documents';
  return 'Other';
}
const KIND_ORDER = ['Documents', 'Spreadsheets', 'Pictures', 'Invitations', 'Messages', 'Other'];

function typeWord(att) {
  const m = /\.([A-Za-z0-9]{1,5})$/.exec(att.name);
  if (m) return m[1].toUpperCase();
  return (att.type || 'file').split('/').pop().toUpperCase();
}

// ---------------------------------------------------------------------------
// State

const S = {
  files: [],          // {file, messages, sample}
  msgs: [],           // every message, in load order
  uniq: [],           // indices of the first copy of each distinct message, newest first
  dups: new Map(),    // key -> [indices]
  sel: null,          // index into msgs
  nested: [],         // stack of nested messages being read (attachments opened as messages)
  chip: 'all',
  grouped: false,
  convo: null,
  query: '',
  onlyFile: null,
  listLimit: 150,
  keep: new Set(store.get('keep', [])),
  why: store.get('why', {}),
  remote: new Set(),
  sampleMode: false,
  scheme: store.get('scheme', 'by-sender'),
  emlBy: store.get('emlBy', 'year'),
  folderOff: null,
  outputs: Object.assign({ eml: true, attachments: true, csv: true, archive: true, mbox: false, deleted: false }, store.get('outputs', {})),
  keepWhich: 'all',
  enclKind: 'all', enclSender: '', enclQuery: '', enclOff: new Set(),
  justLoaded: new Set(),
};

function saveKeep() {
  store.set('keep', Array.from(S.keep));
  store.set('why', S.why);
}

function keyOf(i) { return S.msgs[i]._key; }

function rebuildIndex() {
  S.dups = new Map();
  const keys = CC.groupKeys(S.msgs);
  S.msgs.forEach((m, i) => {
    m._key = keys[i];
    if (!S.dups.has(m._key)) S.dups.set(m._key, []);
    S.dups.get(m._key).push(i);
    if (m._search === undefined) {
      const vis = CC.visibleAttachments(m);
      m._files = vis.length;
      m._search = [m.subject, CC.formatAddress(m.from), m.to.map(CC.formatAddress).join(' '), m.cc.map(CC.formatAddress).join(' '),
        vis.map(a => a.name).join(' '), m.labels.join(' '), m.source ? m.source.file : '', (m.text || '').slice(0, 6000)].join(' \u0001 ').toLowerCase();
    }
  });
  S.uniq = Array.from(S.dups.values()).map(list => list[0]);
  S.uniq.sort((a, b) => {
    const x = S.msgs[a].dateMs, y = S.msgs[b].dateMs;
    if (x === y) return a - b;
    if (x === null) return 1;
    if (y === null) return -1;
    return y - x;
  });
  // Conversations, over the distinct messages only, each oldest first.
  const tk = CC.threadKeys(S.uniq.map(i => S.msgs[i]));
  S.threads = new Map();
  S.uniq.forEach((i, k) => { S.msgs[i]._thread = tk[k]; if (!S.threads.has(tk[k])) S.threads.set(tk[k], []); S.threads.get(tk[k]).push(i); });
  const when = i => (S.msgs[i].dateMs === null ? Infinity : S.msgs[i].dateMs);
  for (const list of S.threads.values()) list.sort((a, b) => when(a) - when(b) || a - b);
}

// Searches and filters go when files come or go, so nothing new arrives hidden behind an old one.
function clearFilters() {
  S.chip = 'all'; S.query = ''; S.onlyFile = null; S.convo = null; S.nested = [];
  S.enclKind = 'all'; S.enclSender = ''; S.enclQuery = '';
  $('#q').value = '';
}

function threadOf(i) { return (S.threads && S.threads.get(S.msgs[i]._thread)) || [i]; }

function copiesOf(i) { return S.dups.get(keyOf(i)) || [i]; }

function systemLabel(l) { return /^(opened|unread|important|starred|archived|category .*)$/i.test(l); }

function filtered() {
  const q = S.query.trim().toLowerCase();
  const words = q ? q.split(/\s+/) : [];
  const seen = new Set();
  return S.uniq.filter(i => {
    const m = S.msgs[i];
    if (S.grouped) { if (seen.has(m._thread)) return false; }
    if (S.onlyFile !== null && !copiesOf(i).some(j => S.msgs[j]._file === S.onlyFile)) return false;
    if (S.chip === 'files' && !m._files) return false;
    if (S.chip === 'kept' && !S.keep.has(m._key)) return false;
    if (S.chip === 'deleted' && !m.flags.deleted) return false;
    if (S.chip.startsWith('label:') && m.labels.indexOf(S.chip.slice(6)) < 0) return false;
    for (const w of words) if (m._search.indexOf(w) < 0) return false;
    if (S.grouped) seen.add(m._thread);
    return true;
  });
}
