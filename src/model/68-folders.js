// ---------------------------------------------------------------------------
// Folders: Gmail keeps folders as labels on one huge "All mail" file, other
// programs as one mailbox file per folder. Either way, each message is put
// back in the folders it was in, so it can be kept, or left out, by folder.

const SYSTEM_LABEL = /^(opened|unread|important|starred|category .*)$/i;
// Compared in lower case, in the languages the app reads mail in.
const LEFT_OUT_LABEL = /^(spam|junk|junk[ -]?e-?mail|bulk|bulk mail|trash|bin|deleted|deleted items|deleted messages|papierkorb|gelöschte elemente|koš|kôš|nevyžádaná pošta|odstraněná pošta|nevyžiadaná pošta|odstránená pošta|corbeille|courrier indésirable|éléments supprimés)$/;

function isLeftOut(name) { return LEFT_OUT_LABEL.test(name.toLowerCase()); }

function folderNames(msg) {
  const labels = msg.labels.filter(l => !SYSTEM_LABEL.test(l)).map(l => (/^archived$/i.test(l) ? 'Archive' : l));
  if (labels.length) return Array.from(new Set(labels));
  if (msg.labels.length) return ['Archive'];
  const path = msg.source && msg.source.file ? msg.source.file.split('/') : [];
  const file = path.length ? path[path.length - 1] : '';
  if (msg.format === 'mbox' && file && !/^mbox$/i.test(file)) {
    // Thunderbird keeps subfolders in a "Name.sbd" folder beside the "Name" mailbox.
    let base = file.replace(/\.(mbox|mbx)$/i, '');
    for (let i = path.length - 2; i >= 0 && /\.sbd$/i.test(path[i]) && base; i--) base = path[i].replace(/\.sbd$/i, '') + '/' + base;
    if (base) return [base];
  }
  return ['Loose messages'];
}

// Every folder with how many messages it holds, the usual ones first, and
// whether it is one people leave out (spam, junk, trash) unless they ask.
function folderList(msgs) {
  const counts = new Map();
  for (const m of msgs) for (const f of folderNames(m)) counts.set(f, (counts.get(f) || 0) + 1);
  const rank = f => (/^inbox$/i.test(f) ? 0 : /^sent( mail| items)?$/i.test(f) ? 1 : /^archive$/i.test(f) ? 2 : isLeftOut(f) ? 4 : 3);
  return Array.from(counts.keys())
    .sort((a, b) => rank(a) - rank(b) || (a.toLowerCase() < b.toLowerCase() ? -1 : a.toLowerCase() > b.toLowerCase() ? 1 : 0))
    .map(name => ({ name, count: counts.get(name), leftOut: isLeftOut(name) }));
}

// A folder name as a path: "Clubs/Rugby" stays nested, each part made safe.
function folderPath(name) {
  return name.split('/').map(p => safeName(p, 60)).join('/');
}
