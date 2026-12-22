// ---------------------------------------------------------------------------
// Conversations: which messages belong together, and which part of each
// message is new rather than quoted from the one before.

const REPLY_PREFIX = /^\s*((re|fw|fwd|aw|wg|sv|vs|odp|rif|tr|antw|ynt|enc|res|r)(\[\d+\])?\s*:\s*)+/i;

function normaliseSubject(s) {
  let t = (s || '').replace(/\s+/g, ' ').trim();
  for (let k = 0; k < 5; k++) {
    const before = t;
    t = t.replace(REPLY_PREFIX, '').replace(/^\[[^\]]{1,40}\]\s*/, '');
    if (t === before) break;
  }
  return t.toLowerCase().trim();
}

function people(m) {
  const out = new Set();
  for (const a of [m.from].concat(m.to, m.cc)) if (a && a.address) out.add(a.address.toLowerCase());
  return out;
}

// A conversation's title: a subject as written, without its reply and forward prefixes.
function conversationSubject(subject) {
  const s = subject || '(no subject)';
  const m = REPLY_PREFIX.exec(s);
  return m ? (s.slice(m[0].length) || '(no subject)') : s;
}

// One conversation key per message. Messages join when one answers another
// (In-Reply-To or References), when Gmail filed them in one thread, when they
// are copies of the same message, or when a reply ("Re:", "Fwd:" and their
// equivalents in other languages) shares its subject and a person with another.
function threadKeys(messages) {
  const n = messages.length;
  const parent = new Int32Array(n);
  for (let i = 0; i < n; i++) parent[i] = i;
  const find = i => { while (parent[i] !== i) { parent[i] = parent[parent[i]]; i = parent[i]; } return i; };
  const union = (a, b) => { a = find(a); b = find(b); if (a !== b) { if (a < b) parent[b] = a; else parent[a] = b; } };
  const keys = groupKeys(messages);
  const byKey = new Map(), byId = new Map(), byThread = new Map(), bySubject = new Map();
  messages.forEach((m, i) => {
    if (byKey.has(keys[i])) union(i, byKey.get(keys[i])); else byKey.set(keys[i], i);
    if (m.messageId) { const id = m.messageId.toLowerCase(); if (!byId.has(id)) byId.set(id, i); }
    if (m.threadId) { if (byThread.has(m.threadId)) union(i, byThread.get(m.threadId)); else byThread.set(m.threadId, i); }
  });
  messages.forEach((m, i) => {
    for (const r of [m.inReplyTo].concat(m.references)) {
      if (!r) continue;
      const j = byId.get(r.toLowerCase());
      if (j !== undefined) union(i, j);
    }
  });
  messages.forEach((m, i) => {
    const s = normaliseSubject(m.subject);
    if (s.length < 4) return;
    if (!bySubject.has(s)) bySubject.set(s, []);
    bySubject.get(s).push(i);
  });
  // The mailbox's owner is in nearly every message, so sharing them proves nothing:
  // anyone in more than half the messages (and at least three) is left out of the test.
  const seenIn = new Map();
  messages.forEach(m => { for (const p of people(m)) seenIn.set(p, (seenIn.get(p) || 0) + 1); });
  const owners = new Set();
  for (const [p, c] of seenIn) if (c >= 3 && c * 2 > n) owners.add(p);
  for (const list of bySubject.values()) {
    if (list.length < 2 || list.length > 400) continue;
    const isReply = list.map(i => REPLY_PREFIX.test(messages[i].subject || ''));
    const who = list.map(i => { const s = people(messages[i]); for (const o of owners) s.delete(o); return s; });
    for (let a = 0; a < list.length; a++) {
      for (let b = a + 1; b < list.length; b++) {
        if (!isReply[a] && !isReply[b]) continue;
        let shared = false;
        for (const p of who[a]) if (who[b].has(p)) { shared = true; break; }
        if (shared) union(list[a], list[b]);
      }
    }
  }
  return messages.map((m, i) => 'thread:' + keys[find(i)]);
}

const QUOTE_STARTS = [
  /^On [^\n]{1,200}(\n[^\n]{0,200})?(wrote|napsal|napsala|napísal|schrieb|a écrit|escribió|scrisse|schreef|skrev)\s*:[ \t]*$/m,
  /^Dne [^\n]{1,200}(\n[^\n]{0,200})?(napsal|napsala)\s*(\(a\))?\s*:[ \t]*$/m,
  /^-{2,}\s*(Original Message|Původní zpráva|Pôvodná správa|Ursprüngliche Nachricht|Message d'origine|Mensaje original)\s*-{2,}[ \t]*$/im,
  /^_{10,}[ \t]*\n(From|Od|Von|De): /m,
  /^(From|Od|Von|De): [^\n]+\n(Sent|Date|Odesláno|Gesendet|Envoyé|Datum): /m,
  /^>[^\n]*\n>/m,
];

const FORWARD_PREFIX = /^\s*(fw|fwd|wg|tr|enc|rv)\s*:/i;
const FORWARD_MARK = /^(-{2,}\s*(Forwarded message|Přeposlaná zpráva|Preposlaná správa|Weitergeleitete Nachricht)\s*-{2,}|Begin forwarded message:)/im;

// Split a message's text into what the sender wrote and the earlier
// messages quoted below it. Forwarded messages are left whole: there, the
// forwarded part is the point (Outlook forwards look like replies, so the
// subject is checked too).
function quotedSplit(text, subject) {
  text = text || '';
  let at = -1;
  for (const re of QUOTE_STARTS) {
    const m = re.exec(text);
    if (m && (at < 0 || m.index < at)) at = m.index;
  }
  if (at <= 0) return { fresh: text, quoted: '' };
  if (subject && FORWARD_PREFIX.test(subject)) return { fresh: text, quoted: '' };
  const fwd = FORWARD_MARK.exec(text);
  if (fwd && fwd.index <= at) return { fresh: text, quoted: '' };
  const fresh = text.slice(0, at).replace(/\s+$/, '');
  if (!fresh) return { fresh: text, quoted: '' };
  return { fresh, quoted: text.slice(at) };
}

// The messages of each conversation, oldest first: Map key -> [indices].
function conversations(messages) {
  const keys = threadKeys(messages);
  const map = new Map();
  keys.forEach((k, i) => { if (!map.has(k)) map.set(k, []); map.get(k).push(i); });
  for (const list of map.values()) list.sort((a, b) => (messages[a].dateMs === null ? Infinity : messages[a].dateMs) - (messages[b].dateMs === null ? Infinity : messages[b].dateMs) || a - b);
  return map;
}
