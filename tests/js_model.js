#!/usr/bin/env node
// Runs functions from the browser app's model, for the Python parity tests.
//
// The model is the one JavaScript block between /* MODEL START */ and
// /* MODEL END */ in app/index.html. This script evaluates that block, reads a
// job from standard input and prints the results as JSON:
//
//   {"fn": "classifyText", "args": ["in for 2nds"]}            -> one result
//   [{"fn": "norm", "args": ["Se\u00e1n"]}, {"fn": "plural", ...}]   -> a list of results
//
// A job that throws gives {"__error__": "message"} in place of its result.
'use strict';

var fs = require('fs');
var path = require('path');

var htmlPath = process.env.SELECTION_NIGHT_HTML || path.join(__dirname, '..', 'app', 'index.html');
var html = fs.readFileSync(htmlPath, 'utf8');
var start = html.indexOf('/* MODEL START */');
var end = html.indexOf('/* MODEL END */');
if (start < 0 || end < 0 || end < start) {
  process.stderr.write('Could not find the MODEL block in ' + htmlPath + '\n');
  process.exit(1);
}
var source = html.slice(start, end);
var mod = { exports: {} };
// The block ends with an IIFE that exports through module.exports when it exists.
new Function('module', 'exports', source)(mod, mod.exports);
var M = mod.exports;

// Helpers that are not part of the model: reading a .zip as the browser app does, with the
// model's readZipEntries and Node's zlib in place of the browser's DecompressionStream.
var HELPERS = {
  // { error, names, parts: { name: text } } for the entries whose names match the pattern.
  __zipParts: function (file, pattern) {
    var zlib = require('zlib');
    var bytes = new Uint8Array(fs.readFileSync(file));
    var z = M.readZipEntries(bytes);
    var re = pattern ? new RegExp(pattern) : null, parts = {}, dec = new TextDecoder('utf-8');
    z.entries.forEach(function (e) {
      if (re && !re.test(e.name)) return;
      var raw = bytes.subarray(e.dataAt, e.dataAt + e.compressedSize);
      parts[e.name] = dec.decode(e.method === 8 ? zlib.inflateRawSync(raw) : raw);
    });
    return { error: z.error, names: z.entries.map(function (e) { return e.name; }), parts: parts };
  }
};

function runJob(job) {
  var fn = job && (HELPERS[job.fn] || M[job.fn]);
  if (!job || typeof job.fn !== 'string' || typeof fn !== 'function') {
    return { __error__: 'Unknown function: ' + (job && job.fn) };
  }
  try {
    var out = fn.apply(null, job.args || []);
    return out === undefined ? null : out;
  } catch (e) {
    return { __error__: String(e && e.stack || e) };
  }
}

var input = fs.readFileSync(0, 'utf8');
var job = JSON.parse(input);
var result = Array.isArray(job) ? job.map(runJob) : runJob(job);
process.stdout.write(JSON.stringify(result));
