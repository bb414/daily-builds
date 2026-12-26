// ---------------------------------------------------------------- pictures: how big they need to be for the screen they are going to

const PICTURE_PRESETS = {
  keep: { label: 'As they are', note: 'Only pictures a reader cannot show are converted.', max: Infinity, quality: 0.9 },
  reader: { label: 'Reader size', note: 'No side longer than 1,600 pixels, which is more than a six- or seven-inch screen shows.', max: 1600, quality: 0.82 },
  small: { label: 'Smallest', note: 'No side longer than 1,000 pixels, for email limits and phones short of space.', max: 1000, quality: 0.7 },
  grey: { label: 'Black and white', note: 'Reader size, in shades of grey: most e-ink screens show no colour anyway. The cover keeps its colour for your library.', max: 1600, quality: 0.8, grey: true },
};
// what should happen to one picture: nothing, or a new size, kind and quality
function picturePlan(r, presetName, isCover) {
  const p = own(PICTURE_PRESETS, presetName) || PICTURE_PRESETS.reader;
  const w = r.width || 0, hgt = r.height || 0;
  const long = Math.max(w, hgt);
  const odd = !READER_IMAGES.has(r.mime);
  if (r.mime === 'image/svg+xml') return { convert: false, why: 'a drawing that scales by itself' };
  if (r.mime === 'image/gif' && !odd && long <= p.max) return { convert: false, why: 'kept as it is' };
  const scale = long > p.max ? p.max / long : 1;
  const grey = !!p.grey && !isCover;
  const heavy = r.bytes.length > 160000;
  const convert = odd || scale < 1 || grey || (presetName !== 'keep' && heavy);
  if (!convert) return { convert: false, why: long ? 'already small enough' : 'kept as it is' };
  // small flat graphics stay PNG; photos and anything large become JPEG
  const mime = r.mime === 'image/png' && r.bytes.length < 300000 && !grey && scale === 1 ? 'image/png' : 'image/jpeg';
  return { convert: true, width: Math.max(1, Math.round(w * scale)) || 0, height: Math.max(1, Math.round(hgt * scale)) || 0, mime, quality: p.quality, grey, why: odd ? 'a kind readers cannot show' : scale < 1 ? `larger than any reader screen (${w} \u00d7 ${hgt})` : grey ? 'shown in grey on e-ink' : 'heavier than it needs to be' };
}
function pictureList(book) {
  return Object.entries(book.resources).map(([key, r]) => ({ key, mime: r.mime, width: r.width, height: r.height, size: r.bytes.length, cover: key === book.cover })).sort((a, b) => b.size - a.size);
}
