// Tests for reading the sound out of films a slice at a time (MP4, MOV,
// Matroska, WebM), run in Node.js. Test films are made with ffmpeg in a
// temporary folder; those tests are skipped where ffmpeg is not installed.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFileSync } = require('child_process');
const { loadModel } = require('./load_model');

const M = loadModel();
const WAV = path.join(__dirname, '..', 'samples', 'Low.Tide.2026.wav');
const SOUND = M.readWav(new Uint8Array(fs.readFileSync(WAV)));

function hasFfmpeg() { try { execFileSync('ffmpeg', ['-version'], { stdio: 'ignore' }); return true; } catch (e) { return false; } }
const FF = hasFfmpeg();
const DIR = FF ? fs.mkdtempSync(path.join(os.tmpdir(), 'oncue-media-')) : '';
function film(name, args) {
  const out = path.join(DIR, name);
  const video = /\.webm$/.test(name) ? ['-c:v', 'libvpx', '-deadline', 'realtime'] : ['-c:v', 'libx264', '-preset', 'ultrafast'];
  execFileSync('ffmpeg', ['-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=black:s=64x36:r=12', '-i', WAV, '-shortest'].concat(video, args, [out]));
  return new Uint8Array(fs.readFileSync(out));
}
const reader = b => async (o, n) => b.subarray(o, o + n);

test('the speech meter fed in pieces matches the whole-file speech finder exactly', () => {
  const whole = M.speechActivity(SOUND.samples, 8000);
  const meter = M.createSpeechMeter(8000);
  for (let i = 0; i < SOUND.samples.length; i += 12345) meter.push(SOUND.samples.subarray(i, i + 12345));
  const pieces = meter.result();
  assert.deepEqual(Array.from(pieces.frames), Array.from(whole.frames));
  assert.equal(pieces.floor, whole.floor);
  assert.equal(pieces.level, whole.level);
});

test('the downsampler fed in pieces matches downsampleTo8k exactly', () => {
  for (const rate of [44100, 48000, 22050, 32000]) {
    const x = new Float64Array(rate * 2).map((_, i) => Math.sin(i * 0.013) + ((i * 7919) % 13) / 100);
    const whole = M.downsampleTo8k(x, rate);
    const push = M.createDownsampler(rate), parts = [];
    for (let i = 0; i < x.length; i += 997) parts.push(...push(x.subarray(i, i + 997)));
    assert.equal(parts.length, whole.length, 'length at ' + rate);
    parts.forEach((v, i) => assert.equal(v, whole[i]));
  }
});

test('Matroska lacing: none, Xiph, EBML and fixed', () => {
  // track 1, timecode 0, then the frames
  const frames = [[1, 2, 3], [4, 5], [6, 7, 8, 9]];
  const body = frames.flat();
  const none = M.blockFrames(new Uint8Array([0x81, 0, 0, 0x00, 1, 2, 3]), 0, 7);
  assert.deepEqual(none.frames.map(f => Array.from(f)), [[1, 2, 3]]);
  const xiph = new Uint8Array([0x81, 0, 5, 0x02, 2, 3, 2].concat(body));
  assert.deepEqual(M.blockFrames(xiph, 0, xiph.length).frames.map(f => Array.from(f)), frames);
  assert.equal(M.blockFrames(xiph, 0, xiph.length).timecode, 5);
  const ebml = new Uint8Array([0x81, 0xFF, 0xFE, 0x06, 2, 0x83, 0xBE].concat(body));
  const e = M.blockFrames(ebml, 0, ebml.length);
  assert.equal(e.timecode, -2);
  assert.deepEqual(e.frames.map(f => Array.from(f)), frames);
  const fixed = new Uint8Array([0x81, 0, 0, 0x04, 2, 1, 2, 3, 4, 5, 6]);
  assert.deepEqual(M.blockFrames(fixed, 0, fixed.length).frames.map(f => Array.from(f)), [[1, 2], [3, 4], [5, 6]]);
});

test('raw PCM from camera files becomes mono samples', () => {
  const le16 = new Uint8Array([0x00, 0x40, 0x00, 0xC0]);
  assert.deepEqual(Array.from(M.pcmToMono(le16, 16, 2, false, false)), [0]);
  assert.deepEqual(Array.from(M.pcmToMono(new Uint8Array([0x40, 0x00]), 16, 1, false, true)), [0.5]);
  assert.deepEqual(Array.from(M.pcmToMono(new Uint8Array([0x00, 0x00, 0x40]), 24, 1, false, false)), [0.5]);
  assert.deepEqual(Array.from(M.pcmToMono(new Uint8Array([192]), 8, 1, false, false, true)), [0.5]);
});

