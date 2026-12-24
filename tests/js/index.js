// Entry point so that `node --test tests/js/` runs the whole suite: Node treats
// the folder as a module and runs this file, which loads every *.test.js file
// beside it. Each test file also runs on its own: node --test tests/js/zip.test.js
'use strict';
const fs = require('node:fs');
const path = require('node:path');

fs.readdirSync(__dirname).filter(function (f) { return /\.test\.js$/.test(f); }).sort()
  .forEach(function (f) { require(path.join(__dirname, f)); });
