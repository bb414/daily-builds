"""The sample film, "Low Tide", invented for this tool.

Its dialogue is written below; the sound is generated from it: syllables of
made-up speech at the moments each line is said, over sea noise, a door and a
little music. The same seed always gives the same files.
"""

import math
from array import array

from .compat import ceil, floor, rnd
from .core import clamp, fmt_time, plain, rng
from .sync import SQRT1_2, biquad, fps_ratio
from .writers import write_srt

SAMPLE_LINES = [
    ['M', 'We\u2019re closed.', 'M\u00e1me zav\u0159eno.'],
    ['T', 'The sign says the last ferry goes at ten.', 'Na ceduli stoj\u00ed, \u017ee posledn\u00ed trajekt jede v deset.'],
    ['M', 'The sign is very optimistic.', 'Ta cedule je hodn\u011b optimistick\u00e1.'],
    ['T', 'So it\u2019s gone?', 'Tak\u017ee u\u017e odjel?'],
    ['M', 'Twenty minutes ago.\nThe tide was going out.', 'P\u0159ed dvaceti minutami.\nOdliv za\u010d\u00ednal.'],
    ['T', 'Does the tide decide when the ferry leaves?', 'To odliv rozhoduje, kdy trajekt jede?'],
    ['M', 'The tide decides most things round here.', 'Odliv tady rozhoduje skoro o v\u0161em.'],
    ['H', '[GULLS CRYING]', '[K\u0158IK RACKŮ]'],
    ['T', 'I have a meeting on the island at eight tomorrow morning.', 'Z\u00edtra v osm r\u00e1no m\u00e1m sch\u016fzku na ostrov\u011b.'],
    ['M', 'Then you\u2019ll want the six o\u2019clock.', 'Tak to budete cht\u00edt ten v \u0161est.'],
    ['T', 'Is there somewhere to stay?', 'Je tu n\u011bkde, kde se d\u00e1 p\u0159espat?'],
    ['M', 'There\u2019s the Anchor.', 'Je tu hospoda U Kotvy.'],
    ['T', 'Is it nice?', 'Je to tam hezk\u00e9?'],
    ['M', 'It\u2019s there.', 'Je to tam.'],
    ['R', '<i>Coastguard to all vessels,\nfog expected after midnight.</i>', '<i>Pob\u0159e\u017en\u00ed str\u00e1\u017e v\u0161em lod\u00edm,\npo p\u016flnoci se \u010dek\u00e1 mlha.</i>'],
    ['T', 'Fog as well.', 'Je\u0161t\u011b mlha.'],
    ['M', 'Fog as well. You\u2019ve picked a good night.', 'Je\u0161t\u011b mlha. Vybral jste si hezkou noc.'],
    ['T', 'l\u2019m starting to think the night picked me.', 'Za\u010d\u00edn\u00e1m si myslet, \u017ee si ta noc vybrala m\u011b.'],
    ['M', 'Tea?', '\u010caj?'],
    ['T', 'Please.', 'Pros\u00edm.'],
    ['H', '[KETTLE BOILING]', '[VA\u0158\u00cd SE KONVICE]'],
    ['M', 'Milk is from yesterday.\nIt was fine yesterday.', 'Ml\u00e9ko je ze v\u010derej\u0161ka.\nV\u010dera bylo v po\u0159\u00e1dku.'],
    ['T', 'That\u2019s all any of us can say.', 'To se d\u00e1 \u0159\u00edct o ka\u017ed\u00e9m z n\u00e1s.'],
    ['M', 'What\u2019s the meeting?', 'O jakou sch\u016fzku jde?'],
    ['T', 'The council want to close this office and sell tickets on an app instead, and I\u2019m the one who has to tell them whether it would work.', 'Rada chce tuhle kancel\u00e1\u0159 zav\u0159\u00edt a prod\u00e1vat l\u00edstky p\u0159es aplikaci, a j\u00e1 jim m\u00e1m \u0159\u00edct, jestli by to fungovalo.'],
    ['M', 'And would it?', 'A fungovalo by to?'],
    ['T', 'The app wouldn\u2019t have told me the sign was optimistic.', 'Aplikace by mi ne\u0159ekla, \u017ee ta cedule je optimistick\u00e1.'],
    ['M', 'No.', 'To ne.'],
    ['T', 'Or made the tea.', 'Ani neud\u011blala \u010daj.'],
    ['M', 'The tea\u2019s not very good.', 'Ten \u010daj nen\u00ed moc dobr\u00fd.'],
    ['T', 'It\u2019s the best tea\non this side of the water.', 'Je to nejlep\u0161\u00ed \u010daj\nna tomhle b\u0159ehu.'],
    ['M', 'It\u2019s the only tea on this side of the water.', 'Je to jedin\u00fd \u010daj na tomhle b\u0159ehu.'],
    ['H', '[DOOR SLAMS]', '[BOUCHNUT\u00cd DVE\u0158\u00cd]'],
    ['T', 'Was that the wind?', 'To byl v\u00edtr?'],
    ['M', 'That was Frank.\nHe wiII want his keys.', 'To byl Franta.\nBude cht\u00edt kl\u00ed\u010de.'],
    ['T', 'Who\u2019s Frank?', 'Kdo je Franta?'],
    ['M', 'Frank drives the ferry.', 'Franta \u0159\u00edd\u00ed trajekt.'],
    ['T', 'The ferry that left twenty minutes ago?', 'Ten trajekt, co odjel p\u0159ed dvaceti minutami?'],
    ['M', 'He forgot something.', 'N\u011bco zapomn\u011bl.'],
    ['T', 'His keys.', 'Kl\u00ed\u010de.'],
    ['M', 'And his ferry.\nIt\u2019s still tied up\nat the end of the pier.', 'A sv\u016fj trajekt.\nPo\u0159\u00e1d je uv\u00e1zan\u00fd\nna konci molu.'],
    ['T', 'So the sign was right.', 'Tak\u017ee ta cedule m\u011bla pravdu.'],
    ['M', 'Don\u2019t tell it. It\u2019ll get ideas.', 'Ne\u0159\u00edkejte j\u00ed to. Je\u0161t\u011b by zpychla.'],
    ['T', 'One ticket, then.', 'Tak jeden l\u00edstek.'],
    ['M', 'Single or return?', 'Jednosm\u011brn\u00fd, nebo zp\u00e1te\u010dn\u00ed?'],
    ['T', 'Return.\nI\u2019ll be back for the tea.', 'Zp\u00e1te\u010dn\u00ed.\nVr\u00e1t\u00edm se na ten \u010daj.']
]


