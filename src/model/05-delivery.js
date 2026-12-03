// ---------------------------------------------------------------------------
// Part 5: when the delivery arrives. Check what came against what was ordered,
// from the supplier's delivery note or from counts typed in, and draft the
// message asking for a credit.
// ---------------------------------------------------------------------------

function lineKeyOf(supplier, shop, sku) { return supplier + '|' + (shop || '*') + '|' + sku; }

// The order to check, from this plan.
function orderForCheck(result, o) {
  return { supplier: o.name, email: o.email || '', orderDay: o.sched.orderDay, delivery: o.sched.delivery,
    lines: o.lines.map((l) => ({ key: l.key, shop: l.pooled ? '' : l.shopName, sku: l.sku || '', name: l.name,
      caseSize: l.caseSize, units: l.units, costP: l.costP })) };
}

// The order to check, from an order CSV this app or the companion saved earlier.
function orderFromCSV(text) {
  const rows = parseCSV(text).rows.filter((r) => !isBlankRow(r));
  if (rows.length < 2) return { error: 'This order file has no lines.' };
  const h = rows[0].map(normHeader);
  const col = (n) => h.indexOf(n);
  const need = ['supplier', 'sku', 'product', 'units'];
  if (need.some((n) => col(n) < 0)) return { error: 'This is not an order file saved by Order day (it needs Supplier, SKU, Product and Units columns).' };
  const first = rows[1];
  const order = { supplier: first[col('supplier')], email: '', orderDay: parseIsoDay(first[col('order day')] || ''),
    delivery: parseIsoDay(first[col('delivery day')] || ''), lines: [] };
  for (const r of rows.slice(1)) {
    const units = parseNumber(r[col('units')]);
    if (units == null) continue;
    const cs = col('case size') >= 0 ? parseNumber(r[col('case size')]) : null;
    const cost = col('unit cost') >= 0 ? parseNumber(r[col('unit cost')]) : null;
    const shopName = col('deliver to') >= 0 ? r[col('deliver to')] : '';
    const sku = r[col('sku')] || '';
    const shop = /^(stockroom|each shop|shops)$/i.test(shopName) || looksLikeStockroom(shopName) ? '' : shopName;
    order.lines.push({ key: lineKeyOf(order.supplier, shop, sku || r[col('product')]), shop: shop, sku: sku, name: r[col('product')],
      caseSize: cs || 1, units: units, costP: cost != null ? toPence(cost) : null });
  }
  return order;
}

// Match the lines of a delivery note to the order: by code, then by name; by shop when the
// note says which shop, otherwise filling the order's lines for that product in turn.
function matchDelivery(order, noteRecords) {
  const received = Object.create(null);
  const extras = [];
  const notes = [];
  const byProduct = (rec) => {
    const sku = String(rec.sku || '').toLowerCase();
    let hits = order.lines.filter((l) => sku && l.sku.toLowerCase() === sku);
    if (!hits.length && rec.name) {
      const t = nameTokens(rec.name);
      let best = 0;
      for (const l of order.lines) best = Math.max(best, nameScore(t, nameTokens(l.name)));
      if (best >= 0.8) hits = order.lines.filter((l) => nameScore(t, nameTokens(l.name)) === best);
    }
    return hits;
  };
  let perCaseGuessed = 0;
  for (const rec of noteRecords) {
    let hits = byProduct(rec);
    if (rec.shop && hits.some((l) => l.shop)) {
      const k = shopKey(rec.shop);
      // the note says which shop: only that shop's line counts, otherwise it was not ordered for it
      hits = hits.filter((l) => l.shop && (shopKey(l.shop) === k || shopKey(l.shop).indexOf(k) >= 0 || k.indexOf(shopKey(l.shop)) >= 0));
    }
    if (!hits.length) {
      extras.push({ sku: rec.sku, name: rec.name || rec.sku, units: rec.qty, inCases: rec.inCases, priceP: rec.priceP, shop: rec.shop || '' });
      continue;
    }
    const caseSize = hits[0].caseSize || 1;
    let units = rec.inCases ? rec.qty * caseSize : rec.qty;
    // a price per case is turned into a price per unit; when the note does not say, the
    // nearer of the two readings to the list cost is taken
    let price = rec.priceP;
    if (price != null && caseSize > 1) {
      const cost = hits[0].costP;
      if (rec.pricePerCase) price = price / caseSize;
      else if (cost != null && Math.abs(price / caseSize - cost) < Math.abs(price - cost)) { price = price / caseSize; perCaseGuessed++; }
    }
    for (let i = 0; i < hits.length; i++) {
      const l = hits[i];
      const got = received[l.key] || (received[l.key] = { units: 0, damaged: 0, priceP: null });
      const room = Math.max(0, l.units - got.units);
      const take = i === hits.length - 1 ? units : Math.min(units, room);
      got.units += take;
      units -= take;
      if (price != null) got.priceP = price;
      if (units <= 0) break;
    }
  }
  if (perCaseGuessed) notes.push(plural(perCaseGuessed, 'price') + ' on the note read as per case, since that is nearer your list cost.');
  return { received: received, extras: extras, notes: notes };
}

