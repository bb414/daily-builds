// ---------------------------------------------------------------------------
// Part 6: outputs to pass on. An Excel workbook of the orders with live formulas,
// and a short briefing for each shop of what arrives, what moves and what to watch.
// The workbook is described here as its XML parts; the app and the companion each
// zip them up themselves.
// ---------------------------------------------------------------------------

function xmlEsc(s) {
  return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function colName(n) {
  let s = '';
  let x = n + 1;
  while (x > 0) { const r = (x - 1) % 26; s = String.fromCharCode(65 + r) + s; x = Math.floor((x - 1) / 26); }
  return s;
}

// A cell: text, a number, a date (day number), money in pence, or a formula with its value.
function xcell(ref, v) {
  if (v == null || v === '') return '';
  if (typeof v === 'object' && v.f) {
    const style = v.money ? ' s="2"' : '';
    const text = typeof v.v === 'string' ? ' t="str"' : '';
    return '<c r="' + ref + '"' + style + text + '><f>' + xmlEsc(v.f) + '</f><v>' + xmlEsc(v.money ? plainMoney(v.v) : String(v.v)) + '</v></c>';
  }
  if (typeof v === 'object' && v.day != null) return '<c r="' + ref + '" s="3"><v>' + (v.day + 25569) + '</v></c>';
  if (typeof v === 'object' && v.pence != null) return '<c r="' + ref + '" s="2"><v>' + plainMoney(v.pence) + '</v></c>';
  if (typeof v === 'object' && v.bold != null) return '<c r="' + ref + '" s="1" t="inlineStr"><is><t xml:space="preserve">' + xmlEsc(v.bold) + '</t></is></c>';
  if (typeof v === 'number') return '<c r="' + ref + '"><v>' + String(v) + '</v></c>';
  return '<c r="' + ref + '" t="inlineStr"><is><t xml:space="preserve">' + xmlEsc(v) + '</t></is></c>';
}

function sheetXml(rows, widths) {
  const cols = widths ? '<cols>' + widths.map((w, i) => '<col min="' + (i + 1) + '" max="' + (i + 1) + '" width="' + w + '" customWidth="1"/>').join('') + '</cols>' : '';
  const body = rows.map((r, ri) => '<row r="' + (ri + 1) + '">' + r.map((v, ci) => xcell(colName(ci) + (ri + 1), v)).join('') + '</row>').join('');
  return '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' +
    '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>' +
    cols + '<sheetData>' + body + '</sheetData></worksheet>';
}

function workbookParts(result) {
  const cur = result.settings.currency;
  const b = (t) => ({ bold: t });
  // Orders: one row per line; units and line cost are formulas, so changing a case count in Excel updates them
  const orders = [[b('Supplier'), b('Order day'), b('Delivery day'), b('Deliver to'), b('SKU'), b('Product'), b('Cases'), b('Case size'), b('Units'), b('Unit cost'), b('Line cost')]];
  for (const o of result.orders) {
    if (!o.lines.length) continue;
    for (const l of o.lines) {
      const r = orders.length + 1;
      orders.push([o.name, { day: o.sched.orderDay }, { day: o.sched.delivery }, l.pooled ? deliverToName(result, o) : l.shopName, l.sku, l.name,
        l.cases, l.caseSize, { f: 'G' + r + '*H' + r, v: l.units }, l.costP != null ? { pence: l.costP } : '',
        { f: 'I' + r + '*J' + r, v: l.lineP || 0, money: true }]);
    }
  }
  const last = orders.length;
  orders.push(['', '', '', '', '', b('Total'), { f: 'SUM(G2:G' + last + ')', v: result.orders.reduce((a, o) => a + o.cases, 0) }, '',
    { f: 'SUM(I2:I' + last + ')', v: result.orders.reduce((a, o) => a + o.units, 0) }, '',
    { f: 'SUM(K2:K' + last + ')', v: result.orders.reduce((a, o) => a + o.totalP, 0), money: true }]);
  // By supplier: totals that follow the Orders sheet, with the minimum order check
  const sup = [[b('Supplier'), b('Email'), b('Order day'), b('Delivery day'), b('Cases'), b('Total'), b('Minimum order'), b('Minimum reached?')]];
  for (const o of result.orders) {
    if (!o.lines.length) continue;
    const r = sup.length + 1;
    const name = o.name.replace(/"/g, '""');
    sup.push([o.name, o.email || '', { day: o.sched.orderDay }, { day: o.sched.delivery },
      { f: 'SUMIF(Orders!A:A,"' + name + '",Orders!G:G)', v: o.cases },
      { f: 'SUMIF(Orders!A:A,"' + name + '",Orders!K:K)', v: o.totalP, money: true },
      o.minOrderP ? { pence: o.minOrderP } : '',
      o.minOrderP ? { f: 'IF(F' + r + '>=G' + r + ',"Yes","No: "&TEXT(G' + r + '-F' + r + ',"0.00")&" short")', v: o.totalP >= o.minOrderP ? 'Yes' : 'No: ' + plainMoney(o.minOrderP - o.totalP) + ' short' } : 'No minimum']);
  }
  // Moves and van sends, as values
  const moves = [[b('Day'), b('From'), b('To'), b('SKU'), b('Product'), b('Units'), b('Why')]];
  for (const m of result.moves) moves.push([{ day: result.planDate }, result.shops[m.from].name, result.shops[m.to].name, result.products[m.product].sku, result.products[m.product].name, m.qty, m.reason]);
  for (const x of result.sends) moves.push([{ day: x.day }, result.room >= 0 ? result.shops[result.room].name : 'Stockroom', result.shops[x.to].name, result.products[x.product].sku, result.products[x.product].name, x.qty, x.reason]);
  // The full working, as in the working CSV
  const working = parseCSV(planCSV(result)).rows.filter((r) => r.length > 1).map((r, i) => (i === 0 ? r.map(b) : r.map((c) => (c !== '' && /^-?\d+(\.\d+)?$/.test(c) ? +c : c))));
  const sheets = [['Orders', orders, [24, 12, 12, 16, 12, 34, 8, 10, 8, 11, 12]], ['By supplier', sup, [26, 30, 12, 12, 8, 12, 14, 22]],
    ['Moves', moves, [12, 16, 16, 12, 34, 8, 60]], ['Working', working, null]];
  const money = cur === '£' ? '"£"#,##0.00' : cur === '€' ? '"€"#,##0.00' : cur === 'S$' ? '"S$"#,##0.00' : '"$"#,##0.00';
  const ns = 'http://schemas.openxmlformats.org';
  const parts = {
    '[Content_Types].xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="' + ns + '/package/2006/content-types">' +
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>' +
      '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>' +
      '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>' +
      sheets.map((s, i) => '<Override PartName="/xl/worksheets/sheet' + (i + 1) + '.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>').join('') + '</Types>',
    '_rels/.rels': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="' + ns + '/package/2006/relationships"><Relationship Id="rId1" Type="' + ns + '/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
    'xl/workbook.xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<workbook xmlns="' + ns + '/spreadsheetml/2006/main" xmlns:r="' + ns + '/officeDocument/2006/relationships"><bookViews><workbookView/></bookViews><sheets>' +
      sheets.map((s, i) => '<sheet name="' + xmlEsc(s[0]) + '" sheetId="' + (i + 1) + '" r:id="rId' + (i + 1) + '"/>').join('') + '</sheets><calcPr fullCalcOnLoad="1"/></workbook>',
    'xl/_rels/workbook.xml.rels': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="' + ns + '/package/2006/relationships">' +
      sheets.map((s, i) => '<Relationship Id="rId' + (i + 1) + '" Type="' + ns + '/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet' + (i + 1) + '.xml"/>').join('') +
      '<Relationship Id="rId99" Type="' + ns + '/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>',
    'xl/styles.xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<styleSheet xmlns="' + ns + '/spreadsheetml/2006/main">' +
      '<numFmts count="2"><numFmt numFmtId="164" formatCode="' + xmlEsc(money) + '"/><numFmt numFmtId="165" formatCode="ddd d mmm yyyy"/></numFmts>' +
      '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>' +
      '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders>' +
      '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>' +
      '<cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>' +
      '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/><xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>' +
      '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>',
  };
  sheets.forEach((s, i) => { parts['xl/worksheets/sheet' + (i + 1) + '.xml'] = sheetXml(s[1], s[2]); });
  return parts;
}

function workbookFileName(result) { return 'orders-' + isoDay(result.planDate) + '.xlsx'; }

// Each shop's week ahead: deliveries, van and moves in and out, and what to watch.
function shopBriefings(result) {
  const out = [];
  for (const s of result.sellShops) {
    const shop = result.shops[s];
    const lines = [shop.name + ': the week from ' + longDay(result.planDate), ''];
    const arriving = [];
    for (const o of result.orders) {
      if (!o.lines.length || o.placeholder) continue;
      const mine = o.lines.filter((l) => !l.pooled && l.shop === s);
      if (mine.length) arriving.push({ day: o.sched.delivery, text: shortDay(o.sched.delivery) + ', ' + o.name + ': ' + mine.map((l) => plural(l.cases, 'case') + ' of ' + l.name).join(', ') });
    }
    const sends = result.sends.filter((x) => x.to === s);
    if (sends.length) {
      const day = sends[0].day;
      arriving.push({ day: day, text: shortDay(day) + ', van from ' + (result.room >= 0 ? result.shops[result.room].name : 'the stockroom') + ': ' + sends.map((x) => fmtUnits(x.qty) + ' ' + result.products[x.product].name).join(', ') });
    }
    arriving.sort((a, b) => a.day - b.day);
    lines.push('Arriving');
    if (arriving.length) for (const a of arriving) lines.push('  ' + a.text);
    else lines.push('  Nothing this week.');
    const ins = result.moves.filter((m) => m.to === s);
    const outs = result.moves.filter((m) => m.from === s);
    if (ins.length || outs.length) {
      lines.push('');
      lines.push('Moving today');
      for (const m of outs) lines.push('  Send ' + fmtUnits(m.qty) + ' ' + result.products[m.product].name + ' to ' + result.shops[m.to].name);
      for (const m of ins) lines.push('  Expect ' + fmtUnits(m.qty) + ' ' + result.products[m.product].name + ' from ' + result.shops[m.from].name);
    }
    const watch = [];
    for (const l of result.lines) {
      if (l.shop !== s) continue;
      if (l.status === 'short' || l.status === 'out') watch.push(result.products[l.product].name + (l.runOut != null && l.runOut > result.planDate ? ' may run out by ' + shortDay(l.runOut) : ' may run out today') + ', before more arrives');
    }
    for (const x of result.expiry) if (x.shop === s) watch.push(fmtUnits(x.qty) + ' ' + result.products[x.product].name + ' best before ' + shortDay(x.bestBefore) + ': put at the front');
    if (watch.length) {
      lines.push('');
      lines.push('Watch');
      for (const w of watch) lines.push('  ' + w);
    }
    out.push({ shop: shop.name, text: lines.join('\n') + '\n' });
  }
  return out;
}

API.workbookParts = workbookParts;
API.workbookFileName = workbookFileName;
API.shopBriefings = shopBriefings;
API.colName = colName;