def sample_timeline(seed=None):
    """The true moment each line is said, in milliseconds of the film."""
    r, t, out = rng(seed or 7), 5400, []
    for i, (who, en, cs) in enumerate(SAMPLE_LINES):
        chars = len(plain(en).replace('\n', ' '))
        dur = 2600 if who == 'H' else clamp(rnd(chars / 13.5 * 1000 + 450), 1100, 6500)
        if i == 21:
            t += 11000
        out.append({'who': who, 'start': t, 'end': t + dur, 'en': en, 'cs': cs})
        t += dur + 350 + rnd(r() * (400 if who == 'H' else 1500))
    return {'lines': out, 'durationMs': t + 6000}


def _cue(start, end, text):
    return {'start': start, 'end': end, 'text': text, 'speaker': '', 'pos': '', 'style': ''}


def sample_english_cues(seed=None):
    """The English file as it would arrive: 2.4 s late, with the usual faults
    of a file passed around the internet."""
    tl, late = sample_timeline(seed), 2400
    cues = [_cue(line['start'] + late, line['end'] + late, line['en']) for line in tl['lines']]
    cues[24]['end'] = cues[24]['start'] + 3100
    cues[27]['end'] = cues[28]['start'] + 300
    cues[19]['end'] = cues[20]['start'] - 40
    cues[3]['end'] = cues[3]['start'] + 520
    last = tl['lines'][-1]['end'] + late
    cues.append(_cue(last + 1800, last + 5800, 'Subtitles synced by Nightjar\nwww.example-subs.invalid'))
    return cues


