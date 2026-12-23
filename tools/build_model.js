// Join src/model/*.js into the one MODEL block the app carries.
const fs = require('fs');
const path = require('path');
const dir = path.join(__dirname, '..', 'src', 'model');
const parts = fs.readdirSync(dir).filter((f) => f.endsWith('.js')).sort();
const body = parts.map((f) => `// ==== ${f}\n` + fs.readFileSync(path.join(dir, f), 'utf8')).join('\n');
const block = `/* MODEL START */\nconst YNH = (function () {\n'use strict';\n${body}\n})();\nif (typeof module !== 'undefined' && module.exports) module.exports = YNH;\n/* MODEL END */\n`;
if (require.main === module) process.stdout.write(block);
module.exports = block;
