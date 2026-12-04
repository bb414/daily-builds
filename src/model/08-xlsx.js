// ---------------------------------------------------------------------------
// 08 Excel workbooks (.xlsx), read without any library: the file is a zip of
// XML parts. Each worksheet becomes CSV text, which the readers above take as
// they would any export. Cells formatted as dates become ISO dates.
// ---------------------------------------------------------------------------

function u16(b, i) { return b[i] | (b[i + 1] << 8); }
function u32(b, i) { return (b[i] | (b[i + 1] << 8) | (b[i + 2] << 16) | (b[i + 3] << 24)) >>> 0; }
function isZip(bytes) { return bytes && bytes.length > 4 && bytes[0] === 0x50 && bytes[1] === 0x4B && bytes[2] === 0x03 && bytes[3] === 0x04; }

// The zip's central directory: name, method, sizes and where each part starts.
function zipEntries(b) {
  var end = -1;
  for (var i = b.length - 22; i >= Math.max(0, b.length - 66000); i--) { if (u32(b, i) === 0x06054b50) { end = i; break; } }
  if (end < 0) throw new Error('not a complete zip file');
  var n = u16(b, end + 10), off = u32(b, end + 16), out = {};
  for (var k = 0; k < n; k++) {
    if (u32(b, off) !== 0x02014b50) throw new Error('damaged zip directory');
    var method = u16(b, off + 10), csize = u32(b, off + 20), nlen = u16(b, off + 28), xlen = u16(b, off + 30), clen = u16(b, off + 32), lho = u32(b, off + 42);
    var name = '';
    for (var j = 0; j < nlen; j++) name += String.fromCharCode(b[off + 46 + j]);
    var start = lho + 30 + u16(b, lho + 26) + u16(b, lho + 28);
    out[name] = { method: method, start: start, size: csize };
    off += 46 + nlen + xlen + clen;
  }
  return out;
}
function utf8(bytes) {
  if (typeof TextDecoder !== 'undefined') return new TextDecoder('utf-8').decode(bytes);
  return decodeURIComponent(escape(String.fromCharCode.apply(null, bytes)));
}
function inflateRaw(bytes) {
  if (typeof DecompressionStream === 'undefined') return Promise.reject(new Error('this browser cannot unpack workbooks'));
  var ds = new DecompressionStream('deflate-raw');
  var w = ds.writable.getWriter();
  w.write(bytes); w.close();
  return new Response(ds.readable).arrayBuffer().then(function (ab) { return new Uint8Array(ab); });
}
function zipText(b, entries, name) {
  var e = entries[name];
  if (!e) return Promise.resolve(null);
  var data = b.subarray(e.start, e.start + e.size);
  if (e.method === 0) return Promise.resolve(utf8(data));
  if (e.method === 8) return inflateRaw(data).then(utf8);
  return Promise.reject(new Error('unsupported compression in ' + name));
}

