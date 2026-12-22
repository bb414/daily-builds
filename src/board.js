/*
 * Ghost deck: the lightbox. The first screen lays the deck out as mounted
 * slides on a lightbox, each showing only its title, with a red pencil loop
 * round the ones that make no point and a red cross on the ones with another
 * problem. Every mount is a button that opens its slide. The same function
 * runs in the page and in Node.js when tools/build_app.py writes the sample's
 * slides into the page, so the first screen reads correctly before the script
 * has run. It only reads the model's analysis; it changes nothing.
 */
(function (root) {
  'use strict';

  var GELS = 6; // tints of film, one per section, in turn
  var MOST = 28; // mounts on the lightbox before the rest are offered as one button

  function esc(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  // isOpen(issue) says whether an issue is still open; without it every issue counts
  function read(G, a, newTitles, isOpen) {
    newTitles = newTitles || {};
    isOpen = isOpen || function () { return true; };
    var gel = {}, by = {}, k = 0;
    a.sections.forEach(function (sc) {
      sc.slides.forEach(function (n) { gel[n] = k % GELS; });
      k++;
    });
    a.issues.forEach(function (it) {
      if (!isOpen(it)) return;
      (it.slide ? [it.slide] : it.slides || []).forEach(function (n) { (by[n] = by[n] || []).push(it); });
    });
    return a.slides.map(function (x) {
      var nt = newTitles[x.n], its = by[x.n] || [];
      var weak = x.verdict === 'label' || x.verdict === 'question' || x.verdict === 'missing';
      var ringed = weak && !(nt && G.looksLikePoint(nt)) && !x.hidden && !x.inAppendix;
      var others = its.filter(function (it) { return it.severity !== 'low' && !/^(label|question|missing|long|vague)-title$/.test(it.check); });
      return {
        n: x.n, title: nt || x.title || '(no title)', gel: gel[x.n] || 0,
        kind: x.hidden || x.inAppendix ? 'back' : x.verdict === 'structural' ? 'clear' : 'film',
        ringed: ringed, crossed: others.length > 0, issues: its.length,
        why: ringed ? 'This title makes no point' : others.length ? others[0].label : its.length ? its[0].label : 'Nothing to fix'
      };
    });
  }

  function mounts(G, a, newTitles, isOpen) {
    var list = read(G, a, newTitles, isOpen);
    var shown = list.length > MOST ? list.slice(0, MOST - 1) : list;
    var html = shown.map(function (m) {
      return '<li><button type="button" class="mount is-' + m.kind + ' gel-' + m.gel + (m.ringed ? ' ringed' : '') + (m.crossed ? ' crossed' : '') + '" data-slide-goto="' + m.n + '" data-mount="' + m.n + '" ' +
        'aria-label="' + esc('Slide ' + m.n + ': ' + m.title + '. ' + m.why + '.') + '" data-why="' + esc(m.why) + '">' +
        '<span class="film"><span class="film-t">' + esc(m.title) + '</span></span><span class="mount-n">' + m.n + '</span></button></li>';
    });
    if (shown.length < list.length) {
      html.push('<li><button type="button" class="mount is-more" data-tile="slides"><span class="film"><span class="film-t">' + (list.length - shown.length) + ' more slides</span></span><span class="mount-n">See all</span></button></li>');
    }
    return html.join('');
  }

  // what the loupe shows while it is parked: the headline count
  function parked(G, a, newTitles, isOpen) {
    var weak = read(G, a, newTitles, isOpen).filter(function (m) { return m.ringed; }).length, of = a.summary.checkedTitles;
    return {
      big: !of ? '0' : weak ? String(weak) : 'All ' + of,
      small: !of ? 'content slides to read' : weak ? (weak === 1 ? 'title makes no point' : 'titles make no point') : 'titles make a point'
    };
  }

  var api = { mounts: mounts, parked: parked };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.GhostDeckBoard = api;
})(this);
