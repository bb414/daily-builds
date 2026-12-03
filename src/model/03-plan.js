// ---------------------------------------------------------------------------
// Part 3: putting the files together and working out the order.
// ---------------------------------------------------------------------------

const DEFAULTS = {
  planDate: '', // blank: the day after the last sale in the files
  historyWeeks: 8,
  recency: 'normal', // steady | normal | quick
  serviceLevel: 0.95,
  categoryService: {}, // e.g. { Fresh: 0.85 }
  roundUpShare: 0.25, // round up to a whole case when at least this share of one is needed
  sellByMargin: 0, // stop selling this many days before the best-before date
  moves: true,
  minMove: 3, // smallest move between shops worth a trip
  vanDays: 'Mon, Thu', // when the stockroom sends stock out to the shops
  topUp: true, // add cases to reach a supplier's minimum order
  budgetP: null, // optional cap on the total spend, in pence
  detectStockouts: true,
  signature: '',
  currency: '£',
};

const RECENCY = { steady: 0, normal: 0.25, quick: 0.6 };
const NO_SUPPLIER = '(No supplier given)';

function withDefaults(s) {
  const out = {};
  for (const k of Object.keys(DEFAULTS)) out[k] = s && s[k] !== undefined && s[k] !== null && s[k] !== '' ? s[k] : DEFAULTS[k];
  if (s && s.budgetP === null) out.budgetP = null;
  out.categoryService = (s && s.categoryService) || {};
  return out;
}

