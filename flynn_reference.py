"""Offline reference traits. Detailed note sequences and media URLs are never read."""
import math
import re
from functools import lru_cache
from pathlib import Path

_KEYS = "C C# D D# E F F# G G# A A# B".split()
_NATURAL = dict(zip("CDEFGAB", (0, 2, 4, 5, 7, 9, 11)))
_TIMBRES = {
    "Piano": r"pianos?|grand piano",
    "Keys": r"keys|keyboard|rhodes|organ|wurlitzer",
    "Guitar": r"guitars?|gtr|ukulele",
    "Strings": r"strings?|violin|cello|orchestra[l]?",
    "Pad": r"pads?|ambient|atmosphere",
    "Pluck": r"plucks?|pizzicato|harp",
    "Bell": r"bells?|chimes?|music ?box|glockenspiel|celesta",
    "Lead": r"leads?|synth|flute|brass|sax(?:ophone)?",
    "Drums": r"drums?|kick|percussion|snare|hi[- ]?hats?|claps?",
    "808": r"808s?",
    "Bass": r"bass(?:line)?|sub[- ]?bass|sub",
}
_RATE, _N = 8192, 4096


def parse_label(text):
    """Extract explicit tags. A track name or URL alone need not imply any traits."""
    s = re.sub(r"https?://\S+", " ", str(text or ""), flags=re.I)
    s = s.replace("_", " ").replace("♯", "#").replace("♭", "b")
    bpm = key = mode = None
    tempo = re.search(r"\b(?:bpm|tempo)\s*[:=-]?\s*(\d{2,3}(?:\.\d+)?)\b|"
                      r"\b(\d{2,3}(?:\.\d+)?)[ -]*bpm\b", s, re.I)
    if tempo:
        number = round(float(tempo[1] or tempo[2]))
        if 30 <= number <= 300:
            bpm = number
    note = r"([A-G])([b#]?)"
    key_match = re.search(r"\b" + note + r"[ -]*(major|minor|maj|min|m)\b", s, re.I)
    if key_match and key_match[0] in ("am", "AM") and not bpm and not re.search(r"\bkey\b", s, re.I):
        key_match = None
    if key_match:
        word = key_match[3]
        mode = "major" if word == "M" or word.lower().startswith("maj") else "minor"
    else:
        key_match = re.search(r"\bkey\s*(?:of|[:=])?\s*\b" + note + r"(?![\w#])", s, re.I)
    if not key_match and bpm:
        key_match = re.search(r"\b([A-G])([b#])(?![\w#])", s)
    if key_match:
        pitch = _NATURAL[key_match[1].upper()] + {"b": -1, "#": 1, "": 0}[key_match[2].lower()]
        key = _KEYS[pitch % 12]
    names = [name for name, pattern in _TIMBRES.items()
             if re.search(r"\b(?:" + pattern + r")\b", s, re.I)]
    any_tag = bpm or key or names
    return dict(key=key, mode=mode, bpm=bpm, instruments=names,
                notes="Read from the label. Check the instrument tags." if any_tag else
                "No musical tags found. Attach a local WAV or enter the traits manually.")


