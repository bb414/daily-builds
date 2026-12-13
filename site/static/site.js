// Search, topic filter, sort, list or grid view and "show more" for the index of daily builds.
(function () {
  'use strict';
  var dataEl = document.getElementById('data');
  if (!dataEl) return;
  var builds = JSON.parse(dataEl.textContent);
  var cats = JSON.parse(document.getElementById('cats').textContent);
  var index = document.getElementById('index');
  var list = document.getElementById('grid');
  var count = document.getElementById('count');
  var empty = document.getElementById('empty');
  var more = document.getElementById('more');
  var q = document.getElementById('q');
  var topic = document.getElementById('topic');
  var sort = document.getElementById('sort');
  var blurb = document.getElementById('cat-blurb');
  var viewList = document.getElementById('view-list');
  var viewGrid = document.getElementById('view-grid');
  var PAGE = Number(list.getAttribute('data-page')) || 50;
  var state = { q: '', cat: '', sort: 'new', shown: PAGE, view: 'list' };

  try { if (localStorage.getItem('index-view') === 'grid') state.view = 'grid'; } catch (e) { /* storage may be blocked */ }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  function shortDate(iso) {
    var p = iso.split('-');
    return Number(p[2]) + ' ' + MONTHS[Number(p[1]) - 1] + ' ' + p[0];
  }
  function pad(n) { return ('00' + n).slice(-3); }
  function topicName(id) { return cats[id] ? cats[id].name : 'Other'; }

  // Mirrors entry_html() in site/build_site.py.
  function entry(p) {
    var thumb = p.thumb ? '<span class="thumb e-thumb"><img src="' + esc(p.thumb) + '" alt="" loading="lazy" width="640" height="400"></span>'
      : '<span class="thumb e-thumb blank" aria-hidden="true"></span>';
    return '<li class="entry"><a href="' + esc(p.url) + '"><span class="e-num"><span class="sr-only">No. </span>' + pad(p.n) + '</span>' +
      '<time class="e-date" datetime="' + esc(p.date) + '">' + esc(shortDate(p.date)) + '</time>' + thumb +
      '<span class="e-main"><span class="e-title">' + esc(p.name) + '</span><span class="e-tag">' + esc(p.tag) + '</span></span>' +
      '<span class="e-topic">' + esc(topicName(p.cat)) + '</span></a></li>';
  }

  // Every word must appear somewhere in the build's name, hook, summary, theme or topic.
  function matches(p, words) {
    if (!words.length) return true;
    var hay = (p.name + ' ' + p.tag + ' ' + p.what + ' ' + p.theme + ' ' + topicName(p.cat) + ' no. ' + pad(p.n)).toLowerCase();
    return words.every(function (w) { return hay.indexOf(w) >= 0; });
  }

  function filtered() {
    var words = state.q.toLowerCase().split(/\s+/).filter(Boolean);
    var out = builds.filter(function (p) { return (!state.cat || p.cat === state.cat) && matches(p, words); });
    if (state.sort === 'old') out = out.slice().reverse();
    else if (state.sort === 'az') out = out.slice().sort(function (a, b) { return a.name.localeCompare(b.name, 'en-GB'); });
    return out;
  }

  function render() {
    var found = filtered();
    list.innerHTML = found.slice(0, state.shown).map(entry).join('');
    index.classList.toggle('grid', state.view === 'grid');
    viewList.setAttribute('aria-pressed', String(state.view === 'list'));
    viewGrid.setAttribute('aria-pressed', String(state.view === 'grid'));
    var n = found.length;
    var total = builds.length + (builds.length === 1 ? ' build' : ' builds');
    count.textContent = n === builds.length ? total : n + ' of ' + total;
    empty.hidden = n > 0;
    more.hidden = n <= state.shown;
    more.textContent = 'Show more (' + Math.max(0, n - state.shown) + ' more)';
    topic.value = state.cat;
    blurb.textContent = state.cat && cats[state.cat] ? cats[state.cat].blurb : '';
  }

  // The filter lives in the address, so a filtered view can be shared or bookmarked.
  function writeHash() {
    var parts = [];
    if (state.cat) parts.push('category=' + encodeURIComponent(state.cat));
    if (state.q) parts.push('q=' + encodeURIComponent(state.q));
    if (state.sort !== 'new') parts.push('sort=' + state.sort);
    try { history.replaceState(null, '', parts.length ? '#' + parts.join('&') : '#archive'); } catch (e) { /* local files */ }
  }

  function readHash() {
    var h = location.hash.replace(/^#/, '');
    if (!h || h === 'archive') return false;
    var found = false;
    h.split('&').forEach(function (kv) {
      var i = kv.indexOf('='), k = kv.slice(0, i), v = decodeURIComponent(kv.slice(i + 1));
      if (k === 'category' && (cats[v] || v === '')) { state.cat = v; found = true; }
      if (k === 'q') { state.q = v; found = true; }
      if (k === 'sort' && /^(new|old|az)$/.test(v)) { state.sort = v; found = true; }
    });
    return found;
  }

  var timer = null;
  q.addEventListener('input', function () {
    clearTimeout(timer);
    timer = setTimeout(function () { state.q = q.value.trim(); state.shown = PAGE; render(); writeHash(); }, 120);
  });
  topic.addEventListener('change', function () { state.cat = topic.value; state.shown = PAGE; render(); writeHash(); });
  sort.addEventListener('change', function () { state.sort = sort.value; state.shown = PAGE; render(); writeHash(); });
  [viewList, viewGrid].forEach(function (b) {
    b.addEventListener('click', function () {
      state.view = b === viewGrid ? 'grid' : 'list';
      try { localStorage.setItem('index-view', state.view); } catch (e) { /* storage may be blocked */ }
      render();
    });
  });
  more.addEventListener('click', function () {
    var before = state.shown;
    state.shown += PAGE;
    render();
    var next = list.children[before];
    if (next) { var link = next.querySelector('a'); if (link) link.focus(); }
  });

  function applyHash() {
    if (readHash()) {
      q.value = state.q;
      sort.value = state.sort;
      state.shown = PAGE;
      render();
      document.getElementById('archive').scrollIntoView();
      return true;
    }
    return false;
  }
  // The topic list further down links to #category=..., so follow the address as it changes.
  window.addEventListener('hashchange', applyHash);
  if (!applyHash()) render();
})();