test('containers are recognised from their first bytes', () => {
  assert.equal(M.sniffContainer(new Uint8Array([0, 0, 0, 24, 0x66, 0x74, 0x79, 0x70])), 'mp4');
  assert.equal(M.sniffContainer(new Uint8Array([0x1A, 0x45, 0xDF, 0xA3, 0, 0, 0, 0])), 'mkv');
  assert.equal(M.sniffContainer(new Uint8Array([0x52, 0x49, 0x46, 0x46, 0, 0, 0, 0])), '');
});

test('MP4 and MOV: the sound track is indexed with its codec and times', { skip: !FF && 'ffmpeg is not installed' }, async () => {
  const aac = film('aac.mp4', ['-c:a', 'aac', '-b:a', '32k']);
  const a = await M.mp4Audio(reader(aac), aac.length);
  assert.equal(a.ok, true);
  assert.equal(a.codec, 'mp4a.40.2');
  assert.ok(a.description && a.description.length >= 2);
  assert.ok(Math.abs(a.durationMs - 189400) < 200, 'duration ' + a.durationMs);
  assert.ok(a.samples[0].ts < 0, 'encoder priming is skipped by the edit list');
  const frag = film('frag.mp4', ['-c:a', 'aac', '-movflags', 'frag_keyframe+empty_moov']);
  const f = await M.mp4Audio(reader(frag), frag.length);
  assert.equal(f.fragmented, true);
  assert.equal(f.samples.length, a.samples.length);
  const pcm = film('pcm.mov', ['-c:a', 'pcm_s16le']);
  const p = await M.mp4Audio(reader(pcm), pcm.length);
  assert.equal(p.codec, 'pcm');
  assert.deepEqual(p.pcm, { bits: 16, float: false, big: false, unsigned: false });
  // read the PCM straight back and it is the sample sound
  const first = p.samples[0], bytes = pcm.subarray(first.offset, first.offset + 200);
  const mono = M.pcmToMono(bytes, 16, 1, false, false);
  for (let i = 0; i < 100; i++) assert.equal(mono[i], SOUND.samples[i]);
  assert.equal(p.samples[8000].ts, 1000);
  // a recording cut short part way still gives the sound up to the cut
  const halfLen = frag.length >> 1, cut = await M.mp4Audio(reader(frag.subarray(0, halfLen)), halfLen);
  assert.equal(cut.ok, true);
  assert.ok(cut.samples.length < f.samples.length && cut.samples.length > f.samples.length / 4);
  const broken = aac.subarray(0, 2000);
  const b = await M.mp4Audio(reader(broken), broken.length);
  assert.equal(b.ok, false);
});

test('Matroska and WebM: frames come out in order, unusual sound is named', { skip: !FF && 'ffmpeg is not installed' }, async () => {
  for (const [name, args, codec] of [['opus.webm', ['-c:a', 'libopus', '-b:a', '24k'], 'opus'], ['vorbis.mkv', ['-c:a', 'libvorbis'], 'vorbis'], ['aac.mkv', ['-c:a', 'aac'], 'mp4a.40.2']]) {
    const bytes = film(name, args);
    let n = 0, last = -1, ordered = true;
    const info = await M.mkvAudio(reader(bytes), bytes.length, (fr, ms) => { n++; if (ms < last) ordered = false; last = ms; });
    assert.equal(info.ok, true, name);
    assert.equal(info.codec, codec, name);
    assert.ok(n > 100 && ordered, name);
    assert.ok(Math.abs(info.durationMs - 189400) < 300, name + ' duration ' + info.durationMs);
  }
  const ac3 = film('ac3.mkv', ['-c:a', 'ac3']);
  const info = await M.mkvAudio(reader(ac3), ac3.length, () => assert.fail('no frames should be read'));
  assert.equal(info.codec, '');
  assert.equal(info.codecName, 'Dolby Digital (AC-3)');
  const half = ac3.subarray(0, Math.floor(ac3.length / 2));
  const vorb = film('cut.mkv', ['-c:a', 'libvorbis']);
  const short = await M.mkvAudio(reader(vorb.subarray(0, vorb.length >> 1)), vorb.length >> 1, () => {});
  assert.equal(short.ok, true);
  assert.ok(short.durationMs < 120000);
  assert.equal((await M.mkvAudio(reader(half.subarray(0, 3)), 3, () => {})).ok, false);
});

test.after(() => { if (DIR) fs.rmSync(DIR, { recursive: true, force: true }); });
