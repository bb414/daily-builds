// Recipes: every one is for a real job, plans cleanly and keeps to known settings.
const test = require('node:test');
const assert = require('node:assert/strict');
const { readPdf } = require('./helpers');
const { loadModel } = require('./load-model');

const M = loadModel();
const SAMPLE = { booklet: 'samples/brackenford-programme.pdf', handout: 'samples/operations-lecture-slides.pdf', poster: 'samples/window-poster.pdf', cards: 'samples/case-club-card.pdf' };

test('recipe ids are unique, every job has some, and they only use settings that exist', () => {
  const ids = M.RECIPES.map((r) => r.id);
  assert.equal(new Set(ids).size, ids.length);
  M.JOBS.forEach((job) => assert.ok(M.recipesFor(job).length >= 3, job));
  M.RECIPES.forEach((r) => Object.keys(r.settings).forEach((k) => assert.ok(k in M.DEFAULTS[r.job], r.id + ' uses ' + k)));
});

test('every recipe plans its job on the matching sample without a problem to fix', async () => {
  for (const r of M.RECIPES) {
    const { file } = await readPdf(SAMPLE[r.job]);
    const applied = M.applyRecipe(r.id);
    assert.equal(applied.job, r.job);
    const plan = M.planJob(r.job, M.pageList([file]).pages, applied.settings);
    assert.ok(plan && plan.sides.length > 0, r.id);
    assert.ok(!plan.warnings.some((w) => w.level === 'fix' && w.code !== 'text-tiny'), r.id + ': ' + plan.warnings.map((w) => w.text).join(' '));
  }
  assert.equal(M.applyRecipe('no-such-recipe'), null);
});

test('the raffle recipe makes 200 numbered tickets in cut-and-stack order', async () => {
  const { file } = await readPdf(SAMPLE.cards);
  const plan = M.planJob('cards', M.pageList([file]).pages, M.applyRecipe('raffle').settings);
  assert.equal(plan.headline, '200 numbered tickets on 25 sheets.');
  assert.ok(plan.decisions.some((d) => d.code === 'cut-stack'));
});

test('a kept recipe is cleaned: name tidied, unknown settings dropped, bad values set back', () => {
  const r = M.cleanOwnRecipe({ job: 'poster', name: '  Our   A1 poster ', settings: { size: 'A1', paper: 'B5', colour: 'red' } });
  assert.equal(r.name, 'Our A1 poster');
  assert.equal(r.settings.size, 'A1');
  assert.equal(r.settings.paper, 'A4');
  assert.equal('colour' in r.settings, false);
  assert.equal(M.cleanOwnRecipe({ job: 'zine', name: 'x' }), null);
  assert.equal(M.cleanOwnRecipe({ job: 'cards', name: '   ' }), null);
  assert.equal(M.cleanOwnRecipe(null), null);
});
