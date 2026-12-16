/* ------------------------------------------------------------------
   Checking a printed sheet or a designer's proof against the list it was
   made from: every row there, the right number of times, nothing extra.
   ------------------------------------------------------------------ */

// How two destinations differ, in words, when they are nearly the same.
function nearMiss(a, b) {
  const strip = s => withoutTrackers(s).replace(/^https?:\/\//i, '').replace(/^www\./i, '').replace(/\/(?=$|[?#])/, '').replace(/%20|\+/g, ' ');
  if (a === b) return '';
  if (a.replace(/^http:/i, 'https:') === b.replace(/^http:/i, 'https:')) return 'http in one and https in the other';
  if (a.replace(/\/$/, '') === b.replace(/\/$/, '')) return 'a slash at the end';
  if (withoutTrackers(a) === withoutTrackers(b)) return 'tracking added to the link';
  if (strip(a) === strip(b)) return 'the same address written differently';
  if (strip(a).toLowerCase() === strip(b).toLowerCase()) return 'capital letters';
  return null;
}
function editDistance(a, b, limit) {
  if (Math.abs(a.length - b.length) > limit) return limit + 1;
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    let low = i;
    for (let j = 1; j <= b.length; j++) {
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      if (cur[j] < low) low = cur[j];
    }
    if (low > limit) return limit + 1;
    prev = cur;
  }
  return prev[b.length];
}
/* items: from buildList. codes: [{ text, where }] read off the proof. */
function compareProof(items, codes) {
  const left = codes.map(c => Object.assign({ used: false }, c));
  const wanted = items.filter(i => i.code);
  const rows = wanted.map(it => ({ row: it.row, title: it.title, text: it.text, want: it.copies || 1, got: 0, where: [] }));
  const groups = new Map();
  for (const r of rows) { if (!groups.has(r.text)) groups.set(r.text, []); groups.get(r.text).push(r); }
  for (const c of left) {
    const list = groups.get(c.text);
    if (!list) continue;
    const r = list.find(x => x.got < x.want) || list[list.length - 1];
    r.got++;
    r.where.push(c.where);
    c.used = true;
  }
  const extras = left.filter(c => !c.used).map(c => {
    const out = { text: c.text, where: c.where, like: null, how: '' };
    for (const r of rows) { const how = nearMiss(c.text, r.text); if (how) { out.like = r; out.how = how; return out; } }
    let best = 1 + Math.max(2, Math.floor(c.text.length * 0.12));
    for (const r of rows) {
      if (r.got >= r.want) continue;
      const d = editDistance(c.text, r.text, best - 1);
      if (d < best) { best = d; out.like = r; out.how = d === 1 ? 'one character different' : d + ' characters different'; }
    }
    return out;
  });
  for (const r of rows) r.state = r.got === 0 ? 'missing' : r.got < r.want ? 'short' : r.got > r.want ? 'over' : 'there';
  const count = s => rows.filter(r => r.state === s).length;
  return { rows, extras, there: count('there'), missing: count('missing'), short: count('short'), over: count('over'), ok: rows.every(r => r.state === 'there') && !extras.length };
}
