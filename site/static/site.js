// The seafront (search, needs and the row of huts) and the full list below it (topic, sort, list or huts, show more).
// One filter drives both.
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
  var boxes = Array.prototype.slice.call(document.querySelectorAll('input.q'));
  var needs = Array.prototype.slice.call(document.querySelectorAll('.need'));
  var hero = document.getElementById('front');
  var strip = document.getElementById('strip');
  var huts = document.getElementById('huts');
  var walk = document.querySelector('.walk');
  var FRONT = Number(huts.getAttribute('data-front')) || 24;
  var ROOF = (document.querySelector('.h-roof') || { outerHTML: '' }).outerHTML;
  var still = window.matchMedia('(prefers-reduced-motion: reduce)');
  var topic = document.getElementById('topic');
  var sort = document.getElementById('sort');
  var blurb = document.getElementById('cat-blurb');
  var viewList = document.getElementById('view-list');
  var viewGrid = document.getElementById('view-grid');
  var PAGE = Number(list.getAttribute('data-page')) || 50;
  if (window.matchMedia('(max-width: 720px)').matches) PAGE = Math.min(PAGE, 12);   // a phone page should end
  var state = { q: '', cat: '', need: '', sort: 'new', shown: PAGE, view: 'list' };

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

  function thumb(p, cls) {
    return p.thumb ? '<span class="thumb ' + cls + '"><img src="' + esc(p.thumb) + '" alt="" loading="lazy" width="640" height="400"></span>'
      : '<span class="thumb ' + cls + ' blank" aria-hidden="true"></span>';
  }
  function painted(p) { return ' style="--c:' + esc(p.c) + ';--on:' + esc(p.on) + '"'; }

  // Mirrors entry_html() in site/build_site.py.
  function entry(p) {
    return '<li class="entry"' + painted(p) + '><a href="' + esc(p.url) + '"><span class="e-num"><span class="sr-only">No. </span>' + pad(p.n) + '</span>' + thumb(p, 'e-thumb') +
      '<span class="e-main"><span class="e-title">' + esc(p.name) + '</span><span class="e-tag">' + esc(p.tag) + '</span></span>' +
      '<span class="e-topic">' + esc(topicName(p.cat)) + '</span><time class="e-date" datetime="' + esc(p.date) + '">' + esc(shortDate(p.date)) + '</time></a></li>';
  }

  // Mirrors hut_html() in site/build_site.py.
  function hut(p, i) {
    return '<li class="hut"' + painted(p).replace('style="', 'style="--i:' + Math.min(i, 6) + ';') + '><a href="' + esc(p.url) + '">' + ROOF +
      '<span class="h-no"><span class="sr-only">No. </span>' + p.n + '</span><span class="h-front">' + thumb(p, 'h-door') +
      '<span class="h-name">' + esc(p.name) + '</span><span class="h-tag">' + esc(p.tag) + '</span></span></a></li>';
  }

  // Every word must appear somewhere in the build's name, hook, summary, theme or topic.
  function matches(p, words) {
    if (!words.length) return true;
    var hay = (p.name + ' ' + p.tag + ' ' + p.what + ' ' + p.theme + ' ' + topicName(p.cat) + ' no. ' + pad(p.n)).toLowerCase();
    return words.every(function (w) { return hay.indexOf(w) >= 0; });
  }

  function filtered() {
    var words = state.q.toLowerCase().split(/\s+/).filter(Boolean);
    var out = builds.filter(function (p) { return (!state.cat || p.cat === state.cat) && (!state.need || p.needs.indexOf(state.need) >= 0) && matches(p, words); });
    if (state.sort === 'old') out = out.slice().reverse();
    else if (state.sort === 'az') out = out.slice().sort(function (a, b) { return a.name.localeCompare(b.name, 'en-GB'); });
    return out;
  }

  function render() {
    var found = filtered();
    renderFront(found);
    list.innerHTML = found.slice(0, state.shown).map(state.view === 'grid' ? hut : entry).join('');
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
    boxes.forEach(function (b) { if (b !== document.activeElement) b.value = state.q; });
    needs.forEach(function (a) {
      if (a.getAttribute('data-need') === state.need) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current');
    });
    blurb.textContent = state.cat && cats[state.cat] ? cats[state.cat].blurb : '';
  }

  // The row of huts on the seafront shows whatever matches, so an answer appears where the question was asked.
  var frontKey = builds.slice(0, FRONT).map(function (p) { return p.n; }).join();
  function renderFront(found) {
    var shown = found.slice(0, FRONT);
    var key = shown.map(function (p) { return p.n; }).join() || 'none';
    if (key === frontKey) return;
    frontKey = key;
    var all = found.length > FRONT ? '<li class="hut-all"><a href="#archive">All ' + found.length + ', as a list</a></li>' : '';
    huts.innerHTML = shown.length ? shown.map(hut).join('') + all
      : '<li class="hut shut">' + ROOF + '<span class="h-front"><span class="h-name">Nothing here yet</span>' +
        '<span>No build matches that. Try another word.</span><button type="button" class="clear">Show them all</button></span></li>';
    huts.classList.remove('moved');
    void huts.offsetWidth;
    huts.classList.add('moved');
    strip.scrollLeft = 0;
    walked();
  }

  // Walking along the front: the buttons, and the depth of the layers behind and in front.
  function walked() {
    var room = strip.scrollWidth - strip.clientWidth;
    walk.hidden = room < 8;
    walk.children[0].disabled = strip.scrollLeft < 8;
    walk.children[1].disabled = strip.scrollLeft > room - 8;
    drift();
  }
  var due = false;
  function drift() {
    if (due || still.matches) return;
    due = true;
    requestAnimationFrame(function () {
      due = false;
      if (window.scrollY <= hero.offsetHeight) hero.style.setProperty('--y', (window.scrollY / hero.offsetHeight).toFixed(4));
      hero.style.setProperty('--x', (strip.scrollLeft / 1500).toFixed(4));
    });
  }
  walk.addEventListener('click', function (e) {
    var b = e.target.closest('[data-walk]');
    if (b) strip.scrollBy({ left: Number(b.getAttribute('data-walk')) * strip.clientWidth * 0.75, behavior: still.matches ? 'auto' : 'smooth' });
  });
  strip.addEventListener('scroll', walked, { passive: true });
  window.addEventListener('scroll', drift, { passive: true });
  window.addEventListener('resize', walked);

  // The filter lives in the address, so a filtered view can be shared or bookmarked.
  function writeHash() {
    var parts = [];
    if (state.cat) parts.push('category=' + encodeURIComponent(state.cat));
    if (state.need) parts.push('need=' + encodeURIComponent(state.need));
    if (state.q) parts.push('q=' + encodeURIComponent(state.q));
    if (state.sort !== 'new') parts.push('sort=' + state.sort);
    try { history.replaceState(null, '', parts.length ? '#' + parts.join('&') : location.pathname + location.search); } catch (e) { /* local files */ }
  }

  function readHash() {
    var h = location.hash.replace(/^#/, '');
    if (!h || h.indexOf('=') < 0) return '';
    var found = '';
    state.cat = ''; state.need = ''; state.q = '';
    h.split('&').forEach(function (kv) {
      var i = kv.indexOf('='), k = kv.slice(0, i), v = decodeURIComponent(kv.slice(i + 1));
      if (k === 'category' && (cats[v] || v === '')) { state.cat = v; found = found || k; }
      if (k === 'need' && needs.some(function (a) { return a.getAttribute('data-need') === v; })) { state.need = v; found = found || k; }
      if (k === 'q') { state.q = v; found = found || k; }
      if (k === 'sort' && /^(new|old|az)$/.test(v)) { state.sort = v; found = found || k; }
    });
    return found;
  }

  function changed() { state.shown = PAGE; render(); writeHash(); }
  var timer = null;
  boxes.forEach(function (box) {
    box.addEventListener('input', function () {
      clearTimeout(timer);
      timer = setTimeout(function () { state.q = box.value.trim(); changed(); }, 120);
    });
  });
  needs.forEach(function (a) {
    a.addEventListener('click', function (e) {
      e.preventDefault();
      var id = a.getAttribute('data-need');
      state.need = state.need === id ? '' : id;     // press again to clear
      state.cat = '';
      changed();
    });
  });
  document.querySelector('.finder').addEventListener('submit', function (e) {
    e.preventDefault();
    clearTimeout(timer);
    state.q = boxes[0].value.trim();
    changed();
    var first = huts.querySelector('a');
    if (first && state.q) first.focus({ preventScroll: true });
  });
  document.addEventListener('click', function (e) {
    if (!e.target.closest('.clear')) return;
    state.q = ''; state.cat = ''; state.need = '';
    changed();
    boxes.forEach(function (b) { b.value = ''; });
    boxes[0].focus({ preventScroll: true });
  });
  topic.addEventListener('change', function () { state.cat = topic.value; state.need = ''; changed(); });
  sort.addEventListener('change', function () { state.sort = sort.value; changed(); });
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

  // A need or a search in the address is answered on the seafront; a topic is answered in the list.
  function applyHash() {
    var key = readHash();
    if (!key) return false;
    sort.value = state.sort;
    state.shown = PAGE;
    render();
    if (key === 'category' || key === 'sort') document.getElementById('archive').scrollIntoView();
    return true;
  }
  window.addEventListener('hashchange', applyHash);
  if (!applyHash()) render();
  walked();
})();
