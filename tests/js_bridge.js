#!/usr/bin/env node
/*
 * Calls the browser model (src/model.js) from the Python tests.
 *
 * Reads one JSON object from stdin:
 *   {"fn": "importTeams", "args": [...], "drop": ["ctx", "state"]}
 * calls require('../src/model.js')[fn](...args), removes any keys named in
 * "drop" (at any depth) from the result and prints JSON.stringify(result).
 * {"batch": [call, call, ...]} prints a list of results, one per call.
 *
 * A call that throws gives {"__error__": message}. A name that is a constant
 * (RUBRICS, VERSION, ...) gives its value. A few helpers that are not in the
 * model (the RNG returns a function, which JSON cannot carry) are below.
 */
'use strict';
var fs = require('fs');
var path = require('path');
var FH = require(path.join(__dirname, '..', 'src', 'model.js'));

var EXTRA = {
  rngSequence: function (seed, n) {
    var rng = FH.makeRng(seed), out = [];
    for (var i = 0; i < n; i++) out.push(rng());
    return out;
  },
  randIntSequence: function (seed, ns) {
    var rng = FH.makeRng(seed);
    return ns.map(function (n) { return FH.randInt(rng, n); });
  },
  shuffleSeeded: function (seed, arr, times) {
    var rng = FH.makeRng(seed), out = [];
    for (var i = 0; i < (times || 1); i++) out.push(FH.shuffle(rng, arr));
    return out;
  },
  normal12Sequence: function (seed, n) {
    var rng = FH.makeRng(seed), out = [];
    for (var i = 0; i < n; i++) out.push(FH.normal12(rng));
    return out;
  },
  // chain(value, [["runAll"], ["eventsForTeam", "t-x"], ["makeICS", {}]]):
  // each step calls fn(previous result, ...extra args)
  chain: function (value, steps) {
    var v = value;
    steps.forEach(function (s) { v = FH[s[0]].apply(null, [v].concat(s.slice(1))); });
    return v;
  }
};

function strip(v, drop) {
  if (Array.isArray(v)) return v.map(function (x) { return strip(x, drop); });
  if (v && typeof v === 'object') {
    var o = {};
    Object.keys(v).forEach(function (k) { if (!drop[k]) o[k] = strip(v[k], drop); });
    return o;
  }
  return v;
}

function call(c) {
  try {
    var fn = Object.prototype.hasOwnProperty.call(FH, c.fn) ? FH[c.fn] : EXTRA[c.fn];
    if (fn === undefined) return { __error__: 'No such function: ' + c.fn };
    var result = typeof fn === 'function' ? fn.apply(null, c.args || []) : fn;
    if (c.drop && c.drop.length) {
      var drop = {};
      c.drop.forEach(function (k) { drop[k] = true; });
      result = strip(result, drop);
    }
    return result === undefined ? null : result;
  } catch (e) {
    return { __error__: e && e.message ? e.message : String(e) };
  }
}

var input = JSON.parse(fs.readFileSync(0, 'utf8'));
var output = input.batch ? input.batch.map(call) : call(input);
process.stdout.write(JSON.stringify(output));