def sample_czech_cues(seed=None):
    """The Czech file: made for the 25 frames-a-second television release, so
    it runs fast against this copy and drifts further out line by line."""
    tl, k, shift = sample_timeline(seed), 1 / fps_ratio(25, 23.976), 1200
    cues = [_cue(rnd(line['start'] * k) + shift, rnd(line['end'] * k) + shift, line['cs']) for line in tl['lines']]
    end = cues[-1]['end']
    cues.append(_cue(end + 2000, end + 6000, 'P\u0159eklad a \u010dasov\u00e1n\u00ed: Kuba\nwww.example-titulky.invalid'))
    return cues


def messy_srt(cues):
    """An SRT written the messy way some sites still serve them: Windows line
    ends, a few numbers missing, full stops in the times."""
    parts = []
    for i, c in enumerate(cues):
        num = '' if i % 9 == 4 else str(i + 1) + '\r\n'
        t = fmt_time(c['start'], 'srt') + ' --> ' + fmt_time(c['end'], 'srt')
        if i % 7 == 3:
            t = t.replace(',', '.')
        parts.append(num + t + '\r\n' + c['text'].replace('\n', '\r\n'))
    return '\r\n\r\n'.join(parts) + '\r\n'


# Made-up speech: a voice-like buzz through two vowel resonances, in
# syllables, with a puff of noise for consonants. In no language at all.
VOWELS = [[800, 1200], [500, 1800], [320, 2200], [500, 900], [350, 800], [650, 1500]]


def sample_audio(seed=None, sample_rate=None):
    """The sample's sound as 16-bit samples."""
    sample_rate = sample_rate or 8000
    tl = sample_timeline(seed)
    r = rng((seed or 7) * 7919 + 13)
    n = ceil(tl['durationMs'] / 1000 * sample_rate)
    x = [0.0] * n
    # the sea: low rumble that swells and falls
    k0, k1, k2, k3, k4 = biquad('lowpass', 180, sample_rate, SQRT1_2)
    z1 = z2 = w1 = w2 = 0
    for i in range(n):
        nz = r() * 2 - 1
        y = k0 * nz + k1 * z1 + k2 * z2 - k3 * w1 - k4 * w2
        z2, z1, w2, w1 = z1, nz, w1, y
        swell = 0.55 + 0.45 * math.sin(2 * math.pi * i / sample_rate / 7.3)
        x[i] = y * 0.09 * swell + (r() * 2 - 1) * 0.0025

    def add_tone(t0, dur, freqs, amp):
        s0, length = floor(t0 / 1000 * sample_rate), floor(dur / 1000 * sample_rate)
        for k in range(max(0, min(length, n - s0))):
            env = min(1, k / (sample_rate * 1.5), (length - k) / (sample_rate * 2))
            v = 0
            for f in freqs:
                v += math.sin(2 * math.pi * f * k / sample_rate)
            x[s0 + k] += amp * env * v / len(freqs)

    def add_noise(t0, dur, amp, hp):
        s0, length = floor(t0 / 1000 * sample_rate), floor(dur / 1000 * sample_rate)
        h0, h1, h2, h3, h4 = biquad('highpass', hp, sample_rate, SQRT1_2)
        a1 = a2 = b1 = b2 = 0
        for k in range(max(0, min(length, n - s0))):
            nz = r() * 2 - 1
            y = h0 * nz + h1 * a1 + h2 * a2 - h3 * b1 - h4 * b2
            a2, a1, b2, b1 = a1, nz, b1, y
            x[s0 + k] += amp * y * math.exp(-k / (sample_rate * dur / 4000))

    lines = tl['lines']
    add_tone(lines[21]['start'] - 10500, 9000, [196, 247, 294], 0.05)
    for line in lines:
        if line['who'] == 'H':
            if 'DOOR' in line['en']:
                add_noise(line['start'] + 300, 400, 0.5, 120)
            continue
        f0 = 205 if line['who'] == 'M' else (118 if line['who'] == 'T' else 150)
        radio = line['who'] == 'R'
        t = line['start'] + 120 + rnd(r() * 120)
        stop = line['end'] - 250 - rnd(r() * 350)
        if stop - t < 400:
            stop = t + 400
        syl = 0
        while t < stop:
            sd = 90 + rnd(r() * 130)
            v = VOWELS[floor(r() * len(VOWELS))]
            if t + sd > stop:
                sd = max(60, stop - t)
            pitch = f0 * (1.12 - 0.22 * (t - line['start']) / max(1, line['end'] - line['start'])) * (0.97 + r() * 0.06)
            voice(x, sample_rate, t, sd, pitch, v, 0.16 if radio else 0.24, r() < 0.5, r)
            syl += 1
            t += sd + 20 + rnd(r() * 40)
            if syl % (2 + floor(r() * 3)) == 0:
                t += 70 + rnd(r() * 90)
    peak = 0
    for v in x:
        peak = max(peak, abs(v))
    g = 0.7 / peak if peak > 0 else 1
    pcm = array('h', (clamp(rnd(v * g * 32767), -32768, 32767) for v in x))
    return {'pcm': pcm, 'sampleRate': sample_rate, 'durationMs': tl['durationMs']}