// Compare. received: { lineKey: { units, damaged, priceP } } for every order line looked at.
function checkDelivery(order, received, extras, opts) {
  const o = opts || {};
  const lines = [];
  let shortUnits = 0;
  let shortValue = 0;
  let overUnits = 0;
  let priceExtra = 0;
  for (const l of order.lines) {
    const got = received[l.key] || { units: 0, damaged: 0, priceP: null };
    const damaged = Math.max(0, +got.damaged || 0);
    const units = Math.max(0, +got.units || 0);
    const good = Math.max(0, units - damaged);
    const diff = good - l.units;
    const unitCost = l.costP;
    const charged = got.priceP != null ? got.priceP : null;
    const issues = [];
    let status = 'ok';
    if (units === 0 && l.units > 0) { status = 'missing'; issues.push('not delivered'); } else if (diff < 0) { status = 'short'; issues.push(fmtUnits(-diff) + ' short' + (damaged ? ' (' + fmtUnits(damaged) + ' damaged or out of date)' : '')); } else if (diff > 0) { status = 'over'; issues.push(fmtUnits(diff) + ' more than ordered'); }
    let dearer = 0;
    if (charged != null && unitCost != null && Math.abs(charged - unitCost) >= 0.5) {
      dearer = charged - unitCost;
      issues.push((dearer > 0 ? 'charged ' + money(Math.round(dearer), o.currency) + ' a unit more' : 'charged ' + money(Math.round(-dearer), o.currency) + ' a unit less') + ' than your list cost');
      if (status === 'ok') status = dearer > 0 ? 'dearer' : 'cheaper';
    }
    if (diff < 0) { shortUnits += -diff; shortValue += -diff * (charged != null ? charged : unitCost || 0); }
    if (diff > 0) overUnits += diff;
    if (dearer > 0) priceExtra += dearer * good;
    lines.push({ key: l.key, shop: l.shop, sku: l.sku, name: l.name, ordered: l.units, delivered: units, damaged: damaged,
      diff: diff, costP: unitCost, chargedP: charged, status: status, issues: issues });
  }
  const extraLines = (extras || []).map((x) => ({ shop: x.shop || '', sku: x.sku || '', name: x.name, ordered: 0,
    delivered: x.units, inCases: !!x.inCases, chargedP: x.priceP, status: 'extra',
    issues: ['not on the order' + suggestFor(x, lines)] }));
  const creditP = Math.round(shortValue + priceExtra);
  const problems = lines.filter((l) => l.status !== 'ok' && l.status !== 'cheaper').length + extraLines.length;
  return { supplier: order.supplier, email: order.email, delivery: order.delivery, lines: lines, extras: extraLines,
    shortUnits: shortUnits, overUnits: overUnits, creditP: creditP, priceExtraP: Math.round(priceExtra),
    shortValueP: Math.round(shortValue), problems: problems };
}

// "Not on the order" lines are often swaps for something that did not come.
function suggestFor(x, lines) {
  const t = nameTokens(x.name);
  let best = null;
  let bestS = 0;
  // lines that came short at the same shop first, then the closest name
  const k = x.shop ? shopKey(x.shop) : '';
  for (const l of lines) {
    if (l.diff >= 0) continue;
    const s = nameScore(t, nameTokens(l.name)) + (k && l.shop && shopKey(l.shop) === k ? 1 : 0);
    if (s > bestS) { bestS = s; best = l; }
  }
  return best && bestS >= 0.4 ? ': perhaps sent in place of ' + best.name + (best.shop ? ' for ' + best.shop : '') : '';
}