def _rhythm(samples):
    # 128 Hz onsets from broadband and high-frequency energy. Separate transients
    # from sustained sounds before correlating so held notes do not imply a beat.
    bands = [[], []]
    previous = 0.0
    for offset in range(0, len(samples) - 63, 64):
        power = edge = 0.0
        for x in samples[offset:offset + 64]:
            power += x * x
            d = x - previous
            edge += d * d
            previous = x
        bands[0].append(math.sqrt(power))
        bands[1].append(math.sqrt(edge))
    pulse = [0.0] * len(bands[0])
    for raw in bands:
        band = [a + b + c + d for a,b,c,d in zip(raw, raw[1:], raw[2:], raw[3:])]
        peak = max(band, default=0)
        if peak < 1e-6:
            continue
        last = 0.0
        for i, value in enumerate(band):
            pulse[i+3] += max(0, value - last * 1.08 - peak * 0.018) / peak
            last = max(value, last * 0.91)
    if len(pulse) < 3 * 128 or max(pulse) < 0.08:
        return None, False
    hits = [i for i, x in enumerate(pulse) if x > 0.14 and bands[1][i] > bands[0][i] * 0.5]
    drums = sum(y - x > 5 for x, y in zip(hits, hits[1:])) >= 4
    y = [a + 2*b + c for a, b, c in zip(pulse, pulse[1:], pulse[2:])]
    cutoff = max(y) * .18
    if sum(1 for x in y if x > cutoff) < 8:
        return None, drums
    energy = sum(x*x for x in y)
    floor = sum(y) ** 2 / len(y) / energy
    corr = [0.0] * 516
    for lag in range(35, min(len(y) // 2, len(corr))):
        value = sum(a*b for a, b in zip(y, y[lag:])) / energy
        corr[lag] = max(0, value - floor * (1 - lag / len(y)))

    def score(bpm):
        period = 60 * 128 / bpm
        total = 0.0
        for mult, weight in ((1, 1.0), (2, .55), (3, .35), (4, .22)):
            pos = mult * period
            i = int(pos)
            if i + 1 < len(corr):
                total += weight * (corr[i] + (corr[i+1] - corr[i]) * (pos - i))
        return total

    scores = [(score(b), b) for b in range(50, 211)]
    strength, best = max(scores)
    if strength < .21:
        return None, drums
    # On even pulses, an exact 2x lag may score slightly higher at this sample rate.
    for factor in (4, 3, 2):
        if best * factor <= 210:
            faster = max((s, b) for s, b in scores if abs(b - best*factor) <= 1)
            if faster[0] >= strength * .85:
                best = faster[1]
                break
    return best, drums


@lru_cache(maxsize=1)
def _fft_plan():
    bits = _N.bit_length() - 1
    reverse = [int(format(i, f"0{bits}b")[::-1], 2) for i in range(_N)]
    window = [.5 - .5 * math.cos(math.tau * i / (_N - 1)) for i in reverse]
    roots = [complex(math.cos(math.tau*i/_N), -math.sin(math.tau*i/_N))
             for i in range(_N // 2)]
    return list(zip(reverse, window)), [roots[::_N >> p] for p in range(1, bits+1)]


def _spectrum(signal, offset):
    positions, stages = _fft_plan()
    z = [signal[offset + i] * w for i, w in positions]
    for stage in stages:
        step = len(stage)
        for start in range(0, _N, step*2):
            i = start
            for rotation in stage:
                a, b = z[i], rotation * z[i + step]
                z[i], z[i + step] = a + b, a - b
                i += 1
    return [abs(x) for x in z[:900]]


def _tonality(samples):
    if len(samples) < _N:
        return None, None, False
    chroma = [0.] * 12
    frames = min(60, 1 + (len(samples)-_N)//(_N//2))
    bass_frames = tonal_frames = 0
    for f in range(frames):
        mag = _spectrum(samples, (len(samples)-_N)*f//max(1, frames-1))
        total = sum(v*v for v in mag[20:])
        if total < .0001:
            continue
        peaks = [(mag[i], i) for i in range(21, len(mag)-1)
                 if mag[i-1] < mag[i] >= mag[i+1]]
        peaks.sort(reverse=True)
        if not peaks or peaks[0][0] ** 2 < total*.024:
            continue
        tonal_frames += 1
        bass_frames += any(i < 63 and amp*amp > total*.075 for amp, i in peaks[:6])
        for amp, i in peaks[:10]:
            if amp < .14*peaks[0][0]:
                break
            # Quadratic peak interpolation and a soft semitone boundary.
            shift = .5 * (mag[i-1]-mag[i+1]) / (mag[i-1]-2*amp+mag[i+1])
            midi = 69 + 12*math.log2((i+shift) * _RATE / _N / 440)
            chroma[round(midi) % 12] += amp ** .72 * (1-abs(midi-round(midi)))
    bass = bass_frames >= max(2, frames * .18)
    if tonal_frames < frames*.15 or sum(v >= max(chroma)*.14 for v in chroma) < 3:
        return None, None, bass
    avg = sum(chroma)/12
    norm = math.sqrt(sum((x-avg)**2 for x in chroma))
    if norm <= .01 * avg:
        return None, None, bass
    profiles = {
        "major": (6.35,2.23,3.48,2.33,4.38,4.09,2.52,5.19,2.39,3.66,2.29,2.88),
        "minor": (6.33,2.68,3.52,5.38,2.60,3.53,2.54,4.75,3.98,2.69,3.34,3.17),
    }
    scores = []
    for mode, template in profiles.items():
        profile = [x-sum(template)/12 for x in template]
        scale = norm * math.sqrt(sum(v*v for v in profile))
        for root in range(12):
            score = sum(p * (chroma[(root+i)%12]-avg) for i,p in enumerate(profile))/scale
            scores.append((score, root, mode))
    scores.sort(reverse=True)
    best, root, mode = scores[0]
    if best < .42 or best - scores[1][0] < .025:
        return None, None, bass
    return _KEYS[root], mode, bass


def analyze_wav(path):
    """Analyze up to 40 seconds locally. Use a worker thread in GUI applications."""
    from flynn_samples import read_sample
    if re.match(r"^[a-z]+://", str(path), re.I):
        raise ValueError("Choose a local WAV file.")
    path = Path(path)
    try:
        samples = read_sample(path, _RATE, max_seconds=40.0)
    except (OSError, ValueError) as exc:
        raise ValueError(f"Could not read WAV. {exc}") from exc
    if not samples or max(map(abs, samples)) < 1e-6:
        raise ValueError("No audible signal in the first 40 seconds.")
    result = parse_label(path.stem)
    bpm, drums = _rhythm(samples)
    key, mode, bass = _tonality(samples)
    if not result['key']:
        result.update(key=key, mode=mode)
    if not result['bpm']:
        result['bpm'] = bpm
    if not result['instruments']:
        result['instruments'] = [name for name, found in (('Bass', bass), ('Drums', drums)) if found]
    result['notes'] = ("Filename tags take priority. Audio estimates use up to 40 seconds. "
                       "Check key and half/double tempo. Bass and drum hints are approximate.")
    return result
