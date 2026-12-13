/*
 * Ghost deck: the cover board. The first screen shows the review at a
 * glance as four tiles, one per step (storyline, slides, numbers, timing),
 * each a button that opens its step. The same function runs in the page
 * and in Node.js when tools/build_app.py writes the sample's tiles into the
 * page, so the first screen reads correctly before the script has run.
 * It only reads the model's analysis; it changes nothing.
 */
(function (root) {
  'use strict';

  function esc(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  // isOpen(issue) says whether an issue is still open; without it every issue counts
  function counts(G, a, newTitles, isOpen) {
    newTitles = newTitles || {};
    isOpen = isOpen || function () { return true; };
    var bySlide = {};
    a.slides.forEach(function (x) { bySlide[x.n] = x; });
    var rewritten = Object.keys(newTitles).filter(function (n) {
      var x = bySlide[Number(n)];
      return x && x.verdict === 'label' && G.looksLikePoint(newTitles[n]);
    }).length;
    var slides = {};
    a.issues.forEach(function (it) { if (it.area === 'slide' && it.slide && isOpen(it)) slides[it.slide] = 1; });
    return {
      labels: Math.max(0, a.summary.labelTitles - rewritten),
      checked: a.summary.checkedTitles,
      slides: Object.keys(slides).length,
      numbers: a.issues.filter(function (it) { return it.area === 'numbers' && isOpen(it); }).length
    };
  }

  function tiles(G, a, newTitles, isOpen) {
    var c = counts(G, a, newTitles, isOpen), t = a.timing, live = a.settings.mode === 'live';
    var list = [
      {
        view: 'story', step: '2', name: 'Storyline', flag: c.labels > 0,
        big: !c.checked ? '0' : c.labels ? c.labels + ' of ' + c.checked : 'All ' + c.checked,
        small: !c.checked ? 'content slides to read' : c.labels ? 'titles name a topic instead of making a point' : 'content titles make a point'
      },
      {
        view: 'slides', step: '3', name: 'Slides', flag: c.slides > 0,
        big: String(c.slides),
        small: c.slides === 1 ? 'slide does not yet back its title' : c.slides ? 'slides do not yet back their titles' : 'slides to fix: each backs its title'
      },
      {
        view: 'numbers', step: '4', name: 'Numbers', flag: c.numbers > 0,
        big: String(c.numbers),
        small: c.numbers === 1 ? 'figure or word to check' : c.numbers ? 'figures and words to check' : 'clashes: the figures agree'
      },
      {
        view: 'rehearse', step: '5', name: 'Rehearse', flag: live && t.over > t.limit * 0.05,
        big: live ? G.fmtTime(t.total) : 'Read',
        small: live ? 'for ' + G.aOrAn(G.fmtDuration(t.limit)) + ' ' + G.fmtDuration(t.limit) + ' slot' + (t.over > 0 ? ', ' + G.fmtDuration(t.over) + ' over' : ', ' + G.fmtDuration(-t.over) + ' to spare') : 'sent round to read, so not timed'
      }
    ];
    return list.map(function (x) {
      return '<button type="button" class="tile tile-' + x.view + (x.flag ? ' flagged' : '') + '" data-tile="' + x.view + '">' +
        '<span class="tile-step"><span class="tile-n">' + x.step + '</span>' + esc(x.name) + '</span>' +
        '<span class="tile-big">' + esc(x.big) + '</span><span class="tile-small">' + esc(x.small) + '</span>' +
        '<span class="tile-go" aria-hidden="true">Open</span></button>';
    }).join('');
  }

  var api = { tiles: tiles, counts: counts };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.GhostDeckBoard = api;
})(this);