function wordsIn(text) {
  return new Set(String(text || '').toLowerCase().replace(/&/g, ' and ').replace(/['’]/g, '')
    .split(/[^a-z0-9\u00c0-\u1fff\u2070-\uffff]+/).filter(Boolean));
}

// ----- assembling the files -------------------------------------------------

function assemble(files, choices) {
  const ch = choices || {};
  const shopFor = ch.shopFor || {};
  const shopAliases = ch.shopAliases || {};
  const matches = ch.productMatches || {};
  const stockroomChoice = ch.stockrooms || {};
  const warnings = [];
  const good = files.filter((f) => f && !f.error && f.kind && !f.ignored);

  // Shops: named in stock counts first, then sales.
  const shops = [];
  const shopByKey = Object.create(null);
  const shopCache = Object.create(null);
  const addShop = (raw, source) => {
    const name = String(raw || '').trim();
    if (!name) return -1;
    const ck = source + '\u0000' + name;
    if (shopCache[ck] !== undefined) return shopCache[ck];
    const idx = addShopOnce(name, source);
    shopCache[ck] = idx;
    return idx;
  };
  const addShopOnce = (name, source) => {
    const aliased = own(shopAliases, name);
    const nm = aliased && aliased !== name ? aliased : name;
    const key = shopKey(nm);
    if (shopByKey[key] != null) {
      const s = shops[shopByKey[key]];
      if (source === 'sales') s.inSales = true; else s.inStock = true;
      if (s.spellings.indexOf(name) < 0) s.spellings.push(name);
      return shopByKey[key];
    }
    // "Station" and "Station Rd" are the same shop
    const kw = key.split(' ');
    for (let i = 0; i < shops.length; i++) {
      const ow = shops[i].key.split(' ');
      const small = kw.length <= ow.length ? kw : ow;
      const big = kw.length <= ow.length ? ow : kw;
      if (small.length && small.every((w) => big.indexOf(w) >= 0)) {
        shopByKey[key] = i;
        if (source === 'sales') shops[i].inSales = true; else shops[i].inStock = true;
        if (shops[i].spellings.indexOf(name) < 0) shops[i].spellings.push(name);
        return i;
      }
    }
    shops.push({ name: nm, key: key, spellings: [name], inSales: source === 'sales', inStock: source !== 'sales',
      isStockroom: false, counted: false });
    shopByKey[key] = shops.length - 1;
    return shops.length - 1;
  };
  const ordered = good.filter((f) => f.kind === 'stock').concat(good.filter((f) => f.kind === 'sales'));
  for (const f of ordered) for (const r of f.records) if (r.shop) addShop(r.shop, f.kind === 'sales' ? 'sales' : 'stock');
  // Files without a shop column: from the person's choice, the title or the file name.
  const fileShop = Object.create(null);
  for (const f of ordered) {
    if (!f.records.some((r) => !r.shop)) continue;
    let idx = -1;
    let how = '';
    if (own(shopFor, f.name)) { idx = addShop(own(shopFor, f.name), f.kind === 'sales' ? 'sales' : 'stock'); how = 'chosen by you'; } else {
      const hint = wordsIn(f.shopHint + ' ' + f.name.replace(/[-_.]+/g, ' '));
      let best = -1;
      let bestLen = 0;
      shops.forEach((s, i) => {
        const kw = s.key.split(' ');
        if (kw.every((w) => hint.has(w)) && s.key.length > bestLen) { best = i; bestLen = s.key.length; }
      });
      if (best >= 0) { idx = best; how = 'from the file\'s title or name'; } else if (shops.length === 1) { idx = 0; how = 'the only shop in your files'; } else {
        const base = f.name.replace(/\.[a-z0-9]+$/i, '').replace(/[-_]+/g, ' ').replace(/\b(sales|export|items?|daily|weekly|summary|sheet|count|stock|report)\b/gi, ' ').replace(/\s+/g, ' ').trim();
        const nm = base ? base.charAt(0).toUpperCase() + base.slice(1) : 'Shop';
        idx = addShop(nm, f.kind === 'sales' ? 'sales' : 'stock');
        how = 'named after the file (choose the right shop if this is wrong)';
      }
    }
    fileShop[f.name] = { shop: idx, how: how };
    if (shops[idx]) { if (f.kind === 'sales') shops[idx].inSales = true; else shops[idx].inStock = true; }
    f.assignedShop = shops[idx] ? shops[idx].name : '';
    f.assignedHow = how;
  }
  const shopOf = (f, r) => (r.shop ? addShop(r.shop, f.kind === 'sales' ? 'sales' : 'stock') : (fileShop[f.name] ? fileShop[f.name].shop : -1));

  // Products: the product list is the catalogue; without one, products come from the sales and counts.
  const products = [];
  const bySku = Object.create(null);
  const byNorm = Object.create(null);
  const addProduct = (p) => {
    products.push(p);
    const i = products.length - 1;
    if (p.sku) bySku[p.sku.toLowerCase()] = i;
    const n = normName(p.name);
    if (byNorm[n] == null) byNorm[n] = i;
    p.tokens = nameTokens(p.name);
    return i;
  };
  const productFiles = good.filter((f) => f.kind === 'products');
  for (const f of productFiles) {
    let shared = 0;
    let firstFile = '';
    for (const r of f.records) {
      const at = r.sku && bySku[r.sku.toLowerCase()] != null ? bySku[r.sku.toLowerCase()] : (!r.sku && byNorm[normName(r.name)] != null ? byNorm[normName(r.name)] : -1);
      if (at < 0) { addProduct(Object.assign({ inCatalogue: true, listedIn: f.name }, r)); continue; }
      // listed again in a later file: keep the first details and fill any gaps from this one
      const p = products[at];
      shared++;
      firstFile = p.listedIn;
      if ((!p.category || p.category === 'Other') && r.category && r.category !== 'Other') p.category = r.category;
      if (!p.supplier && r.supplier) p.supplier = r.supplier;
      if (!p.caseKnown && r.caseKnown) { p.caseSize = r.caseSize; p.caseKnown = true; }
      if (p.costP == null && r.costP != null) p.costP = r.costP;
      if (p.priceP == null && r.priceP != null) p.priceP = r.priceP;
      if (p.shelfLife == null && r.shelfLife != null) p.shelfLife = r.shelfLife;
      if (!p.minShelf && r.minShelf) p.minShelf = r.minShelf;
    }
    if (shared) warnings.push({ level: 'note', text: plural(shared, 'product') + ' in ' + f.name + ' ' + (shared === 1 ? 'is' : 'are') + ' also in ' + firstFile + ': the details in ' + firstFile + ' are used, with any gaps filled from ' + f.name + '.' });
  }
  const hasCatalogue = products.length > 0;
  const unmatched = Object.create(null);
  const matchedBy = Object.create(null);
  const matchKey = (r) => (r.sku ? 'sku:' + r.sku.toLowerCase() : 'name:' + normName(r.name));
  const resolveCache = Object.create(null);
  const resolve = (r, f) => {
    const ck = (r.sku || '') + '\u0000' + (r.name || '');
    const hit = resolveCache[ck];
    if (hit !== undefined) {
      if (hit === -1) {
        const u = unmatched[matchKey(r)];
        if (u) { u.rows++; if (u.files.indexOf(f.name) < 0) u.files.push(f.name); }
      }
      return hit;
    }
    const v = resolveOnce(r, f);
    resolveCache[ck] = v;
    return v;
  };
  const resolveOnce = (r, f) => {
    const mk = matchKey(r);
    if (own(matches, mk) === 'ignore') return -2;
    if (own(matches, mk) && bySku[String(own(matches, mk)).toLowerCase()] != null) return bySku[String(own(matches, mk)).toLowerCase()];
    if (r.sku && bySku[r.sku.toLowerCase()] != null) return bySku[r.sku.toLowerCase()];
    const nk = 'name:' + normName(r.name);
    if (r.sku && own(matches, nk) && bySku[String(own(matches, nk)).toLowerCase()] != null) return bySku[String(own(matches, nk)).toLowerCase()];
    if (r.name && byNorm[normName(r.name)] != null) return byNorm[normName(r.name)];
    if (!r.name && !hasCatalogue) return -1;
    if (r.name) {
      const t = nameTokens(r.name);
      let best = -1;
      let bestS = 0;
      let second = 0;
      for (let i = 0; i < products.length; i++) {
        if (!products[i].inCatalogue) continue;
        const sc = nameScore(t, products[i].tokens);
        if (sc > bestS) { second = bestS; bestS = sc; best = i; } else if (sc > second) second = sc;
      }
      if (best >= 0 && bestS >= 0.8 && (bestS === 1 || bestS - second >= 0.08)) {
        matchedBy[mk] = { to: best, score: bestS, name: r.name };
        return best;
      }
      if (!hasCatalogue || !productFiles.length) {
        return addProduct({ sku: r.sku, name: r.name, category: 'Other', supplier: '', caseSize: 1, caseKnown: false,
          costP: null, priceP: null, shelfLife: null, minShelf: 0, status: 'active', inCatalogue: false });
      }
      const u = unmatched[mk] || (unmatched[mk] = { key: mk, name: r.name, sku: r.sku, rows: 0, files: [], suggestion: null, score: 0 });
      u.rows++;
      if (u.files.indexOf(f.name) < 0) u.files.push(f.name);
      if (best >= 0 && bestS >= 0.6) { u.suggestion = products[best].sku || products[best].name; u.score = bestS; }
      return -1;
    }
    if (!productFiles.length) {
      return addProduct({ sku: r.sku, name: r.sku, category: 'Other', supplier: '', caseSize: 1, caseKnown: false,
        costP: null, priceP: null, shelfLife: null, minShelf: 0, status: 'active', inCatalogue: false });
    }
    const u = unmatched[mk] || (unmatched[mk] = { key: mk, name: r.sku, sku: r.sku, rows: 0, files: [], suggestion: null, score: 0 });
    u.rows++;
    if (u.files.indexOf(f.name) < 0) u.files.push(f.name);
    return -1;
  };

  // Sales by shop, product and day.
  const sales = Object.create(null); // "s|p" -> {day: qty}
  const shopDays = Object.create(null); // s -> {day: total}
  const shopClosed = Object.create(null); // s -> Set of days
  const firstSale = Object.create(null); // "s|p" -> first day with a sale
  let firstDay = null;
  let lastDay = null;
  const shopRange = Object.create(null);
  // Weekly exports often overlap. When two sales files cover the same shop on the same day,
  // that day is taken from one of them only: the one whose dates end latest (the newer
  // export, which has any late refunds), then the one that starts later, then by name.
  const salesFiles = good.filter((x) => x.kind === 'sales');
  const cover = salesFiles.map((f) => {
    const c = Object.create(null);
    for (const r of f.records) {
      const s = shopOf(f, r);
      if (s < 0) continue;
      const x = c[s] || (c[s] = { first: r.day, last: r.day });
      if (r.day < x.first) x.first = r.day;
      if (r.day > x.last) x.last = r.day;
    }
    return c;
  });
  const prefer = (i, j, s) => {
    const a = cover[i][s];
    const b = cover[j][s];
    if (a.last !== b.last) return a.last > b.last;
    if (a.first !== b.first) return a.first > b.first;
    return salesFiles[i].name > salesFiles[j].name;
  };
  const overlapping = salesFiles.map(() => []);
  for (let i = 0; i < salesFiles.length; i++) {
    for (let j = i + 1; j < salesFiles.length; j++) {
      for (const sk of Object.keys(cover[i])) {
        const s = +sk;
        const b = cover[j][s];
        if (!b) continue;
        const a = cover[i][s];
        const lo = Math.max(a.first, b.first);
        const hi = Math.min(a.last, b.last);
        if (lo > hi) continue;
        const win = prefer(i, j, s) ? i : j;
        const lose = win === i ? j : i;
        overlapping[lose].push({ shop: s, from: lo, to: hi });
        warnings.push({ level: 'note', text: shops[s].name + ': ' + plural(hi - lo + 1, 'day') + ' (' + shortDay(lo) + ' to ' + shortDay(hi) + ') ' +
          (hi === lo ? 'is' : 'are') + ' in both ' + salesFiles[i].name + ' and ' + salesFiles[j].name + ', so ' + (hi === lo ? 'it is' : 'each is') +
          ' counted once, from ' + salesFiles[win].name + ' (the newer export).' });
      }
    }
  }
  salesFiles.forEach((f, i) => {
    f.overlapDays = overlapping[i].reduce((a, o) => a + (o.to - o.from + 1), 0);
  });
  const dropped = (fi, s, d) => overlapping[fi].some((o) => o.shop === s && d >= o.from && d <= o.to);
  for (let fi = 0; fi < salesFiles.length; fi++) {
    const f = salesFiles[fi];
    for (const r of f.records) {
      const s = shopOf(f, r);
      if (s < 0) continue;
      if (overlapping[fi].length && dropped(fi, s, r.day)) continue;
      const sd = shopDays[s] || (shopDays[s] = {});
      sd[r.day] = (sd[r.day] || 0) + r.qty;
      const rg = shopRange[s] || (shopRange[s] = { first: r.day, last: r.day });
      if (r.day < rg.first) rg.first = r.day;
      if (r.day > rg.last) rg.last = r.day;
      if (firstDay == null || r.day < firstDay) firstDay = r.day;
      if (lastDay == null || r.day > lastDay) lastDay = r.day;
      const p = resolve(r, f);
      if (p < 0) continue;
      const k = s + '|' + p;
      const m = sales[k] || (sales[k] = {});
      m[r.day] = (m[r.day] || 0) + r.qty;
      if (r.qty > 0 && (firstSale[k] == null || r.day < firstSale[k])) firstSale[k] = r.day;
    }
    if (f.closedDays && f.closedDays.length) {
      const s = fileShop[f.name] ? fileShop[f.name].shop : (f.records[0] ? shopOf(f, f.records[0]) : -1);
      if (s >= 0) {
        const set = shopClosed[s] || (shopClosed[s] = new Set());
        for (const d of f.closedDays) set.add(d);
      }
    }
  }

  // Stock counts: a later file that counts the same shop replaces the earlier count.
  const stock = Object.create(null); // "s|p" -> {batches:[{qty, expiry}], onOrder:[{qty, due}], counted}
  const countedIn = Object.create(null);
  for (const f of good.filter((x) => x.kind === 'stock')) {
    const fileShops = new Set();
    for (const r of f.records) { const s = shopOf(f, r); if (s >= 0) fileShops.add(s); }
    for (const s of fileShops) {
      if (countedIn[s] && countedIn[s] !== f.name) {
        warnings.push({ level: 'note', text: shops[s].name + ' is counted in both ' + countedIn[s] + ' and ' + f.name + ': the count in ' + f.name + ' is used.' });
        for (const k of Object.keys(stock)) if (k.split('|')[0] === String(s)) delete stock[k];
      }
      countedIn[s] = f.name;
      shops[s].counted = true;
    }
    for (const r of f.records) {
      const s = shopOf(f, r);
      if (s < 0) continue;
      const p = resolve(r, f);
      if (p < 0) continue;
      const k = s + '|' + p;
      const st = stock[k] || (stock[k] = { batches: [], onOrder: [], counted: null });
      if (r.qty > 0) st.batches.push({ qty: r.qty, expiry: r.expiry });
      if (r.onOrder > 0) st.onOrder.push({ qty: r.onOrder, due: r.due });
      if (r.counted != null && (st.counted == null || r.counted > st.counted)) st.counted = r.counted;
    }
  }

  // Stockrooms: named like one, or counted but never selling anything.
  // A stockroom is a place named like one. A place that is counted but sells nothing is only
  // taken for the stockroom when it is the only one; otherwise its sales are probably missing.
  const anySales = shops.some((s) => s.inSales);
  const quiet = shops.filter((s) => anySales && !s.inSales && s.inStock && !looksLikeStockroom(s.name));
  const named = shops.some((s) => looksLikeStockroom(s.name));
  shops.forEach((s, i) => {
    const auto = looksLikeStockroom(s.name) || (quiet.length === 1 && !named && quiet[0] === s);
    if (anySales && !s.inSales && s.inStock && !auto && own(stockroomChoice, s.name) == null) {
      warnings.push({ level: 'warn', text: s.name + ' is in the stock count but has no sales in your files, so nothing is ordered for it. Add its sales export, join it to the shop it belongs to, or tick it as the stockroom, under Shops on the Files page.' });
    }
    s.isStockroom = own(stockroomChoice, s.name) != null ? !!own(stockroomChoice, s.name) : auto;
    s.autoStockroom = auto;
    s.first = shopRange[i] ? shopRange[i].first : null;
    s.last = shopRange[i] ? shopRange[i].last : null;
  });

  // Suppliers: from the supplier list, plus any named only in the product list.
  const suppliers = [];
  const supByKey = Object.create(null);
  for (const f of good.filter((x) => x.kind === 'suppliers')) {
    for (const r of f.records) {
      const k = r.name.toLowerCase().trim();
      if (supByKey[k] != null) continue;
      suppliers.push(Object.assign({ listed: true }, r));
      supByKey[k] = suppliers.length - 1;
    }
  }
  const findSupplier = (name) => {
    const k = String(name || '').toLowerCase().trim();
    if (!k) return -1;
    if (supByKey[k] != null) return supByKey[k];
    let best = -1;
    let bestS = 0;
    suppliers.forEach((s, i) => {
      if (!s.listed) return;
      const sc = similarText(s.name, name);
      if (sc > bestS) { bestS = sc; best = i; }
    });
    if (best >= 0 && bestS >= 0.85) { supByKey[k] = best; return best; }
    suppliers.push({ name: String(name).trim(), email: '', orderDays: [0, 1, 2, 3, 4, 5, 6], orderDaysAssumed: true,
      leadDays: 2, leadAssumed: true, minOrderP: 0, deliversTo: 'each', deliversToAssumed: true, contact: '', notes: '',
      listed: false });
    supByKey[k] = suppliers.length - 1;
    return supByKey[k];
  };
  for (const p of products) {
    p.supplierIdx = p.supplier ? findSupplier(p.supplier) : -1;
  }
  // "Delivers to" may name the stockroom as it is called in the counts, such as "Back store"
  for (const sup of suppliers) {
    if (!sup.deliversToText || sup.deliversTo === 'stockroom') continue;
    const k = shopKey(sup.deliversToText);
    if (shops.some((s) => s.isStockroom && sameShopKey(s.key, k))) { sup.deliversTo = 'stockroom'; sup.deliversToAssumed = false; }
  }
  if (products.some((p) => p.supplierIdx < 0)) {
    suppliers.push({ name: NO_SUPPLIER, email: '', orderDays: [0, 1, 2, 3, 4, 5, 6], orderDaysAssumed: true, leadDays: 2,
      leadAssumed: true, minOrderP: 0, deliversTo: 'each', deliversToAssumed: true, contact: '', notes: '', listed: false,
      placeholder: true });
    const ns = suppliers.length - 1;
    for (const p of products) if (p.supplierIdx < 0) p.supplierIdx = ns;
  }

  const adjustments = [];
  for (const f of good.filter((x) => x.kind === 'adjustments')) for (const r of f.records) adjustments.push(r);

  const unmatchedList = Object.keys(unmatched).sort().map((k) => unmatched[k]);
  const matchedList = Object.keys(matchedBy).sort().map((k) => ({ key: k, name: matchedBy[k].name,
    to: products[matchedBy[k].to].sku || products[matchedBy[k].to].name, toName: products[matchedBy[k].to].name,
    score: matchedBy[k].score }));
  return { shops: shops, products: products, suppliers: suppliers, sales: sales, shopDays: shopDays,
    shopClosed: shopClosed, firstSale: firstSale, stock: stock, adjustments: adjustments, unmatched: unmatchedList,
    matchedByName: matchedList, firstDay: firstDay, lastDay: lastDay, warnings: warnings, hasCatalogue: productFiles.length > 0,
    hasSuppliers: good.some((f) => f.kind === 'suppliers') };
}

// ----- demand ---------------------------------------------------------------

function shopPattern(data, s, P, H) {
  const sd = data.shopDays[s] || {};
  const shop = data.shops[s];
  const closed = data.shopClosed[s] || new Set();
  const start = Math.max(P - 7 * H, shop.first == null ? P : shop.first);
  const end = Math.min(P - 1, shop.last == null ? P - 1 : shop.last);
  const openN = [0, 0, 0, 0, 0, 0, 0];
  const shutN = [0, 0, 0, 0, 0, 0, 0];
  const sumU = [0, 0, 0, 0, 0, 0, 0];
  const openDays = [];
  for (let d = start; d <= end; d++) {
    const wd = weekday(d);
    const tot = sd[d];
    if (tot != null && tot !== 0 && !closed.has(d)) { openN[wd]++; sumU[wd] += tot; openDays.push(d); } else shutN[wd]++;
  }
  const closedWd = [];
  let totU = 0;
  let totN = 0;
  for (let wd = 0; wd < 7; wd++) {
    // a weekday the shop is open on fewer than a quarter of the weeks counts as a closing day
    closedWd.push(openN[wd] === 0 || openN[wd] / (openN[wd] + shutN[wd]) < 0.25);
    if (!closedWd[wd]) { totU += sumU[wd]; totN += openN[wd]; }
  }
  const overall = totN ? totU / totN : 0;
  const factor = [];
  for (let wd = 0; wd < 7; wd++) {
    if (closedWd[wd]) factor.push(0);
    else if (openN[wd] >= 2 && overall > 0) factor.push((sumU[wd] / openN[wd]) / overall);
    else factor.push(1);
  }
  return { start: start, end: end, openDays: openDays, openSet: new Set(openDays), factor: factor, closedWd: closedWd,
    openN: openN };
}

function adjustmentsFor(data, s, p) {
  const shop = data.shops[s];
  const prod = data.products[p];
  const out = [];
  for (const a of data.adjustments) {
    if (a.shop) {
      const k = shopKey(a.shop);
      const kw = k.split(' ');
      const sw = shop.key.split(' ');
      const small = kw.length <= sw.length ? kw : sw;
      const big = kw.length <= sw.length ? sw : kw;
      if (!(k === shop.key || (small.length && small.every((w) => big.indexOf(w) >= 0)))) continue;
    }
    if (a.target) {
      const t = a.target.toLowerCase().trim();
      const isCat = String(prod.category || '').toLowerCase() === t;
      const isSku = prod.sku && prod.sku.toLowerCase() === t;
      const isName = !isCat && !isSku && similarText(a.target, prod.name) >= 0.8;
      const anyCat = data.products.some((q) => String(q.category || '').toLowerCase() === t);
      if (!(isCat || isSku || (!anyCat && isName))) continue;
    }
    out.push(a);
  }
  return out;
}

function lineDemand(data, s, p, P, settings, pattern, currentStock) {
  const key = s + '|' + p;
  const m = data.sales[key] || {};
  const start0 = data.firstSale[key];
  const c = RECENCY[settings.recency] != null ? RECENCY[settings.recency] : RECENCY.normal;
  const res = { days: [], units: [], stockout: [], outlier: [], rate: 0, phi: 2, n: 0, recent: 0, earlier: 0,
    firstSale: start0 == null ? null : start0, last7: 0, flags: [] };
  if (start0 == null) { res.flags.push('nosales'); return res; }
  const used = pattern.openDays.filter((d) => d >= start0);
  if (!used.length) { res.flags.push('nosales'); return res; }
  const F = pattern.factor;
  const u = used.map((d) => m[d] || 0);
  res.days = used;
  res.units = u;
  for (let i = 0; i < used.length; i++) if (used[i] >= P - 7) res.last7 += u[i];
  const excluded = new Array(used.length).fill(false);
  const sumRate = () => {
    let a = 0;
    let b = 0;
    for (let i = 0; i < used.length; i++) {
      if (excluded[i]) continue;
      a += u[i];
      b += F[weekday(used[i])];
    }
    return b > 0 ? a / b : 0;
  };
  // Runs of zero sales that are too long to be chance are treated as days it was out of stock.
  if (settings.detectStockouts) {
    for (let pass = 0; pass < 2; pass++) {
      const lam = sumRate();
      if (lam <= 0) break;
      let i = 0;
      while (i < used.length) {
        if (u[i] > 0) { i++; continue; }
        let j = i;
        let fsum = 0;
        while (j < used.length && u[j] <= 0) { fsum += F[weekday(used[j])]; j++; }
        const len = j - i;
        const trailing = j === used.length;
        if (len >= 2 && lam * fsum > LN1000 && (!trailing || currentStock <= 0)) {
          for (let k = i; k < j; k++) excluded[k] = true;
        }
        i = j;
      }
    }
  }
  for (let i = 0; i < used.length; i++) if (excluded[i]) res.stockout.push(used[i]);
  // Days far above normal (a party order or a promotion) are counted at a capped level.
  const lam0 = sumRate();
  const capped = u.slice();
  for (let i = 0; i < used.length; i++) {
    if (excluded[i]) continue;
    const e = lam0 * F[weekday(used[i])];
    // flagged when well over twice a normal day; counted as a busy but ordinary day
    const limit = 2 * e + 4 * Math.sqrt(e) + 3;
    const counted = e + 3 * Math.sqrt(e) + 1;
    if (u[i] >= 8 && u[i] > limit) { capped[i] = counted; res.outlier.push({ day: used[i], units: u[i], counted: counted }); }
  }
  let num = 0;
  let den = 0;
  let n = 0;
  for (let i = 0; i < used.length; i++) {
    if (excluded[i]) continue;
    const k = Math.floor((P - 1 - used[i]) / 7);
    const w = 1 / (1 + c * k);
    num += w * capped[i];
    den += w * F[weekday(used[i])];
    n++;
  }
  res.rate = den > 0 ? Math.max(0, num / den) : 0;
  res.n = n;
  // How much the daily sales swing compared with a steady rate (1 = as steady as chance allows).
  if (n >= 7 && res.rate > 0) {
    let ss = 0;
    let se = 0;
    for (let i = 0; i < used.length; i++) {
      if (excluded[i]) continue;
      const e = res.rate * F[weekday(used[i])];
      ss += (capped[i] - e) * (capped[i] - e);
      se += e;
    }
    const meanE = se / n;
    res.phi = meanE > 0 ? Math.min(8, Math.max(1, (ss / (n - 1)) / meanE)) : 1;
  } else {
    res.phi = 2;
    res.flags.push('short');
  }
  // Last four weeks against the four before, for information.
  let a = 0;
  let fa = 0;
  let b = 0;
  let fb = 0;
  for (let i = 0; i < used.length; i++) {
    if (excluded[i]) continue;
    const d = used[i];
    if (d >= P - 28) { a += capped[i]; fa += F[weekday(d)]; } else if (d >= P - 56) { b += capped[i]; fb += F[weekday(d)]; }
  }
  res.recent = fa > 0 ? a / fa : 0;
  res.earlier = fb > 0 ? b / fb : 0;
  if (start0 > P - 21) res.flags.push('new');
  if (res.stockout.length) res.flags.push('stockout');
  if (res.outlier.length) res.flags.push('outlier');
  return res;
}

// ----- stock over time ------------------------------------------------------

// Expected stock day by day: old batches sell first, out-of-date stock is thrown away.
// batches: [{qty, last}] where last is the last day it can be sold (null if it keeps).
function simulate(batches0, arrivals, fday, from, to) {
  let batches = batches0.map((b) => ({ qty: b.qty, last: b.last }));
  const arr = arrivals.slice().sort((a, b) => a.day - b.day);
  let ai = 0;
  let wasted = 0;
  const wastedBatches = [];
  const unmet = {};
  let unmetTotal = 0;
  let served = 0;
  const sortB = () => batches.sort((a, b) => (a.last == null ? 1e9 : a.last) - (b.last == null ? 1e9 : b.last));
  sortB();
  for (let d = from; d < to; d++) {
    let added = false;
    while (ai < arr.length && arr[ai].day <= d) { batches.push({ qty: arr[ai].qty, last: arr[ai].last }); ai++; added = true; }
    if (added) sortB();
    const keep = [];
    for (const b of batches) {
      if (b.last != null && b.last < d) { if (b.qty > 1e-9) { wasted += b.qty; wastedBatches.push({ qty: b.qty, last: b.last }); } } else keep.push(b);
    }
    batches = keep;
    let need = fday(d);
    for (const b of batches) {
      if (need <= 0) break;
      const take = Math.min(b.qty, need);
      b.qty -= take;
      need -= take;
      served += take;
    }
    batches = batches.filter((b) => b.qty > 1e-9);
    if (need > 1e-9) { unmet[d] = need; unmetTotal += need; }
  }
  while (ai < arr.length && arr[ai].day < to) { batches.push({ qty: arr[ai].qty, last: arr[ai].last }); ai++; }
  let left = 0;
  for (const b of batches) left += b.qty;
  return { batches: batches, left: left, wasted: wasted, wastedBatches: wastedBatches, unmet: unmet,
    unmetTotal: unmetTotal, served: served };
}

function sumUnmet(sim, a, b) {
  let t = 0;
  for (let d = a; d < b; d++) if (sim.unmet[d]) t += sim.unmet[d];
  return t;
}

function runOutDay(batches, arrivals, fday, from, limit) {
  const sim = simulate(batches, arrivals, fday, from, from + limit);
  // the first day half a unit or more has gone unsold for want of stock, counted up
  // across days so that slow sellers run out too
  let first = null;
  let short = 0;
  for (let d = from; d < from + limit; d++) {
    if (sim.unmet[d]) short += sim.unmet[d];
    if (short >= 0.5) { first = d; break; }
  }
  return first;
}

// ----- suppliers' calendars -------------------------------------------------

function nextDayIn(days, from) {
  for (let k = 0; k < 14; k++) if (days.indexOf(weekday(from + k)) >= 0) return from + k;
  return from;
}

// The day an order placed on day D arrives: the lead time in calendar or working days,
// then the supplier's next delivery day if it only delivers on some days.
function arrives(sup, D) {
  let d = D;
  if (sup.leadWorking) {
    let left = sup.leadDays;
    while (left > 0) { d++; const wd = weekday(d); if (wd !== 0 && wd !== 6) left--; }
  } else d = D + sup.leadDays;
  if (sup.deliveryDays && sup.deliveryDays.length) d = nextDayIn(sup.deliveryDays, d);
  return d;
}

function schedule(sup, P) {
  const D1 = nextDayIn(sup.orderDays, P);
  const D2 = nextDayIn(sup.orderDays, D1 + 1);
  return { orderDay: D1, delivery: arrives(sup, D1), nextOrderDay: D2, nextDelivery: arrives(sup, D2), today: D1 === P };
}

// ----- the plan -------------------------------------------------------------

function plan(data, settingsIn) {
  const st = withDefaults(settingsIn);
  const warnings = data.warnings.slice();
  let P = parseIsoDay(st.planDate);
  const today = settingsIn && settingsIn.today != null ? settingsIn.today : null;
  if (P == null) P = data.lastDay != null ? data.lastDay + 1 : (today != null ? today : 0);
  const H = Math.max(2, Math.min(26, Math.round(+st.historyWeeks || 8)));
  const margin = Math.max(0, Math.round(+st.sellByMargin || 0));
  const minMove = Math.max(1, Math.round(+st.minMove || 3));
  const vanDays = parseOrderDays(st.vanDays).days;
  const shops = data.shops;
  const products = data.products;
  const sellShops = [];
  const rooms = [];
  shops.forEach((s, i) => { if (s.isStockroom) rooms.push(i); else sellShops.push(i); });
  const room = rooms.length ? rooms[0] : -1;
  if (rooms.length > 1) warnings.push({ level: 'note', text: 'More than one stockroom: ' + rooms.map((i) => shops[i].name).join(' and ') + ' are treated as one.' });

  const patterns = {};
  for (const s of sellShops) {
    patterns[s] = shopPattern(data, s, P, H);
    const sh = shops[s];
    if (sh.last != null && sh.last < P - 7) warnings.push({ level: 'warn', text: 'Sales for ' + sh.name + ' stop on ' + shortDay(sh.last) + ', more than a week before the order date. Add a newer export so its demand is up to date.' });
    if (sh.last == null) warnings.push({ level: 'warn', text: sh.name + ' has no sales in your files, so nothing is planned for it.' });
    if (!sh.counted) warnings.push({ level: 'warn', text: sh.name + ' has no stock count, so nothing is ordered for it. Add its count to plan its order.' });
  }

  // a category's own level wins; otherwise lines that keep a week or less aim a little lower,
  // since spare stock of those goes in the bin
  const levelFor = (p) => {
    const cat = products[p].category;
    if (cat && own(st.categoryService, cat) != null) return +own(st.categoryService, cat);
    if (products[p].shelfLife && products[p].shelfLife <= 7) return Math.min(+st.serviceLevel, 0.9);
    return +st.serviceLevel;
  };

  // stock after any sales made since the count
  const stockOf = (s, p) => {
    const k = s + '|' + p;
    const x = data.stock[k];
    const batches = x ? x.batches.map((b) => ({ qty: b.qty, last: b.expiry == null ? null : b.expiry - margin })) : [];
    const onOrder = x ? x.onOrder.map((o) => ({ qty: o.qty, due: o.due })) : [];
    const counted = x && x.counted != null ? x.counted : null;
    let soldSince = 0;
    if (counted != null && counted < P - 1) {
      const m = data.sales[k] || {};
      for (let d = counted + 1; d <= P - 1; d++) if (m[d]) soldSince += m[d];
      let left = soldSince;
      batches.sort((a, b) => (a.last == null ? 1e9 : a.last) - (b.last == null ? 1e9 : b.last));
      for (const b of batches) { const t = Math.min(b.qty, left); b.qty -= t; left -= t; }
    }
    return { batches: batches.filter((b) => b.qty > 1e-9), onOrder: onOrder, counted: counted, soldSince: soldSince,
      known: !!shops[s].counted, missing: !x && !!shops[s].counted };
  };
  const unitsIn = (batches) => batches.reduce((a, b) => a + b.qty, 0);

  const lines = [];
  const lineAt = {};
  const moves = [];
  const sends = [];
  const orderLines = [];
  const expiry = [];
  const supSched = data.suppliers.map((sup) => schedule(sup, P));

  // Build every shop line: demand, stock and forecast.
  for (let p = 0; p < products.length; p++) {
    const prod = products[p];
    const sup = data.suppliers[prod.supplierIdx];
    const sch = supSched[prod.supplierIdx];
    const z = zFor(levelFor(p));
    for (const s of sellShops) {
      const k = s + '|' + p;
      const hasSales = data.firstSale[k] != null;
      const stk = stockOf(s, p);
      const onHand0 = unitsIn(stk.batches);
      if (!hasSales && onHand0 <= 0 && !stk.onOrder.length) continue;
      const dem = lineDemand(data, s, p, P, st, patterns[s], onHand0);
      const adj = adjustmentsFor(data, s, p);
      const pat = patterns[s];
      const rate = dem.rate;
      const cache = {};
      // expected sales on a future day: the rate, the weekday pattern and any calendar changes
      const fday = (d) => {
        const hit = cache[d];
        if (hit !== undefined) return hit;
        const wd = weekday(d);
        let v = 0;
        if (!pat.closedWd[wd]) {
          v = rate * pat.factor[wd];
          for (const a of adj) if (d >= a.from && d <= a.to) v *= a.mult;
        }
        cache[d] = v;
        return v;
      };
      const line = { shop: s, product: p, supplier: prod.supplierIdx, z: z, level: levelFor(p), demand: dem, rate: rate,
        phi: dem.phi, fday: fday, adj: adj, stock: stk, onHand: onHand0, moveIn: 0, moveOut: 0, sendIn: 0, reasons: [],
        flags: dem.flags.slice(), cases: 0, units: 0, status: 'ok', sched: sch, direct: sup.deliversTo !== 'stockroom' || room < 0 };
      lines.push(line);
      lineAt[k] = line;
    }
  }

  const mu = (line, a, b) => { let t = 0; for (let d = a; d < b; d++) t += line.fday(d); return t; };
  const arrivalsOf = (line) => {
    const prod = products[line.product];
    return line.stock.onOrder.map((o) => {
      const day = o.due == null || o.due < P ? P : o.due;
      return { day: day, qty: o.qty, last: prod.shelfLife ? day + prod.shelfLife - 1 - margin : null };
    });
  };
  const onOrderSplit = (line) => {
    let before = 0;
    let later = 0;
    for (const o of line.stock.onOrder) {
      if (o.due == null || o.due <= line.sched.delivery) before += o.qty; else if (o.due < line.sched.nextDelivery) later += o.qty;
    }
    return { before: before, later: later };
  };
  // the numbers an order is based on, from the line's current stock
  const evaluate = (line) => {
    const sch = line.sched;
    const A1 = sch.delivery;
    const A2 = sch.nextDelivery;
    const prod = products[line.product];
    const arr = arrivalsOf(line);
    const sellDays = lifeThatMatters(prod, margin, A2 - A1);
    const horizon = Math.max(A2, sellDays ? A1 + sellDays : A2);
    const sim = simulate(line.stock.batches, arr, line.fday, P, horizon);
    const muPre = mu(line, P, A1);
    const muCycle = mu(line, A1, A2);
    const muAll = muPre + muCycle;
    const sd = Math.sqrt(line.phi * muAll);
    const ss = line.z * sd;
    const floor = Math.max(ss, prod.minShelf || 0);
    const simA2 = simulate(line.stock.batches, arr, line.fday, P, A2);
    const unmetPre = sumUnmet(sim, P, A1);
    const unmetCycle = sumUnmet(sim, A1, A2);
    const leftAtA2 = simA2.left;
    const qraw = Math.max(0, unmetCycle + Math.max(0, floor - leftAtA2));
    const cap = sellDays ? sumUnmet(sim, A1, A1 + sellDays) + (sellDays > A2 - A1 ? Math.max(0, floor - leftAtA2) : 0) : null;
    const split = onOrderSplit(line);
    const avail = unitsIn(line.stock.batches) + split.before;
    const sdPre = Math.sqrt(line.phi * muPre);
    const pShort = muPre <= 0 ? 0 : sdPre > 0 ? 1 - normalCdf((avail - muPre + 0.5) / sdPre) : (avail < muPre ? 1 : 0);
    const urgent = Math.max(0, muPre + line.z * sdPre - avail);
    return { A1: A1, A2: A2, muPre: muPre, muCycle: muCycle, ss: ss, floor: floor, unmetPre: unmetPre,
      unmetCycle: unmetCycle, leftAtA2: leftAtA2, qraw: qraw, cover: unmetCycle, cap: cap, pShort: pShort,
      urgent: urgent, wasteBeforeA2: simA2.wasted, sellDays: sellDays, spare: Math.max(0, leftAtA2 - floor) };
  };

  // Take units out of a shop's stock and give them to another shop. 'oldest' moves the
  // nearest best-before dates first; 'freshest' moves the latest, never anything that
  // would go out of date before goodUntil.
  const transfer = (from, to, qty, prefer, goodUntil) => {
    let left = qty;
    const moved = [];
    from.stock.batches.sort((a, b) => (a.last == null ? 1e9 : a.last) - (b.last == null ? 1e9 : b.last));
    const order = prefer === 'freshest' ? from.stock.batches.slice().reverse() : from.stock.batches;
    for (const b of order) {
      if (left <= 0) break;
      if (goodUntil != null && b.last != null && b.last < goodUntil) continue;
      const t = Math.min(b.qty, left);
      b.qty -= t;
      left -= t;
      moved.push({ qty: t, last: b.last });
    }
    from.stock.batches = from.stock.batches.filter((b) => b.qty > 1e-9);
    for (const m of moved) to.stock.batches.push(m);
    from.moveOut += qty - left;
    to.moveIn += qty - left;
    return qty - left;
  };
  // units a shop could still sell by a date, beyond all the stock it already has
  const roomBy = (line, lastDay) => {
    const sim = simulate(line.stock.batches, arrivalsOf(line), line.fday, P, lastDay + 1);
    return Math.floor(sumUnmet(sim, P, lastDay + 1) + 1e-9);
  };
  const wasteOf = (line) => {
    const end = line.stock.batches.reduce((m, b) => (b.last != null && b.last + 2 > m ? b.last + 2 : m), P);
    if (end <= P + 1) return [];
    // simulate to the day after the last best-before date, when anything left is thrown away
    return simulate(line.stock.batches, arrivalsOf(line), line.fday, P, end).wastedBatches;
  };

  // a count far above what a line sells, or far above every other shop's count, may be a
  // slip of the finger: it is flagged, and not used to send stock to other shops
  for (const l of lines) {
    if (l.rate <= 0) continue;
    const others = lines.filter((x) => x.product === l.product && x !== l && x.stock.known).map((x) => x.onHand);
    const maxOther = others.length ? Math.max.apply(null, others) : 0;
    if (l.onHand > Math.max(50, l.rate * 140)) l.suspect = 'weeks';
    else if (l.onHand >= 20 && l.onHand > l.rate * 42 && maxOther >= 1 && l.onHand > 3 * maxOther) l.suspect = 'others';
  }

  // ----- moves between shops before buying -----
  // Three kinds, in this order: stock that would go out of date where it is; shops that
  // would run out before their delivery; and spare stock used instead of buying more.
  // A product never moves both ways, and a shop that receives it does not also send it.
  const byProduct = {};
  for (const l of lines) (byProduct[l.product] || (byProduct[l.product] = [])).push(l);
  const productIds = Object.keys(byProduct).map(Number).sort((a, b) => a - b);
  if (st.moves) {
    for (const p of productIds) {
      const group = byProduct[p].filter((l) => l.stock.known && products[p].status === 'active');
      if (group.length < 2) continue;
      const prod = products[p];
      const valueOf = (q) => (prod.costP != null ? Math.round(q * prod.costP) : null);
      const gave = new Set();
      const got = new Set();
      // a second move of the same product between the same two shops joins the first
      const record = (from, to, qty, kind, reason) => {
        gave.add(from.shop);
        got.add(to.shop);
        const same = moves.find((m) => m.product === p && m.from === from.shop && m.to === to.shop);
        if (same) {
          same.qty += qty;
          same.valueP = valueOf(same.qty);
          same.reason += ' Then ' + fmtUnits(qty) + ' more. ' + reason;
          return;
        }
        moves.push({ product: p, from: from.shop, to: to.shop, qty: qty, kind: kind, valueP: valueOf(qty), reason: reason });
      };
      // 1. stock that would go out of date where it is, to a shop that would sell it in time
      const wasteBy = new Map(group.map((l) => [l, wasteOf(l)]));
      for (const donor of group) {
        if (donor.suspect) continue;
        for (const wb of wasteBy.get(donor)) {
          let atRisk = Math.floor(wb.qty + 1e-9);
          if (atRisk < 2 || wb.last <= P) continue; // nothing to gain moving stock that has to sell today
          const takers = group.filter((l) => l !== donor && !gave.has(l.shop) && !wasteBy.get(l).length)
            .map((l) => ({ line: l, room: roomBy(l, wb.last) }))
            .filter((t) => t.room >= 2).sort((a, b) => b.room - a.room || a.line.shop - b.line.shop);
          for (const t of takers) {
            if (atRisk < 2) break;
            const q = Math.min(atRisk, t.room);
            const b = donor.stock.batches.find((x) => x.last === wb.last && x.qty >= q - 1e-9);
            if (!b) break;
            b.qty -= q;
            donor.stock.batches = donor.stock.batches.filter((x) => x.qty > 1e-9);
            t.line.stock.batches.push({ qty: q, last: wb.last });
            donor.moveOut += q;
            t.line.moveIn += q;
            atRisk -= q;
            record(donor, t.line, q, 'expiry', 'Best before ' + shortDay(wb.last + margin) + ': ' + shops[donor.shop].name +
              ' would not sell them in time, ' + shops[t.line.shop].name + ' should.');
          }
        }
      }
      // 2. shops that will run short before the delivery, from shops with more than they need
      let ev = new Map(group.map((l) => [l, evaluate(l)]));
      const needy = group.filter((l) => !gave.has(l.shop) && ev.get(l).urgent >= 1)
        .sort((a, b) => ev.get(b).urgent - ev.get(a).urgent || a.shop - b.shop);
      for (const n of needy) {
        let want = Math.ceil(ev.get(n).urgent - 1e-9);
        const donors = group.filter((l) => l !== n && !got.has(l.shop) && !l.suspect && ev.get(l).spare >= minMove)
          .sort((a, b) => ev.get(b).spare - ev.get(a).spare || a.shop - b.shop);
        for (const d of donors) {
          if (want < 1) break;
          const q = Math.floor(Math.min(want, ev.get(d).spare) + 1e-9);
          if (q < minMove) continue;
          const done = transfer(d, n, q, 'oldest', P + 1);
          if (done > 0) {
            record(d, n, done, 'urgent', shops[n.shop].name + ' would likely run out before the delivery on ' +
              shortDay(n.sched.delivery) + '; ' + shops[d.shop].name + ' has more than it needs until ' + shortDay(d.sched.nextDelivery) + '.');
            want -= done;
            ev.set(d, evaluate(d));
            ev.set(n, evaluate(n));
          }
        }
      }
      // 3. use spare stock before buying more (only where the supplier delivers to each shop)
      if (byProduct[p][0].direct) {
        ev = new Map(group.map((l) => [l, evaluate(l)]));
        const buyers = group.filter((l) => !gave.has(l.shop) && ev.get(l).qraw >= minMove)
          .sort((a, b) => ev.get(b).qraw - ev.get(a).qraw || a.shop - b.shop);
        for (const n of buyers) {
          let want = Math.floor(ev.get(n).qraw + 1e-9);
          const donors = group.filter((l) => l !== n && !got.has(l.shop) && !l.suspect && ev.get(l).spare >= minMove)
            .sort((a, b) => ev.get(b).spare - ev.get(a).spare || a.shop - b.shop);
          for (const d of donors) {
            if (want < minMove) break;
            const q = Math.floor(Math.min(want, ev.get(d).spare) + 1e-9);
            if (q < minMove) continue;
            // only stock that will still be good at the delivery after next
            const done = transfer(d, n, q, 'freshest', n.sched.nextDelivery);
            if (done > 0) {
              record(d, n, done, 'spare', shops[d.shop].name + ' has ' + fmtUnits(done) + ' more than it needs until ' +
                shortDay(d.sched.nextDelivery) + ', so ' + shops[n.shop].name + ' can use them instead of buying more.');
              want -= done;
              ev.set(d, evaluate(d));
              ev.set(n, evaluate(n));
            }
          }
        }
      }
    }
  }


  // ----- the numbers for every line after the moves -----
  for (const line of lines) {
    const prod = products[line.product];
    const e = evaluate(line);
    line.ev = e;
    line.onHandAfterMoves = unitsIn(line.stock.batches);
    line.runOut = runOutDay(line.stock.batches, arrivalsOf(line), line.fday, P, 60);
  }

  // ----- stockroom: send stock out to the shops, then order for everything together -----
  const roomStock = {};
  if (room >= 0) {
    for (const p of productIds.concat(products.map((_, i) => i).filter((i) => !byProduct[i]))) {
      const x = stockOf(room, p);
      if (x.batches.length || x.onOrder.length) roomStock[p] = x;
    }
  }
  const V1 = nextDayIn(vanDays, P);
  const V2 = nextDayIn(vanDays, V1 + 1);

  if (room < 0) {
    data.suppliers.forEach((sup, si) => {
      if (sup.deliversTo === 'stockroom' && lines.some((l) => l.supplier === si)) {
        warnings.push({ level: 'warn', text: sup.name + ' delivers to a stockroom, but there is no stockroom in your stock counts. Its products are ordered for each shop instead.' });
      }
    });
  }

  // ----- orders, supplier by supplier -----
  const orders = data.suppliers.map((sup, si) => ({ supplier: si, name: sup.name, email: sup.email, sched: supSched[si],
    deliversTo: sup.deliversTo === 'stockroom' && room < 0 ? 'each' : sup.deliversTo, minOrderP: sup.minOrderP, lines: [], totalP: 0, units: 0, cases: 0, notes: [],
    status: 'none', placeholder: !!sup.placeholder }));

  const roundCases = (qraw, cover, cap, size, reasons) => {
    if (qraw <= 1e-9 && cover <= 1e-9) return 0;
    const x = qraw / size;
    let c = Math.floor(x + 1e-9);
    const frac = x - c;
    if (frac > 1e-9) {
      if (frac >= st.roundUpShare) { c += 1; if (size > 1) reasons.push('Rounded up to ' + plural(c, 'case') + ' of ' + size + '.'); } else if (size > 1) reasons.push('Rounded down to ' + plural(c, 'case') + ' of ' + size + ': the part case was only for the spare stock.');
    }
    if (c * size < cover - 1e-9) {
      c = Math.ceil(cover / size - 1e-9);
      reasons.push('Rounded up so it lasts until the next delivery.');
    }
    if (cap != null && c > 0 && c * size > cap + 0.5 * size) {
      const c2 = Math.max(0, Math.floor((cap + 0.5 * size) / size + 1e-9));
      if (c2 < c) {
        reasons.push('Cut back to ' + plural(c2, 'case') + ': more would pass its best-before date before it sells.');
        c = c2;
      }
    }
    return c;
  };

  // direct suppliers: one line per shop
  for (const line of lines) {
    const prod = products[line.product];
    const sup = data.suppliers[line.supplier];
    const e = line.ev;
    const pat = patterns[line.shop];
    const reasons = line.reasons;
    reasons.push('Sells about ' + round1(line.rate).toFixed(1) + ' a day' + bestDayNote(pat) + '.');
    if (line.demand.stockout.length) reasons.push(plural(line.demand.stockout.length, 'day') + ' with no sales looked like it was out of stock, so they were left out of the average.');
    if (line.demand.outlier.length) reasons.push(plural(line.demand.outlier.length, 'unusually big day') + ' (' + line.demand.outlier.map((o) => shortDay(o.day) + ': ' + fmtUnits(o.units)).join(', ') + ') counted at a normal busy level.');
    const inPlay = line.adj.filter((a) => a.to >= P && a.from < line.sched.nextDelivery);
    if (inPlay.length) reasons.push('Calendar changes allowed for: ' + inPlay.map((a) => (a.label || 'change') + ' (' + describeMult(a.mult) + (a.from === a.to ? ' on ' + shortDay(a.from) : ' from ' + shortDay(a.from)) + ')').join(', ') + '.');
    if (line.stock.missing && line.rate > 0) reasons.push('It has no line in the stock count, so it is counted as none. If there are some on the shelf, add them to the count.');
    if (line.stock.soldSince > 0) reasons.push(fmtUnits(line.stock.soldSince) + ' sold since the count on ' + shortDay(line.stock.counted) + ' taken off.');
    if (prod.status !== 'active') {
      line.status = 'stopped';
      reasons.push(prod.status === 'discontinued' ? 'Marked as discontinued, so it is not reordered.' : 'Marked as end of season, so it is not reordered.');
      continue;
    }
    if (!line.stock.known) { line.status = 'nocount'; reasons.push('No stock count for this shop, so nothing is ordered.'); continue; }
    if (line.demand.flags.indexOf('nosales') >= 0 || line.rate <= 0) {
      line.status = line.onHandAfterMoves > 0 ? 'dead' : 'ok';
      if (line.onHandAfterMoves > 0) reasons.push('No sales in the last ' + H + ' weeks, but ' + fmtUnits(line.onHandAfterMoves) + ' in stock.');
      continue;
    }
    if (!line.direct) continue; // stockroom lines are ordered together below
    reasons.push(onHandSentence(line, e, P));
    if (e.qraw > 1e-9 || e.cover > 1e-9) {
      reasons.push('Needs ' + fmtUnits(e.muCycle) + ' to last from ' + shortDay(e.A1) + ' to the delivery after on ' +
        shortDay(e.A2) + ', plus ' + fmtUnits(e.floor) + ' spare: ' + fmtUnits(e.qraw) + ' to buy.');
    } else {
      reasons.push('Enough until the delivery after next (' + shortDay(e.A2) + '): nothing to order.');
    }
    const c = roundCases(e.qraw, e.cover, e.cap, prod.caseSize, reasons);
    line.qraw = e.qraw;
    line.cases = c;
    line.units = c * prod.caseSize;
    if (e.cap != null && e.sellDays < e.A2 - e.A1 && e.cover > e.cap + 0.5) {
      line.flags.push('lifeShort');
      reasons.push('Its shelf life (' + prod.shelfLife + ' days) is shorter than the gap between deliveries, so it will likely run short before ' + shortDay(e.A2) + '. Order more often if you can.');
    }
    if (c > 0) orderLines.push({ order: line.supplier, line: line, shop: line.shop, product: line.product, cases: c,
      units: c * prod.caseSize, reasons: reasons, auto: c });
  }

  // stockroom suppliers: send to shops now, order the total
  for (const p of products.map((_, i) => i)) {
    const prod = products[p];
    const sup = data.suppliers[prod.supplierIdx];
    if (sup.deliversTo !== 'stockroom' || room < 0) continue;
    const group = (byProduct[p] || []).filter((l) => l.stock.known);
    const rs = roomStock[p] || { batches: [], onOrder: [] };
    if (!group.length && !rs.batches.length) continue;
    const roomBatches = rs.batches.map((b) => ({ qty: b.qty, last: b.last }));
    const roomUnits0 = unitsIn(roomBatches);
    // sends on the next van day, to cover each shop until the van after
    const sendPlan = [];
    {
      for (const l of group) {
        if (l.rate <= 0 && products[p].minShelf <= 0) continue;
        const simV = simulate(l.stock.batches, arrivalsOf(l), l.fday, P, V2);
        const usableAtV1 = simulate(l.stock.batches, arrivalsOf(l), l.fday, P, V1).left;
        const need = mu(l, V1, V2) + Math.max(l.z * Math.sqrt(l.phi * mu(l, V1, V2)), prod.minShelf || 0);
        const want = Math.ceil(need - usableAtV1 - 1e-9);
        const daysCover = l.rate > 0 ? usableAtV1 / Math.max(0.01, l.rate) : 99;
        if (want >= 1 && prod.status === 'active') sendPlan.push({ line: l, want: want, daysCover: daysCover, unmetBefore: sumUnmet(simV, P, V1) });
      }
      sendPlan.sort((a, b) => a.daysCover - b.daysCover || a.line.shop - b.line.shop);
      let avail = Math.floor(roomUnits0 + 1e-9);
      for (const sp of sendPlan) {
        const q = Math.min(sp.want, avail);
        if (q >= 1) {
          // take from the stockroom, oldest first
          let left = q;
          roomBatches.sort((a, b) => (a.last == null ? 1e9 : a.last) - (b.last == null ? 1e9 : b.last));
          for (const b of roomBatches) { if (left <= 0) break; const t = Math.min(b.qty, left); if (t <= 0) continue; b.qty -= t; left -= t; sp.line.stock.batches.push({ qty: t, last: b.last }); }
          sp.line.sendIn += q;
          avail -= q;
          sends.push({ product: p, to: sp.line.shop, qty: q, day: V1, valueP: prod.costP != null ? Math.round(q * prod.costP) : null,
            reason: 'Enough to last until the van on ' + shortDay(V2) + (sp.want > q ? ' (wanted ' + sp.want + ', the stockroom only has ' + q + ')' : '') + '.' });
        }
        if (sp.want > q) {
          sp.line.flags.push('roomShort');
          sp.line.reasons.push('The stockroom cannot send all it needs before the delivery on ' + shortDay(supSched[prod.supplierIdx].delivery) + '.');
        }
      }
    }
    for (const l of group) {
      l.onHandAfterMoves = unitsIn(l.stock.batches);
      l.runOut = runOutDay(l.stock.batches, arrivalsOf(l), l.fday, P, 60);
      l.ev = evaluate(l);
      if (l.status === 'stopped' || l.status === 'dead' || l.rate <= 0) continue;
      let t = fmtUnits(l.onHandAfterMoves - l.sendIn) + ' on the shelf';
      if (l.sendIn) t += ', plus ' + fmtUnits(l.sendIn) + ' from the stockroom on ' + shortDay(V1);
      t += l.runOut != null && l.runOut < V2 ? ': it will likely run out by ' + shortDay(l.runOut) + '.' : ': enough until the van on ' + shortDay(V2) + '.';
      l.reasons.push(t);
      l.reasons.push('Ordered for all the shops together from ' + sup.name + ' (delivered to the stockroom).');
    }
    if (prod.status !== 'active') continue;
    // pooled: everything in the shops and the stockroom against all the shops' demand
    const sch = supSched[prod.supplierIdx];
    const A1 = sch.delivery;
    const A2 = sch.nextDelivery;
    // stock delivered to the stockroom reaches the shops on the next van, so the order is
    // measured from the first van on or after each delivery
    const VA1 = nextDayIn(vanDays, A1);
    const VA2 = nextDayIn(vanDays, A2);
    const fpool = (d) => { let t = 0; for (const l of group) t += l.fday(d); return t; };
    let pooled = roomBatches.filter((b) => b.qty > 1e-9).map((b) => ({ qty: b.qty, last: b.last }));
    for (const l of group) for (const b of l.stock.batches) pooled.push({ qty: b.qty, last: b.last });
    const arr = [];
    for (const l of group) for (const a of arrivalsOf(l)) arr.push(a);
    for (const o of rs.onOrder) {
      const day = o.due == null || o.due < P ? P : o.due;
      arr.push({ day: day, qty: o.qty, last: prod.shelfLife ? day + prod.shelfLife - 1 - margin : null });
    }
    const sellDays = lifeThatMatters(prod, margin, VA2 - VA1);
    const horizon = Math.max(VA2, sellDays ? A1 + sellDays : VA2);
    const sim = simulate(pooled, arr, fpool, P, horizon);
    const simA2 = simulate(pooled, arr, fpool, P, VA2);
    let varSum = 0;
    let muCycle = 0;
    let minShelf = 0;
    for (const l of group) {
      varSum += l.phi * mu(l, P, VA2);
      muCycle += mu(l, VA1, VA2);
      if (l.rate > 0) minShelf += prod.minShelf || 0;
    }
    const z = zFor(levelFor(p));
    const ss = z * Math.sqrt(varSum);
    const floor = Math.max(ss, minShelf);
    const unmetCycle = sumUnmet(sim, VA1, VA2);
    const qraw = Math.max(0, unmetCycle + Math.max(0, floor - simA2.left));
    const cap = sellDays ? sumUnmet(sim, VA1, A1 + sellDays) + (A1 + sellDays > VA2 ? Math.max(0, floor - simA2.left) : 0) : null;
    const reasons = [];
    const totalRate = group.reduce((a, l) => a + l.rate, 0);
    if (totalRate <= 0 && qraw <= 0) continue;
    reasons.push('All shops together sell about ' + round1(totalRate).toFixed(1) + ' a day. ' + fmtUnits(unitsIn(pooled)) + ' in the shops and the stockroom' + (rs.batches.length ? ' (' + fmtUnits(roomUnits0) + ' in the stockroom before today\'s sends)' : '') + '.');
    reasons.push('Needs ' + fmtUnits(muCycle) + ' to last from ' + shortDay(VA1) + ' to ' + shortDay(VA2) + ', plus ' + fmtUnits(floor) + ' spare across the shops: ' + fmtUnits(qraw) + ' to buy.' +
      (VA1 !== A1 ? ' (Delivered to the stockroom on ' + shortDay(A1) + ', it reaches the shops on the van on ' + shortDay(VA1) + '.)' : ''));
    const c = roundCases(qraw, unmetCycle, cap, prod.caseSize, reasons);
    const pseudo = { shop: room, product: p, supplier: prod.supplierIdx, pooled: true, rate: totalRate,
      ev: { A1: A1, A2: A2, muCycle: muCycle, floor: floor, qraw: qraw, cover: unmetCycle, cap: cap, leftAtA2: simA2.left } };
    if (c > 0) orderLines.push({ order: prod.supplierIdx, line: pseudo, shop: room >= 0 ? room : null, product: p, cases: c,
      units: c * prod.caseSize, reasons: reasons, auto: c, pooled: true });
  }

  // ----- overrides typed by the person -----
  const ov = (settingsIn && settingsIn.overrides) || {};
  for (const ol of orderLines) {
    const key = data.suppliers[ol.order].name + '|' + (ol.pooled ? '*' : shops[ol.shop].name) + '|' + (products[ol.product].sku || products[ol.product].name);
    ol.key = key;
    if (own(ov, key) != null) { ol.cases = Math.max(0, Math.round(+own(ov, key))); ol.units = ol.cases * products[ol.product].caseSize; ol.overridden = true; }
  }
  // lines the person added that the plan did not suggest
  for (const key of Object.keys(ov)) {
    if (orderLines.some((ol) => ol.key === key)) continue;
    const parts = key.split('|');
    const si = data.suppliers.findIndex((s) => s.name === parts[0]);
    const p = products.findIndex((x) => (x.sku || x.name) === parts[2]);
    if (si < 0 || p < 0 || +ov[key] <= 0) continue;
    const shopIdx = parts[1] === '*' ? (room >= 0 ? room : null) : shops.findIndex((s) => s.name === parts[1]);
    if (shopIdx === -1) continue;
    orderLines.push({ order: si, line: null, shop: shopIdx, product: p, cases: Math.round(+ov[key]),
      units: Math.round(+ov[key]) * products[p].caseSize, reasons: ['Added by you.'], auto: 0, overridden: true,
      pooled: parts[1] === '*', key: key });
  }

  const lineCost = (ol) => (products[ol.product].costP != null ? ol.units * products[ol.product].costP : 0);
  // days of selling the line would hold at the delivery after next, with this order
  const coverDaysAfter = (ol) => {
    const r = ol.line ? ol.line.rate : 0;
    if (!ol.line || r <= 0) return 999;
    return (Math.max(0, ol.line.ev.leftAtA2) + ol.units) / r;
  };

  // ----- minimum order values -----
  for (const o of orders) {
    const ls = orderLines.filter((ol) => ol.order === o.supplier && ol.cases > 0);
    let total = ls.reduce((a, ol) => a + lineCost(ol), 0);
    if (!ls.length || !o.minOrderP || total >= o.minOrderP) continue;
    const allSpare = ls.every((ol) => !ol.line || (ol.line.ev && ol.line.ev.cover <= 1e-9));
    if (st.topUp) {
      const before = total;
      let guard = 0;
      while (total < o.minOrderP && guard < 500) {
        guard++;
        // add a case to the line that would run out soonest, never past its best-before date
        const cands = orderLines.filter((ol) => ol.order === o.supplier && ol.line && !ol.overridden &&
          products[ol.product].costP > 0 && (ol.line.ev.cap == null || (ol.cases + 1) * products[ol.product].caseSize <= ol.line.ev.cap + 0.5 * products[ol.product].caseSize));
        if (!cands.length) break;
        cands.sort((a, b) => coverDaysAfter(a) - coverDaysAfter(b) || a.product - b.product || (a.shop || 0) - (b.shop || 0));
        const pick = cands[0];
        pick.cases += 1;
        pick.units = pick.cases * products[pick.product].caseSize;
        pick.toppedUp = (pick.toppedUp || 0) + 1;
        total = orderLines.filter((ol) => ol.order === o.supplier && ol.cases > 0).reduce((a, ol) => a + lineCost(ol), 0);
      }
      for (const ol of orderLines) if (ol.order === o.supplier && ol.toppedUp) ol.reasons.push('Added ' + plural(ol.toppedUp, 'case') + ' to reach the ' + money(o.minOrderP, st.currency) + ' minimum order.');
      if (total < o.minOrderP) o.notes.push('Still under the ' + money(o.minOrderP, st.currency) + ' minimum: nothing else can be added without it going out of date. Ask the supplier, or add it to the next order.');
      else o.notes.push('Topped up from ' + money(before, st.currency) + ' to reach the ' + money(o.minOrderP, st.currency) + ' minimum order.');
    } else {
      o.notes.push('Under the ' + money(o.minOrderP, st.currency) + ' minimum order.');
    }
    if (allSpare) o.notes.push('Nothing in this order runs out before ' + shortDay(o.sched.nextOrderDay) + ', so you could skip it and order then instead.');
  }

  // ----- budget -----
  if (st.budgetP != null && st.budgetP > 0) {
    let total = orderLines.reduce((a, ol) => a + lineCost(ol), 0);
    let guard = 0;
    const trimmed = {};
    while (total > st.budgetP && guard < 2000) {
      guard++;
      const cands = orderLines.filter((ol) => ol.cases > 0 && ol.line && !ol.overridden &&
        (ol.cases - 1) * products[ol.product].caseSize >= (ol.line.ev.cover || 0) - 1e-9);
      if (!cands.length) break;
      cands.sort((a, b) => coverDaysAfter(b) - coverDaysAfter(a) || a.product - b.product || (a.shop || 0) - (b.shop || 0));
      const pick = cands[0];
      pick.cases -= 1;
      pick.units = pick.cases * products[pick.product].caseSize;
      trimmed[pick.key] = (trimmed[pick.key] || 0) + 1;
      total = orderLines.reduce((a, ol) => a + lineCost(ol), 0);
    }
    for (const ol of orderLines) if (trimmed[ol.key]) ol.reasons.push('Cut by ' + plural(trimmed[ol.key], 'case') + ' to keep within your budget of ' + money(st.budgetP, st.currency) + ' (it still lasts until the next delivery).');
    if (total > st.budgetP) warnings.push({ level: 'warn', text: 'The orders come to ' + money(total, st.currency) + ', over your budget of ' + money(st.budgetP, st.currency) + ', even after cutting everything that is only spare stock.' });
  }

  // ----- finish the orders -----
  for (const ol of orderLines) {
    const prod = products[ol.product];
    const o = orders[ol.order];
    // a line cut to nothing by the budget or by hand is no longer on the order
    if (ol.line && !ol.pooled) { ol.line.cases = Math.max(0, ol.cases); ol.line.units = Math.max(0, ol.units); }
    if (ol.cases <= 0) continue;
    const costP = prod.costP;
    o.lines.push({ shop: ol.shop, shopName: ol.shop != null && ol.shop >= 0 ? shops[ol.shop].name : 'Shops', product: ol.product,
      sku: prod.sku, name: prod.name, cases: ol.cases, caseSize: prod.caseSize, units: ol.units, costP: costP,
      lineP: costP != null ? ol.units * costP : null, reasons: ol.reasons, overridden: !!ol.overridden, auto: ol.auto,
      key: ol.key, pooled: !!ol.pooled, toppedUp: ol.toppedUp || 0 });
  }
  for (const o of orders) {
    o.lines.sort((a, b) => (a.shopName < b.shopName ? -1 : a.shopName > b.shopName ? 1 : 0) || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
    o.totalP = o.lines.reduce((a, l) => a + (l.lineP || 0), 0);
    o.units = o.lines.reduce((a, l) => a + l.units, 0);
    o.cases = o.lines.reduce((a, l) => a + l.cases, 0);
    o.missingCost = o.lines.filter((l) => l.costP == null).length;
    o.status = o.lines.length ? (o.placeholder ? 'nosupplier' : o.minOrderP && o.totalP < o.minOrderP ? 'undermin' : 'ready') : 'none';
    if (o.lines.length && !o.sched.today) o.notes.unshift('Not due today: the next order day is ' + longDay(o.sched.orderDay) + '. This is what to order then, based on today\'s stock.');
    if (o.missingCost) o.notes.push(plural(o.missingCost, 'line') + ' with no cost price, so the total is too low.');
    const sup = data.suppliers[o.supplier];
    if (sup.orderDaysAssumed && !sup.placeholder) o.notes.push('No order days given: assumed any day.');
    if (sup.leadAssumed && !sup.placeholder) o.notes.push('No lead time given: assumed 2 days.');
  }

  // ----- statuses and the expiry watch -----
  for (const line of lines) {
    if (line.status === 'stopped' || line.status === 'nocount' || line.status === 'dead') continue;
    const e = line.ev;
    if (!e) continue;
    const prod = products[line.product];
    // what still goes out of date after the moves
    const lastAny = line.stock.batches.reduce((m, b) => (b.last != null && b.last + 2 > m ? b.last + 2 : m), P);
    if (lastAny > P + 1) {
      const sim = simulate(line.stock.batches, arrivalsOf(line), line.fday, P, lastAny);
      for (const wb of sim.wastedBatches) {
        const q = Math.floor(wb.qty + 1e-9);
        if (q >= 1) expiry.push({ shop: line.shop, product: line.product, qty: q, last: wb.last, bestBefore: wb.last + margin,
          valueP: prod.costP != null ? q * prod.costP : null });
      }
    }
    const atRisk = expiry.filter((x) => x.shop === line.shop && x.product === line.product).reduce((a, x) => a + x.qty, 0);
    line.atRisk = atRisk;
    // a shop supplied from the stockroom only has to last until the next van
    const until = line.direct ? e.A1 : V2;
    line.shortUntil = until;
    if (line.onHandAfterMoves <= 0 && line.rate > 0) line.status = 'out';
    else if (line.runOut != null && line.runOut < until) line.status = 'short';
    else if (line.direct && e.pShort >= 0.5 && line.rate > 0) line.status = 'short';
    else if (atRisk >= 1) line.status = 'over';
    else if (line.cases > 0 || line.sendIn > 0) line.status = 'order';
    else if (line.rate > 0 && e.leftAtA2 > e.floor + Math.max(4, mu(line, e.A1, e.A2) * 3)) line.status = 'over';
    else line.status = 'ok';
  }
  expiry.sort((a, b) => a.last - b.last || a.shop - b.shop || a.product - b.product);

  // products in the files with no supplier or not on the product list
  const noSupplierLines = orders.filter((o) => o.placeholder && o.lines.length);
  if (noSupplierLines.length) warnings.push({ level: 'warn', text: plural(noSupplierLines[0].lines.length, 'line') + ' to buy have no supplier: add a product list with a Supplier column to turn them into orders.' });
  if (data.unmatched.length) warnings.push({ level: 'warn', text: plural(data.unmatched.length, 'product name') + ' in your sales or counts are not on your product list, so they are left out. Match them on the Files page.' });
  if (!data.hasCatalogue) warnings.push({ level: 'warn', text: 'No product list loaded: case sizes, costs and suppliers are unknown, so everything is ordered in single units.' });
  if (P <= (data.lastDay == null ? P - 1 : data.lastDay)) warnings.push({ level: 'note', text: 'The order date is on or before the last day of sales in your files; sales from that day on are ignored for the forecast.' });

  const checks = buildChecks(data, orders, lines, byProduct, P, room);
  const summary = summarise(orders, moves, sends, expiry, lines, P, st);
  summary.checks = checks.filter((c) => c.level === 'warn').length;
  return { planDate: P, settings: st, checks: checks, shops: shops, sellShops: sellShops, room: room, products: products,
    suppliers: data.suppliers, lines: lines, orders: orders, moves: moves, sends: sends, expiry: expiry,
    warnings: warnings, summary: summary, patterns: patterns, van: { first: V1, next: V2 }, historyWeeks: H };
}

// Shelf life only limits an order when it is short compared with the gap between deliveries;
// long-life stock (a few months) is treated as keeping.
// Things to look at before sending: quantities that look too big, counts that look like
// typos or are old, sales that have suddenly jumped, products missing from a count, and
// suppliers with no email address.
function buildChecks(data, orders, lines, byProduct, P, room) {
  const shops = data.shops;
  const products = data.products;
  const out = [];
  // stock in the stockroom that no supplier route ever sends out to the shops
  if (room >= 0) {
    const bySup = {};
    for (let p = 0; p < products.length; p++) {
      const sup = data.suppliers[products[p].supplierIdx];
      if (!sup || sup.deliversTo === 'stockroom' || products[p].status !== 'active') continue;
      const x = data.stock[room + '|' + p];
      const units = x ? x.batches.reduce((a, b) => a + b.qty, 0) : 0;
      if (units > 0) (bySup[products[p].supplierIdx] || (bySup[products[p].supplierIdx] = [])).push({ p: p, units: units });
    }
    for (const si of Object.keys(bySup).map(Number).sort((a, b) => a - b)) {
      const sup = data.suppliers[si];
      const list = bySup[si];
      const first = list[0];
      out.push({ level: 'warn', kind: 'room', supplier: sup.name,
        text: shops[room].name + ' holds ' + fmtUnits(first.units) + ' ' + products[first.p].name + (list.length > 1 ? ' and ' + plural(list.length - 1, 'more product') : '') +
          ' from ' + sup.name + ', which delivers to each shop, so the plan does not send any of it out. If the van takes it to the shops, set ' + sup.name + ' to deliver to ' + shops[room].name + '.' });
    }
  }
  const lineFor = (shop, product) => lines.find((x) => x.shop === shop && x.product === product);
  for (const o of orders) {
    for (const l of o.lines) {
      const rate = l.pooled ? (byProduct[l.product] || []).reduce((a, x) => a + x.rate, 0) : ((lineFor(l.shop, l.product) || {}).rate || 0);
      const where = l.name + (l.pooled ? '' : ' for ' + l.shopName);
      if (rate > 0 && l.units > rate * 28 && l.units > products[l.product].caseSize) {
        const weeks = Math.round(l.units / (rate * 7));
        out.push({ level: 'warn', kind: 'big', supplier: o.name, key: l.key, shop: l.pooled ? null : l.shop, product: l.product,
          text: where + ': ' + plural(l.units, 'unit') + ' is about ' + plural(weeks, 'week') + ' of sales' + (l.overridden ? ' (a quantity you set)' : '') + '. Check it before you send the order.' });
      } else if (rate <= 0 && l.units > 0) {
        out.push({ level: 'warn', kind: 'big', supplier: o.name, key: l.key, shop: l.pooled ? null : l.shop, product: l.product,
          text: where + ': ' + plural(l.units, 'unit') + ' on the order, but no recent sales. Check it is wanted.' });
      }
    }
    if (o.lines.length && !o.placeholder && !o.email) out.push({ level: 'note', kind: 'email', supplier: o.name, text: o.name + ' has no email address in your supplier list, so its email draft has no "To" address.' });
  }
  for (const line of lines) {
    const p = products[line.product];
    const s = shops[line.shop];
    if (line.suspect === 'weeks') {
      out.push({ level: 'warn', kind: 'count', shop: line.shop, product: line.product,
        text: p.name + ' at ' + s.name + ': ' + fmtUnits(line.onHand) + ' counted is over 20 weeks of sales. Check the count: a slip of the finger here holds back the order, so none of it is moved to other shops until it is fixed.' });
    } else if (line.suspect === 'others') {
      out.push({ level: 'warn', kind: 'count', shop: line.shop, product: line.product,
        text: p.name + ' at ' + s.name + ': ' + fmtUnits(line.onHand) + ' counted is about ' + plural(Math.round(line.onHand / (line.rate * 7)), 'week') + ' of sales and over three times any other shop\'s count. Check the count: none of it is moved to other shops until it is fixed.' });
    }
    const usualWeek = line.rate * 7;
    if (line.demand.last7 >= 10 && usualWeek > 0 && line.demand.last7 >= 2 * usualWeek) {
      out.push({ level: 'note', kind: 'jump', shop: line.shop, product: line.product,
        text: p.name + ' at ' + s.name + ': ' + fmtUnits(line.demand.last7) + ' sold in the last week, about ' + (Math.round(line.demand.last7 / usualWeek * 10) / 10) + ' times its usual. If that will last, add to the order: the plan follows a jump only part of the way.' });
    }
  }
  shops.forEach((s, i) => {
    if (s.isStockroom || !s.counted) return;
    const missing = lines.filter((l) => l.shop === i && l.stock.missing && l.rate > 0 && products[l.product].status === 'active');
    if (missing.length) {
      const names = missing.slice(0, 4).map((l) => products[l.product].name).join(', ') + (missing.length > 4 ? ' and ' + (missing.length - 4) + ' more' : '');
      out.push({ level: 'warn', kind: 'missing', shop: i,
        text: s.name + ': ' + plural(missing.length, 'product') + ' that ' + (missing.length === 1 ? 'sells' : 'sell') + ' there ' + (missing.length === 1 ? 'is' : 'are') + ' not in its count, so ' + (missing.length === 1 ? 'it is' : 'they are') + ' counted as none: ' + names + '. Add ' + (missing.length === 1 ? 'it' : 'them') + ' if there are some on the shelf.' });
    }
    let counted = null;
    for (const k of Object.keys(data.stock)) {
      if (+k.split('|')[0] !== i) continue;
      const c = data.stock[k].counted;
      if (c != null && (counted == null || c > counted)) counted = c;
    }
    if (counted != null && counted < P - 3) {
      out.push({ level: 'note', kind: 'old', shop: i, text: s.name + ' was counted on ' + longDay(counted).replace(/ \d{4}$/, '') + ', ' + plural(P - counted, 'day') + ' before the order. Sales since then are taken off, but a fresh count is safer.' });
    }
  });
  out.sort((a, b) => (a.level === b.level ? 0 : a.level === 'warn' ? -1 : 1));
  return out;
}

function lifeThatMatters(prod, margin, cycle) {
  if (!prod.shelfLife) return null;
  const days = Math.max(1, prod.shelfLife - margin);
  return days > 3 * cycle + 28 ? null : days;
}

function bestDayNote(pat) {
  if (!pat) return '';
  let best = -1;
  let bestF = 0;
  for (let wd = 0; wd < 7; wd++) if (pat.factor[wd] > bestF) { bestF = pat.factor[wd]; best = wd; }
  if (best < 0 || bestF < 1.25) return '';
  return ', most on ' + WEEKDAYS[best] + 's';
}

function describeMult(m) {
  if (m === 0) return 'closed';
  const pct = Math.round((m - 1) * 100);
  return (pct >= 0 ? '+' : '') + pct + '%';
}

function onHandSentence(line, e, P) {
  const have = fmtUnits(line.onHandAfterMoves);
  let s = have + ' on the shelf';
  if (line.moveIn) s += ' after ' + fmtUnits(line.moveIn) + ' moved in';
  if (line.moveOut) s += ' after ' + fmtUnits(line.moveOut) + ' moved out';
  if (line.runOut != null && line.runOut < e.A1) s += ' will likely run out by ' + shortDay(line.runOut) + ', before the delivery on ' + shortDay(e.A1) + '.';
  else s += ' should last until the delivery on ' + shortDay(e.A1) + '.';
  return s.charAt(0).toUpperCase() + s.slice(1);
}

function summarise(orders, moves, sends, expiry, lines, P, st) {
  const real = orders.filter((o) => o.lines.length && !o.placeholder);
  const today = real.filter((o) => o.sched.today);
  const totalP = real.reduce((a, o) => a + o.totalP, 0);
  const movedUnits = moves.reduce((a, m) => a + m.qty, 0);
  const movedValue = moves.reduce((a, m) => a + (m.valueP || 0), 0);
  const short = lines.filter((l) => l.status === 'short' || l.status === 'out');
  const risk = expiry.reduce((a, x) => a + x.qty, 0);
  const riskValue = expiry.reduce((a, x) => a + (x.valueP || 0), 0);
  return { orders: real.length, ordersToday: today.length, totalP: totalP, todayP: today.reduce((a, o) => a + o.totalP, 0),
    moves: moves.length, movedUnits: movedUnits, movedValueP: movedValue, sends: sends.length,
    sentUnits: sends.reduce((a, x) => a + x.qty, 0), shortLines: short.length, atRiskUnits: risk, atRiskValueP: riskValue,
    lines: lines.length, cases: real.reduce((a, o) => a + o.cases, 0) };
}

// One sentence for the top of the page.
function headline(result) {
  const s = result.summary;
  const cur = result.settings.currency;
  const noSupplier = result.orders.filter((o) => o.placeholder).reduce((a, o) => a + o.lines.length, 0);
  const tail = noSupplier ? ' ' + plural(noSupplier, 'line') + ' to buy ' + (noSupplier === 1 ? 'has' : 'have') + ' no supplier yet.' : '';
  if (!s.orders) return (noSupplier ? 'No orders yet.' : 'Nothing needs ordering: every shop has enough until its next deliveries.') + tail;
  let t = (s.orders === 1 ? 'One order' : numberWord(s.orders) + ' orders') + ' worth ' + money(s.totalP, cur) + ' keep ' +
    (result.sellShops.length === 1 ? 'the shop' : numberWord(result.sellShops.length).toLowerCase() + ' shops') + ' stocked to the next deliveries';
  if (s.movedUnits > 0) t += ', and ' + fmtUnits(s.movedUnits) + ' units move between shops instead of being bought';
  return t + '.' + tail;
}

// The one-line result under the big headline, as plain text and with the figures marked up.
function heroLine(result) {
  const cur = result.settings.currency;
  const real = result.orders.filter((o) => o.lines.length && !o.placeholder);
  const today = real.filter((o) => o.sched.today);
  const later = real.filter((o) => !o.sched.today);
  const moved = result.summary.movedUnits;
  const esc = (x) => String(x).replace(/&/g, '&amp;').replace(/</g, '&lt;');
  const parts = [];
  const html = [];
  const lead = 'On ' + longDay(result.planDate).replace(/ \d{4}$/, '') + ': ';
  const noSupplier = result.orders.filter((o) => o.placeholder).reduce((a, o) => a + o.lines.length, 0);
  if (!real.length && !noSupplier) {
    const t = lead + 'nothing needs ordering; every shop has enough until its next deliveries.';
    return { fact: t, html: esc(t) };
  }
  if (noSupplier) {
    const t = plural(noSupplier, 'line') + ' to buy with no supplier yet';
    parts.push(t);
    html.push('<strong>' + esc(t) + '</strong>');
  }
  if (today.length) {
    const t = numberWord(today.length).toLowerCase() + ' ' + (today.length === 1 ? 'order' : 'orders') + ' to send today worth ' + money(today.reduce((a, o) => a + o.totalP, 0), cur);
    parts.push(t);
    html.push('<strong>' + esc(t) + '</strong>');
  }
  if (later.length) {
    const last = later.reduce((m, o) => Math.max(m, o.sched.orderDay), 0);
    const t = (today.length ? numberWord(later.length).toLowerCase() + ' more' : numberWord(later.length).toLowerCase() + (later.length === 1 ? ' order' : ' orders')) +
      ' due by ' + WEEKDAYS[weekday(last)];
    parts.push(t);
    html.push(esc(t));
  }
  if (moved > 0) {
    const t = fmtUnits(moved) + ' units to move between shops first';
    parts.push(t);
    html.push('<strong>' + esc(t) + '</strong>');
  }
  // a; a and b; a, b and c
  const join = (arr) => (arr.length < 2 ? arr.join('') : arr.slice(0, -1).join(', ') + ' and ' + arr[arr.length - 1]);
  return { fact: lead + join(parts) + '.', html: esc(lead) + join(html) + '.' };
}

function numberWord(n) {
  const w = ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten', 'Eleven', 'Twelve'];
  return n < w.length ? w[n] : String(n);
}

// The whole job in one call: read the files, put them together, plan.
function run(fileInputs, opts) {
  const o = opts || {};
  const settings = o.settings || {};
  const files = fileInputs.map((f) => {
    const fo = (o.fileOptions && own(o.fileOptions, f.name)) || {};
    const r = readFile(f.name, f.text, { kind: fo.kind, mapping: fo.mapping, yearHint: parseIsoDay(settings.planDate) || o.today || null });
    if (fo.ignored) r.ignored = true;
    return r;
  });
  const data = assemble(files, o.choices || {});
  // calendar changes typed into the app rather than loaded from a file
  for (const x of settings.extraAdjustments || []) {
    const a = adjustmentFromForm(x);
    if (a) { a.typed = true; data.adjustments.push(a); }
  }
  const result = plan(data, Object.assign({}, settings, { today: o.today, overrides: settings.overrides || o.overrides }));
  result.files = files;
  result.data = data;
  return result;
}
