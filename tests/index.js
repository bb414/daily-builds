// Entry point for `node --test tests/`: Node 22 runs a directory argument as a
// module, so this file loads every model test file into one test run.
// Each file also runs on its own: `node --test tests/test_model_text.js`.
'use strict';
const fs = require('fs');
fs.readdirSync(__dirname).filter((n) => /^test_model.*\.js$/.test(n)).sort().forEach((n) => require('./' + n));
