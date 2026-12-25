// `node --test tests/js/` hands Node the folder itself, which Node 22 loads as a module: this
// file. It loads every *.test.js file here so their tests run and report together.
// `node --test tests/js/*.test.js` runs each file in its own process instead.
const fs = require('fs');
const path = require('path');

fs.readdirSync(__dirname).filter((n) => n.endsWith('.test.js')).sort().forEach((n) => require(path.join(__dirname, n)));