def voice(x, fs, t0, dur, f0, vowel, amp, consonant, r):
    """One syllable of made-up speech added into x."""
    s0, length, phase = floor(t0 / 1000 * fs), floor(dur / 1000 * fs), 0
    p0, p1, p2, p3, p4 = biquad('bandpass', vowel[0], fs, 5)
    q0, q1, q2, q3, q4 = biquad('bandpass', min(vowel[1], fs * 0.45), fs, 7)
    a0 = a1 = a2 = a3 = b0 = b1 = b2 = b3 = 0
    att, rel = floor(0.015 * fs), floor(0.04 * fs)
    for k in range(max(0, min(length, len(x) - s0))):
        phase += f0 / fs
        if phase >= 1:
            phase -= 1
        src = 2 * phase - 1
        y1 = p0 * src + p1 * a0 + p2 * a1 - p3 * a2 - p4 * a3
        a1, a0, a3, a2 = a0, src, a2, y1
        y2 = q0 * src + q1 * b0 + q2 * b1 - q3 * b2 - q4 * b3
        b1, b0, b3, b2 = b0, src, b2, y2
        env = min(1, k / att, (length - k) / rel)
        x[s0 + k] += amp * env * (y1 + 0.6 * y2)
    if consonant:
        cl = floor((0.025 + r() * 0.025) * fs)
        h0, h1, h2, h3, h4 = biquad('highpass', 2200, fs, SQRT1_2)
        c1 = c2 = d1 = d2 = 0
        for j in range(max(0, min(cl, len(x) - s0))):
            nz = r() * 2 - 1
            y = h0 * nz + h1 * c1 + h2 * c2 - h3 * d1 - h4 * d2
            c2, c1, d2, d1 = c1, nz, d1, y
            x[s0 + j] += amp * 0.5 * y * (1 - j / cl)


def sample_cut_cues(seed=None):
    """Subtitles made for the director's cut, which has a longer pause before
    the kettle scene: right for the first 21 lines, then 9.6 s late."""
    out = []
    for i, line in enumerate(sample_timeline(seed)['lines']):
        d = 1000 if i < 21 else 10600
        out.append({'start': line['start'] + d, 'end': line['end'] + d, 'text': line['en'], 'speaker': '', 'pos': '', 'style': ''})
    return out


def sample_files(seed=None):
    """The sample files as the app offers them."""
    en, cs = sample_english_cues(seed), sample_czech_cues(seed)
    return {
        'english': {'name': 'Low.Tide.2026.en.srt', 'text': write_srt(en, {})},
        'czech': {'name': 'Low.Tide.2026.cs.srt', 'text': messy_srt(cs), 'encoding': 'windows-1250'},
        'cut': {'name': 'Low.Tide.2026.directors-cut.en.srt', 'text': write_srt(sample_cut_cues(seed), {})},
        'sound': {'name': 'Low.Tide.2026.wav'},
    }
