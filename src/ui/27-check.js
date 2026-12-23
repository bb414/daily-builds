// ---------------------------------------------------------------------------
// Posting a keepsake back in checks every file in it against the fingerprints
// it was made with, so a copy kept as evidence can be shown to be unchanged.

async function zipEntriesOf(src) {
  if (src.bytes) { const z = CC.listZip(src.bytes); return z.error ? [] : z.entries; }
  const blob = src.blob;
  const tailStart = Math.max(0, blob.size - 131072);
  let info = CC.zipEndInfo(await blobBytes(blob, tailStart, blob.size), tailStart);
  if (info.zip64At !== undefined) info = CC.zip64EndInfo(await blobBytes(blob, info.zip64At, info.zip64At + 56));
  if (info.error) return [];
  return CC.centralDirectory(await blobBytes(blob, info.cdOffset, info.cdOffset + info.cdSize), 0, info.count);
}

async function entryHash(src, e, onBytes) {
  if (src.bytes) { const d = await CC.zipEntryData(src.bytes, e); onBytes(d.length); return CC.sha256(d); }
  const start = CC.localDataStart(await blobBytes(src.blob, e.offset, e.offset + 30), e.offset);
  const packed = src.blob.slice(start, start + e.csize);
  const hash = new CC.Sha256();
  if (e.method === 0) {
    for (let o = 0; o < packed.size; o += SLICE) { const b = await blobBytes(packed, o, Math.min(packed.size, o + SLICE)); hash.update(b); onBytes(b.length); }
  } else {
    const reader = packed.stream().pipeThrough(new DecompressionStream('deflate-raw')).getReader();
    for (;;) { const r = await reader.read(); if (r.done) break; hash.update(r.value); onBytes(r.value.length); }
  }
  return hash.digest();
}

async function entryBytes(src, e) {
  if (src.bytes) return CC.zipEntryData(src.bytes, e);
  const start = CC.localDataStart(await blobBytes(src.blob, e.offset, e.offset + 30), e.offset);
  const b = await blobBytes(src.blob, start, start + e.csize);
  return e.method === 0 ? b : CC.inflateRaw(b);
}

// zips: [{fid, bytes} or {fid, blob}] posted together (a keepsake may come in
// parts, with its fingerprints in the last one).
async function checkKeepsakes(zips) {
  const groups = new Map();
  for (const z of zips) {
    const entries = await zipEntriesOf(z);
    const roots = new Map();
    for (const e of entries) {
      if (e.dir) continue;
      const slash = e.name.indexOf('/');
      const root = slash > 0 ? e.name.slice(0, slash + 1) : '';
      if (!roots.has(root)) roots.set(root, []);
      roots.get(root).push(e);
    }
    for (const [root, list] of roots) {
      if (!groups.has(root)) groups.set(root, []);
      groups.get(root).push({ z, list });
    }
  }
  const results = [];
  for (const [root, members] of groups) {
    // Two keepsakes made the same day share a folder name: then each zip is checked on its own.
    const withSums = members.filter(m => m.list.some(e => e.name === root + CC.CHECKSUMS));
    const sets = withSums.length > 1 ? members.map(m => [m]) : [members];
    for (const set of sets) {
      const res = await checkOne(root, set);
      if (res) {
        for (const m of set) if (S.files[m.z.fid]) S.files[m.z.fid].file.check = res;
        results.push(res);
      }
    }
  }
  return results;
}

async function checkOne(root, set) {
  const files = [];
  let sums = null;
  for (const m of set) for (const e of m.list) {
    if (e.name === root + CC.CHECKSUMS) sums = { z: m.z, e };
    else files.push({ z: m.z, e, rel: e.name.slice(root.length).normalize('NFC') });
  }
  const name = root.replace(/\/$/, '');
  if (!sums) {
    if (/^Carbon copy /.test(name) && files.some(f => f.rel === 'Read me.txt' || /^Messages\//.test(f.rel) || /^Mailboxes\//.test(f.rel))) {
      return { root: name, noSums: true, parts: set.length, expected: 0, matched: 0, changed: [], missing: [], added: [], unreadable: [] };
    }
    return null;
  }
  let expected;
  try { expected = CC.parseChecksums(new TextDecoder().decode(await entryBytes(sums.z, sums.e))); } catch (e) { expected = []; }
  if (!expected.length) return null;
  expected = expected.map(x => ({ hash: x.hash, path: x.path.normalize('NFC') }));
  const total = files.reduce((n, f) => n + f.e.usize, 0) || 1;
  let done = 0;
  const actual = new Map(), unreadable = [];
  for (const f of files) {
    try { actual.set(f.rel, await entryHash(f.z, f.e, n => { done += n; })); } catch (e) { unreadable.push(f.rel); }
    progress(done / total, 'Checking ' + f.rel.split('/').pop() + ' against its fingerprint');
    await pause();
  }
  progress(null);
  const res = Object.assign({ root: name, expected: expected.length, parts: set.length, unreadable }, CC.compareChecksums(expected, actual));
  // A file that could not be read is reported as such, not as missing.
  res.missing = res.missing.filter(p => unreadable.indexOf(p) < 0);
  return res;
}

const checkFailed = c => !c.noSums && !!(c.changed.length || c.missing.length || c.unreadable.length);

function checkSummary(c) {
  const list = (paths, n) => paths.slice(0, n || 3).join(', ') + (paths.length > (n || 3) ? ' and ' + (paths.length - (n || 3)) + ' more' : '');
  if (c.noSums) return c.root + ' is part of a Carbon copy keepsake, but its fingerprints are in another part (the last one). Post all the parts together to check them.';
  const bits = [];
  if (c.changed.length) bits.push(plural(c.changed.length, 'file has', 'files have') + ' changed since it was made (' + list(c.changed) + ')');
  if (c.missing.length) bits.push(plural(c.missing.length, 'file is', 'files are') + ' missing (' + list(c.missing) + ')' + (c.parts > 1 ? '' : '; if it came in parts, post them all together'));
  if (c.unreadable.length) bits.push(plural(c.unreadable.length, 'file') + ' could not be read, so ' + (c.unreadable.length === 1 ? 'it is' : 'they are') + ' not proven (' + list(c.unreadable) + ')');
  const added = c.added.length ? ' ' + plural(c.added.length, 'file has', 'files have') + ' been added since (' + list(c.added) + '); added files are not part of the original.' : '';
  if (!bits.length) return 'All ' + c.matched.toLocaleString('en-GB') + ' files in ' + c.root + ' match the fingerprints it was made with: nothing in it has changed.' + added;
  return c.matched.toLocaleString('en-GB') + ' of ' + c.expected.toLocaleString('en-GB') + ' files in ' + c.root + ' match; ' + bits.join('; ') + '.' + added;
}
