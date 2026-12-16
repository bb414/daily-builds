/* Walking away from the code: what the camera sees at each distance. */
const HOW = [['steady', 'Standing still'], ['shaky', 'Walking past'], ['dim', 'In dim light'], ['side', 'From the side']];
const STEPS = [50, 80, 100, 150, 200, 250, 300, 400, 500, 600, 800, 1000, 1200, 1500, 2000, 2500, 3000, 4000, 5000, 6000, 8000, 10000, 12000, 15000, 20000, 25000, 30000, 40000, 50000, 75000, 100000, 150000, 200000];
let how = 'steady';
let shotRun = 0;

// Six round distances that run from comfortable to hopeless.
function chooseDistances() {
  const p = S.mm / S.code.size;
  const easy = easyDistance(S.mm, S.code.size);
  const limit = metresAt(how) || easy;
  const inRange = STEPS.filter(d => d >= easy * 0.55 && d <= Math.max(limit * 1.75, easy * 2));
  const want = 6;
  if (inRange.length > want) {
    const last = inRange.filter(d => d <= limit * 1.02).length;
    const out = [];
    for (let i = 0; i < want; i++) out.push(inRange[Math.round(i * (inRange.length - 1) / (want - 1))]);
    if (last && !out.includes(inRange[last - 1])) out[Math.max(0, out.findIndex(d => d > limit) - 1)] = inRange[last - 1];
    return Array.from(new Set(out)).sort((a, b) => a - b).map(mm => ({ mm, pixels: PHONE_PIXELS * p / mm }));
  }
  return inRange.map(mm => ({ mm, pixels: PHONE_PIXELS * p / mm }));
}
async function drawShots() {
  const run = ++shotRun;
  const reach = S.reach;
  let steps;
  let shots;
  try {
    if (!(how in reach)) reach[how] = await tester.run('limit', S.print, S.code.text, how);
    if (run !== shotRun || reach !== S.reach) return;
    steps = chooseDistances();
    shots = await tester.run('shots', S.print, S.code.text, how, steps.map(s => s.pixels));
  } catch (e) { if (e !== STOPPED) throw e; return; }
  if (run !== shotRun || reach !== S.reach) return;
  const limit = metresAt(how);
  const words = { steady: 'a steady hand', shaky: 'someone walking past', dim: 'dim light', side: 'a view from the side' }[how];
  const easy = easyFor(S.mm);
  fill($('test-say'), el('b', {}, limit ? 'At ' + sayMm(S.mm) + ' wide it still reads from ' + sayDistance(limit) + ' with ' + words + '.' : 'It does not read at all with ' + words + '.'),
    (easy ? ' Plan for ' + sayDistance(easy) + ', where any phone manages at once.' : '') + ' Each picture below is your code as a camera would see it, blurred and shrunk by the distance, then read by this page.');
  $('test').classList.remove('waiting');
  fill($('ruler'), shots.map((s, i) => {
    const c = el('canvas', { width: s.w, height: s.h, role: 'img', 'aria-label': 'The code as seen from ' + sayDistance(steps[i].mm) });
    const g = c.getContext('2d');
    const im = g.createImageData(s.w, s.h);
    for (let k = 0; k < s.px.length; k++) { im.data[k * 4] = s.px[k]; im.data[k * 4 + 1] = Math.min(255, s.px[k] + 3); im.data[k * 4 + 2] = Math.min(255, s.px[k] + 7); im.data[k * 4 + 3] = 255; }
    g.putImageData(im, 0, 0);
    return el('figure', { class: 'shot' + (s.ok ? '' : ' lost') }, c, el('figcaption', {}, sayDistance(steps[i].mm), el('small', {}, s.ok ? (steps[i].mm <= easy ? 'Reads easily' : 'Reads') : limit ? 'Too far' : 'Not read')));
  }));
}
function startTest() {
  const draw = () => keepFocus($('how'), () => fill($('how'), HOW.map(([k, t]) => el('button', { type: 'button', role: 'radio', 'aria-checked': String(k === how), onclick: () => { how = k; draw(); if (S.reach) { tester.stop(); drawShots(); } } }, t))));
  draw();
  onCode(drawShots);
  onCode(drawWear);
}