function deliverySummary(check, currency) {
  if (!check.problems) return 'Everything on the order arrived as ordered.';
  const bits = [];
  const short = check.lines.filter((l) => l.status === 'short' || l.status === 'missing');
  if (short.length) bits.push(plural(short.length, 'line') + ' short (' + fmtUnits(check.shortUnits) + ' units)');
  const over = check.lines.filter((l) => l.status === 'over');
  if (over.length) bits.push(plural(over.length, 'line') + ' over');
  const dear = check.lines.filter((l) => l.chargedP != null && l.costP != null && l.chargedP - l.costP >= 0.5);
  if (dear.length) bits.push(plural(dear.length, 'price') + ' above your list');
  if (check.extras.length) bits.push(plural(check.extras.length, 'item') + ' not on the order');
  let t = bits.length > 1 ? bits.slice(0, -1).join(', ') + ' and ' + bits[bits.length - 1] : bits[0];
  t = t.charAt(0).toUpperCase() + t.slice(1);
  return t + (check.creditP > 0 ? ': ask for a credit of ' + money(check.creditP, currency) + '.' : '.');
}

function goodsInCSV(check) {
  const rows = [['Shop', 'SKU', 'Product', 'Ordered', 'Delivered', 'Damaged or out of date', 'Difference', 'List cost', 'Charged', 'Status', 'Note']];
  for (const l of check.lines) {
    rows.push([l.shop || 'Stockroom', l.sku, l.name, fmtUnits(l.ordered), fmtUnits(l.delivered), fmtUnits(l.damaged), fmtUnits(l.diff),
      plainMoney(l.costP), l.chargedP != null ? plainMoney(Math.round(l.chargedP)) : '', l.status, l.issues.join('; ')]);
  }
  for (const x of check.extras) {
    // not on the order, so its case size may be unknown: cases and the note's own price go in the note
    const what = x.inCases ? fmtUnits(x.delivered) + (x.delivered === 1 ? ' case' : ' cases') : fmtUnits(x.delivered) + ' units';
    rows.push([x.shop || '', x.sku, x.name, '0', x.inCases ? '' : fmtUnits(x.delivered), '0', '', '', '', 'extra',
      what + (x.chargedP != null ? ' at ' + plainMoney(Math.round(x.chargedP)) + ' each' : '') + '; ' + x.issues.join('; ')]);
  }
  return toCSV(rows);
}

function creditText(check, currency, signature) {
  const out = ['Hello,', '', 'Thank you for our delivery' + (check.delivery != null ? ' on ' + longDay(check.delivery) : '') + '. When we checked it against our order we found:', ''];
  for (const l of check.lines) {
    if (l.status === 'ok' || l.status === 'cheaper') continue;
    out.push('  ' + l.name + (l.shop ? ' (' + l.shop + ')' : '') + ': ordered ' + fmtUnits(l.ordered) + ', received ' + fmtUnits(l.delivered) +
      (l.damaged ? ' including ' + fmtUnits(l.damaged) + ' damaged or out of date' : '') + '. ' + capital(l.issues.join('; ')) + '.');
  }
  for (const x of check.extras) out.push('  ' + x.name + (x.shop ? ' (' + x.shop + ')' : '') + ': ' + fmtUnits(x.delivered) + (x.inCases ? (x.delivered === 1 ? ' case' : ' cases') : '') + ' received, ' + x.issues.join('; ') + '.');
  out.push('');
  if (check.creditP > 0) out.push('Please could you send a credit note for ' + money(check.creditP, currency) + (check.shortValueP && check.priceExtraP ? ' (' + money(check.shortValueP, currency) + ' for the missing stock and ' + money(check.priceExtraP, currency) + ' for the price difference)' : '') + ', or let us know if the missing items are on their way.');
  else out.push('Please could you let us know how you would like to sort these out.');
  out.push('');
  out.push('Thank you,');
  if (String(signature || '').trim()) out.push(String(signature).trim());
  return out.join('\n') + '\n';
}

function capital(s) { return s ? s.charAt(0).toUpperCase() + s.slice(1) : s; }

function creditEml(check, currency, signature) {
  const headers = [];
  if (check.email) headers.push('To: ' + check.email);
  headers.push('Subject: Our delivery' + (check.delivery != null ? ' on ' + longDay(check.delivery) : '') + ': items short or different');
  headers.push('X-Unsent: 1', 'MIME-Version: 1.0', 'Content-Type: text/plain; charset=utf-8', 'Content-Transfer-Encoding: 8bit');
  return headers.join('\r\n') + '\r\n\r\n' + creditText(check, currency, signature).replace(/\n/g, '\r\n');
}

API.orderForCheck = orderForCheck;
API.orderFromCSV = orderFromCSV;
API.matchDelivery = matchDelivery;
API.checkDelivery = checkDelivery;
API.deliverySummary = deliverySummary;
API.goodsInCSV = goodsInCSV;
API.creditText = creditText;
API.creditEml = creditEml;