function xmlDecode(s) {
  return s.replace(/&(lt|gt|amp|quot|apos|#\d+|#x[0-9a-f]+);/gi, function (m, e) {
    var l = e.toLowerCase();
    if (l === 'lt') return '<'; if (l === 'gt') return '>'; if (l === 'amp') return '&'; if (l === 'quot') return '"'; if (l === 'apos') return "'";
    var cp = l[1] === 'x' ? parseInt(l.slice(2), 16) : parseInt(l.slice(1), 10);
    return cp > 0xFFFF ? String.fromCharCode(0xD800 + ((cp - 0x10000) >> 10), 0xDC00 + ((cp - 0x10000) & 0x3FF)) : String.fromCharCode(cp);
  });
}
function attr(tag, name) {
  var m = new RegExp('\\s' + name + '="([^"]*)"').exec(tag);
  return m ? xmlDecode(m[1]) : '';
}
// All the text in <t> elements inside one shared string or inline string (rich text has several).
function textRuns(xml) {
  var out = '', re = /<t(?:\s[^>]*)?>([\s\S]*?)<\/t>|<t\s*\/>/g, m;
  while ((m = re.exec(xml))) out += m[1] ? xmlDecode(m[1]) : '';
  return out;
}
var DATE_FMT_IDS = { 14: 1, 15: 1, 16: 1, 17: 1, 18: 0, 19: 0, 20: 0, 21: 0, 22: 1, 27: 1, 30: 1, 36: 1, 45: 0, 46: 0, 47: 0, 50: 1, 57: 1 };
function dateStyles(stylesXml) {
  var custom = {}, out = [];
  if (!stylesXml) return out;
  var re = /<numFmt\s[^>]*>/g, m;
  while ((m = re.exec(stylesXml))) {
    var code = attr(m[0], 'formatCode').replace(/"[^"]*"|\[[^\]]*\]|\\./g, '');
    custom[attr(m[0], 'numFmtId')] = /[dy]/i.test(code) || (/m/i.test(code) && !/[hs]/i.test(code) && /[\/\-.]/.test(code));
  }
  var xfs = /<cellXfs[^>]*>([\s\S]*?)<\/cellXfs>/.exec(stylesXml);
  if (!xfs) return out;
  var xr = /<xf\s[^>]*?(?:\/>|>)/g;
  while ((m = xr.exec(xfs[1]))) {
    var id = attr(m[0], 'numFmtId');
    out.push(DATE_FMT_IDS[id] === 1 || custom[id] === true);
  }
  return out;
}
function colIndex(ref) {
  var m = /^([A-Z]+)/.exec(ref || ''), n = 0;
  if (!m) return -1;
  for (var i = 0; i < m[1].length; i++) n = n * 26 + (m[1].charCodeAt(i) - 64);
  return n - 1;
}
function serialToIso(v) {
  var days = Math.floor(v + 1e-9);
  if (days < 1 || days > 80000) return null;
  return isoFromDayNum(days - 25569);
}
function numText(v) {
  if (Math.abs(v - Math.round(v)) < 1e-9) return String(Math.round(v));
  var s = String(Math.round(v * 1e10) / 1e10);
  return /e/i.test(s) ? v.toFixed(10).replace(/0+$/, '') : s;
}
function sheetRows(xml, shared, isDate) {
  // Excel leaves empty rows out, so each row goes where its number says (line numbers then match the sheet).
  var rows = [], rr = /<row\b([^>]*?)\/>|<row\b([^>]*)>([\s\S]*?)<\/row>/g, m;
  while ((m = rr.exec(xml))) {
    var rattr = m[1] !== undefined ? m[1] : m[2], rn = parseInt(attr('<row ' + rattr, 'r'), 10);
    if (rn > 0 && rn <= 1048576) while (rows.length < rn - 1) rows.push([]);
    var cells = [], body = m[3] || '';
    var cr = /<c\b([^>]*?)(?:\/>|>([\s\S]*?)<\/c>)/g, c, next = 0;
    while ((c = cr.exec(body))) {
      var a = c[1], inner = c[2] || '';
      var idx = colIndex(attr('<c ' + a, 'r'));
      if (idx < 0) idx = next;
      next = idx + 1;
      var t = attr('<c ' + a, 't'), s = attr('<c ' + a, 's');
      var vm = /<v>([\s\S]*?)<\/v>/.exec(inner), v = vm ? xmlDecode(vm[1]) : '';
      var out = '';
      if (t === 's') out = shared[+v] || '';
      else if (t === 'inlineStr') out = textRuns(inner);
      else if (t === 'str' || t === 'e') out = v;
      else if (t === 'b') out = v === '1' ? 'TRUE' : 'FALSE';
      else if (v !== '') {
        var num = parseFloat(v);
        out = isDate[+s] && !isNaN(num) ? (serialToIso(num) || numText(num)) : (isNaN(num) ? v : numText(num));
      }
      while (cells.length < idx) cells.push('');
      cells[idx] = out;
    }
    rows.push(cells);
  }
  return rows;
}
function rowsToCsv(rows) {
  var width = 0;
  rows.forEach(function (r) { var w = r.length; while (w > 0 && clean(r[w - 1]) === '') w--; width = Math.max(width, w); });
  return rows.map(function (r) {
    var out = [];
    for (var i = 0; i < width; i++) { var v = r[i] === undefined ? '' : String(r[i]); out.push(/[",\r\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v); }
    return out.join(',');
  }).join('\r\n') + '\r\n';
}

// Workbook bytes in, one CSV text per sheet that has anything in it out.
function xlsxToCsv(bytes) {
  var b = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  var entries;
  try { entries = zipEntries(b); } catch (e) { return Promise.reject(e); }
  if (!entries['xl/workbook.xml']) return Promise.reject(new Error(entries['word/document.xml'] ? 'this is a Word document, not a spreadsheet' : 'this zip is not an Excel workbook'));
  return Promise.all([zipText(b, entries, 'xl/workbook.xml'), zipText(b, entries, 'xl/_rels/workbook.xml.rels'), zipText(b, entries, 'xl/sharedStrings.xml'), zipText(b, entries, 'xl/styles.xml')]).then(function (parts) {
    var wb = parts[0], rels = parts[1] || '', ss = parts[2] || '', isDate = dateStyles(parts[3]);
    var shared = [], sr = /<si>([\s\S]*?)<\/si>|<si\s*\/>/g, m;
    while ((m = sr.exec(ss))) shared.push(m[1] ? textRuns(m[1]) : '');
    var target = {};
    var rr = /<Relationship\s[^>]*>/g;
    while ((m = rr.exec(rels))) target[attr(m[0], 'Id')] = attr(m[0], 'Target');
    var sheets = [], sh = /<sheet\s[^>]*>/g;
    while ((m = sh.exec(wb))) {
      var tgt = target[attr(m[0], 'r:id')] || '';
      var path = tgt.charAt(0) === '/' ? tgt.slice(1) : 'xl/' + tgt.replace(/^\.\//, '');
      sheets.push({ name: attr(m[0], 'name'), path: path, hidden: /hidden/i.test(attr(m[0], 'state')) });
    }
    return Promise.all(sheets.map(function (s) { return zipText(b, entries, s.path); })).then(function (xmls) {
      var out = [];
      sheets.forEach(function (s, i) {
        if (!xmls[i] || s.hidden) return;
        var rows = sheetRows(xmls[i], shared, isDate);
        if (!rows.some(function (r) { return r.some(function (c) { return clean(c) !== ''; }); })) return;
        out.push({ sheet: s.name, csv: rowsToCsv(rows) });
      });
      return out;
    });
  });
}
function sheetFileName(book, sheet, count) { return count > 1 ? book.replace(/\.xlsx?$/i, '') + ' (' + sheet + ').csv' : book.replace(/\.xlsx?$/i, '') + '.csv'; }
