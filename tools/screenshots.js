// Takes the README screenshots from app/index.html with Playwright and headless Chromium.
// Motion is switched off (reduced motion) so nothing is caught half way.
//   node tools/screenshots.js
const path = require('path');
const { chromium } = require('playwright');

const ROOT = path.join(__dirname, '..');
const APP = 'file://' + path.join(ROOT, 'app', 'index.html');
const OUT = path.join(ROOT, 'docs');

async function page(browser, width, height) {
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 2, reducedMotion: 'reduce', acceptDownloads: true });
  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', (e) => errors.push(e.message));
  p.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  await p.goto(APP);
  await p.waitForTimeout(500);
  p.errors = errors;
  return p;
}

async function pack(p, id) { await p.selectOption('#pack', id); await p.waitForTimeout(400); }
async function view(p, v) { await p.click('#tab-' + v); await p.waitForTimeout(350); }

(async () => {
  const browser = await chromium.launch();
  const shots = [];
  const shoot = async (p, name, opts) => { await p.screenshot(Object.assign({ path: path.join(OUT, name) }, opts || {})); shots.push(name); };

  let p = await page(browser, 1280, 800);
  await shoot(p, '1-the-rota-read.png');
  const lifted = await p.locator('#lifted').boundingBox();
  await p.evaluate((y) => window.scrollTo(0, y), lifted.y - 260);
  await p.waitForTimeout(200);
  await shoot(p, '2-her-week-lifted-out.png');
  await view(p, 'check');
  await shoot(p, '3-check-before-sending.png');
  await view(p, 'send');
  const dl = p.waitForEvent('download');
  await p.click('#send-go .btn-ink');
  await dl;
  await p.waitForTimeout(400);
  await p.evaluate(() => document.getElementById('toast').classList.remove('on'));
  await p.waitForTimeout(300);
  await shoot(p, '4-send-everyone-theirs.png');
  await view(p, 'changes');
  await shoot(p, '5-only-what-changed.png');
  await p.close();

  p = await page(browser, 1280, 800);
  await pack(p, 'me');
  await shoot(p, '6-one-person-every-schedule.png');
  await pack(p, 'fixtures');
  const months = await p.locator('#lifted').boundingBox();
  await p.evaluate((y) => window.scrollTo(0, y), months.y - 200);
  await p.waitForTimeout(200);
  await shoot(p, '7-fixtures-by-month.png');
  await pack(p, 'hours');
  await view(p, 'hours');
  await shoot(p, '8-hours-from-a-calendar.png');
  await p.close();

  p = await page(browser, 390, 844);
  await shoot(p, '9-on-a-phone.png');
  await p.close();
  await browser.close();
  console.log('Saved ' + shots.length + ' screenshots to docs/');
})();
