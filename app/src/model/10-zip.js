// ------------------------------------------------------------------ a small zip writer (stored, not compressed)
// PDFs are already compressed, so storing them is quick and loses nothing.
let CRC_TABLE = null;
function crc32(bytes) {
  if (!CRC_TABLE) {
    CRC_TABLE = new Uint32Array(256);
    for (let n = 0; n < 256; n += 1) {
      let c = n;
      for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      CRC_TABLE[n] = c >>> 0;
    }
  }
  let crc = 0xffffffff;
  for (let i = 0; i < bytes.length; i += 1) crc = CRC_TABLE[(crc ^ bytes[i]) & 0xff] ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}

function zipStore(entries, when) {
  const d = when || new Date(2026, 11, 25, 12, 0, 0);
  const dosTime = (d.getHours() << 11) | (d.getMinutes() << 5) | Math.floor(d.getSeconds() / 2);
  const dosDate = ((d.getFullYear() - 1980) << 9) | ((d.getMonth() + 1) << 5) | d.getDate();
  const enc = (s) => { const out = []; for (const ch of String(s)) { const c = ch.charCodeAt(0); out.push(c < 128 ? c : 95); } return out; };
  const chunks = []; const central = []; let offset = 0;
  const u16 = (v) => [v & 0xff, (v >>> 8) & 0xff];
  const u32 = (v) => [v & 0xff, (v >>> 8) & 0xff, (v >>> 16) & 0xff, (v >>> 24) & 0xff];
  entries.forEach((e) => {
    const name = enc(e.name); const data = e.data; const crc = crc32(data);
    const local = [].concat(u32(0x04034b50), u16(20), u16(0), u16(0), u16(dosTime), u16(dosDate), u32(crc), u32(data.length), u32(data.length), u16(name.length), u16(0), name);
    chunks.push(Uint8Array.from(local), data);
    central.push([].concat(u32(0x02014b50), u16(20), u16(20), u16(0), u16(0), u16(dosTime), u16(dosDate), u32(crc), u32(data.length), u32(data.length), u16(name.length), u16(0), u16(0), u16(0), u16(0), u32(0), u32(offset), name));
    offset += local.length + data.length;
  });
  const cd = Uint8Array.from([].concat.apply([], central));
  const end = Uint8Array.from([].concat(u32(0x06054b50), u16(0), u16(0), u16(entries.length), u16(entries.length), u32(cd.length), u32(offset), u16(0)));
  const total = offset + cd.length + end.length;
  const out = new Uint8Array(total);
  let at = 0;
  chunks.concat([cd, end]).forEach((c) => { out.set(c, at); at += c.length; });
  return out;
}
