/* ------------------------------------------------------------------
   The slow jobs, in a form a background worker can run: plain data in,
   plain data out.
   ------------------------------------------------------------------ */

const JOBS = {
  read(img, opts) {
    const r = readPicture(img, opts);
    return {
      nearly: r.nearly,
      codes: r.codes.map(c => ({
        text: c.text, version: c.version, level: c.level, mask: c.mask, size: c.size, grid: c.grid, outline: c.outline,
        flipped: !!c.flipped, mirrored: !!c.mirrored, series: c.series, damage: c.damage, repairs: c.repairs, measure: measureCode(img, c)
      }))
    };
  },
  // How far one condition can be pushed, in camera pixels per module.
  limit(print, want, how) { return readingLimit(print, how, want); },
  // What the phone sees at each distance, given as pixels per module.
  shots(print, want, how, ladder) {
    return ladder.map(p => {
      const r = canRead(print, Math.min(p, 14), how, want);
      return { ok: r.ok, w: r.shot.w, h: r.shot.h, px: r.shot.px };
    });
  },
  // The list, with the largest logo that every code on it can stand.
  list(table, map, opts, logo) {
    const out = buildList(table, map, opts);
    if (logo) out.logoSize = out.items.reduce((s, i) => (i.code ? Math.min(s, Math.max(0.1, bestLogoShare(i.code))) : s), logo);
    return out;
  },
  // Which of these finished pictures really read as they should.
  readBack(pictures) {
    return pictures.map(p => readPicture(p, { quick: true, invert: p.flip }).codes.some(c => c.text === p.want));
  }
};
