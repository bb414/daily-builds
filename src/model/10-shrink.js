// Making it fit. Every picture is tried at seven strengths, then the gentlest mix that gets the
// whole file under the limit is chosen: one common strength first, then the spare room is spent on
// putting quality back where the most paper will show it.

const Shrink = (() => {
  // dots per inch kept, JPEG quality
  const LEVELS = [null, [300, 85], [220, 80], [180, 74], [150, 66], [125, 56], [105, 46], [90, 36]];
  const GENTLE = 2;                                       // the furthest a page marked "keep sharp" goes
  const READABLE = 5;                                     // beyond this, small print starts to suffer

  // pictures: [{ sizes: [bytes at level 0..7], area, keep }]; room: bytes they may take together.
  function choose(pictures, room) {
    const top = LEVELS.length - 1, best = pictures.map((p) => cheapest(p.sizes));
    const at = (i, level) => best[i][Math.min(level, pictures[i].keep ? GENTLE : top, best[i].length - 1)];
    const sum = (level) => pictures.reduce((n, p, i) => n + p.sizes[at(i, level)], 0);
    let level = 0;
    while (level < top && sum(level) > room) level++;
    const pick = pictures.map((_, i) => at(i, level));
    let used = pictures.reduce((n, p, i) => n + p.sizes[pick[i]], 0);
    if (used > room) return { pick, level, fits: false, used };
    for (;;) {                                            // spend what is left, worst and largest first
      let go = -1, gain = 0;
      pictures.forEach((p, i) => {
        if (!pick[i]) return;
        const cost = p.sizes[best[i][pick[i] - 1]] - p.sizes[pick[i]], g = pick[i] * p.area;
        if (best[i][pick[i] - 1] !== pick[i] && used + cost <= room && g > gain) { go = i; gain = g; }
      });
      if (go < 0) break;
      const next = best[go][pick[go] - 1];
      used += pictures[go].sizes[next] - pictures[go].sizes[pick[go]];
      pick[go] = next;
    }
    return { pick, level, fits: true, used };
  }

  // For each strength, the gentlest one that is no bigger: a stronger setting that saves nothing is
  // never used.
  function cheapest(sizes) {
    const out = [0];
    for (let i = 1; i < sizes.length; i++) out.push(sizes[i] < sizes[out[i - 1]] * 0.97 ? i : out[i - 1]);
    return out;
  }

  const word = (dpi) => (dpi >= 190 ? 'sharp' : dpi >= 140 ? 'clear' : dpi >= 110 ? 'readable' : 'soft');

  // The size a picture needs at this many dots per inch, given the size it is shown at in points.
  function target(pic, level) {
    const [dpi] = LEVELS[level], k = Math.min(1, dpi / pic.dpi);
    if (k > 0.92) return [pic.w, pic.h];
    return [Math.max(1, Math.round(pic.w * k)), Math.max(1, Math.round(pic.h * k))];
  }

  return { LEVELS, GENTLE, READABLE, choose, cheapest, target, word };
})();
