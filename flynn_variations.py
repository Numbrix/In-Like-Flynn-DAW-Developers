"""Four-bar, per-part MIDI variations for Flynn Studio AI. No audio or UI state."""
import random
from collections import Counter

import flynn_core as core

_BAR = core.BAR
_STEP = _BAR // 16
_END = 4 * _BAR
_MELODY, _CHORDS, _DRUMS, _BASS = core.PARTS
_DANCE = {"House", "EDM"}
_HEAVY = {"Rock", "Metal", "Country"}
_SPACE = {"Ambient", "Cinematic"}


def _scale(key, scale):
    root = core.KEYS.index(key) if isinstance(key, str) else int(key)
    return tuple((root + degree) % 12 for degree in scale)


def _triad(pcs, degree):
    return tuple(pcs[(degree + i) % len(pcs)] for i in (0, 2, 4))


def _between(notes, begin, end):
    return [n for n in notes if n.start < end and n.start + n.duration > begin]


def _infer(loops, pcs, begin, end, previous):
    # Score chord membership by time held. Use bass to disambiguate inversions
    # and partial voicings, but don't let an octave run outweigh a full chord.
    chords = _between(loops.get(_CHORDS, ()), begin, end)
    bass = _between(loops.get(_BASS, ()), begin, end)
    melody = _between(loops.get(_MELODY, ()), begin, end) if not (chords or bass) else []

    def weights(notes):
        totals = Counter()
        for n in notes:
            if n.pitch % 12 in pcs:
                totals[n.pitch % 12] += min(end, n.start + n.duration) - max(begin, n.start)
        return totals

    ch, low = weights(chords or melody), weights(bass)
    if not ch and not low:
        return previous
    norm = max(ch.values(), default=1)
    bass_norm = max(low.values(), default=1)

    def score(d):
        triad = _triad(pcs, d)
        match = sum(ch[x] / norm for x in triad)
        return (match + .2 * ch[triad[0]] / norm + .7 * low[triad[0]] / bass_norm,
                d == previous)

    return max(range(len(pcs)), key=score)


def progression(loops, key, style=None, idea=None, scale=core.SCALE):
    """Return four zero-based diatonic roots. Recover the original idea's RNG exactly."""
    if style is not None and idea is not None:
        resolved = core.resolved_style(style, idea)
        rng = random.Random(f"Flynn idea v08/{resolved}/{idea}")
        roots = rng.choice(core.GENRE_RECIPES[resolved][0])
        return tuple(d % len(scale) for d in roots)
    pcs = _scale(key, scale)
    result = []
    for bar in range(4):
        result.append(_infer(loops, pcs, bar * _BAR, (bar + 1) * _BAR,
                             result[-1] if result else 0))
    return tuple(result)


def _harmony(loops, key, style, idea, scale):
    pcs = _scale(key, scale)
    roots = progression(loops, key, style, idea, scale)
    for bar, d in enumerate(roots):
        start = bar * _BAR
        end = start + _BAR
        if style is not None and idea is not None:
            yield start, end, _triad(pcs, d)
            continue
        # Keep changes within imported bars when vertical chords identify them.
        groups = {}
        for n in sorted(_between(loops.get(_CHORDS, ()), start, end)):
            if n.pitch % 12 in pcs:
                tick = max(start, n.start)
                prev = next(reversed(groups), tick)
                groups.setdefault(prev if tick - prev < _STEP // 2 else tick, set()).add(n.pitch % 12)
        changes = []
        for tick, chord in groups.items():
            if len(chord) >= 3 and (not changes or changes[-1][1] != chord):
                changes.append((tick if changes else start, chord))
        if not changes:
            yield start, end, _triad(pcs, d)
            continue
        for i, (tick, chord) in enumerate(changes):
            until = changes[i + 1][0] if i + 1 < len(changes) else end
            root = pcs[_infer(loops, pcs, tick, until, d)]
            yield tick, until, (root,) + tuple(sorted(chord - {root}))


def _note(start, pitch, length, velocity):
    return core.Note(start, pitch, max(1, min(_BAR - start % _BAR, _END - start, int(length))),
                     max(1, min(127, velocity)))


def _pulse(start, end, steps):
    # Local sixteenth positions, scaled for imported half-bar chords.
    ticks = sorted({start + s * (end - start) // 16 for s in steps})
    return zip(ticks, ticks[1:] + [end])


def _voicing(chord, center, previous, rng):
    voices = sorted(48 + pc for pc in chord)
    choices = []
    for _ in chord:
        for shift in (-12, 0, 12):
            v = [p + shift for p in voices]
            if v[0] < 43 or v[-1] > 80:
                continue
            motion = sum(abs(x - y) for x, y in zip(v, previous))
            cost = abs(sum(v) / len(v) - center) + .45 * motion + rng.random() * 4
            choices.append((cost, v))
        voices = voices[1:] + [voices[0] + 12]
    return min(choices)[1] if choices else sorted(48 + pc for pc in chord)


def _pitched(lane, harmony, pcs, genre, rng, loops):
    # Repeat an identifiable two-bar motif, with a different answer at the end.
    sparse = genre in _SPACE
    chords = [(0,), (0, 10), (0, 6, 12), (0, 3, 8, 14), (0, 6, 10, 14)]
    leads = [(0, 6, 12), (0, 3, 6, 10, 14), (0, 2, 5, 8, 11, 14),
             (0, 4, 7, 10, 12), (0, 3, 7, 8, 12, 15), (0, 2, 6, 8, 10, 13)]
    bass = [(0, 10), (0, 6, 11), (0, 3, 8, 14), (0, 6, 10, 12), (0, 4, 7, 12, 15)]
    shapes = (leads, chords, (), bass)[lane]
    if sparse:
        shapes = ([(0, 10), (0, 6, 12), (0, 8)], chords[:2], (), bass[:2])[lane]
    elif genre in _DANCE and lane == 3:
        shapes = [(0, 2, 6, 10, 14), (0, 4, 8, 12), (0, 2, 6, 8, 10, 14)]
    elif genre in _HEAVY and lane == 3:
        shapes = [(0, 4, 8, 12), (0, 2, 4, 8, 10, 12, 14), (0, 6, 8, 12)]
    call, answer = rng.sample(shapes, 2)
    contour = rng.choice([(0, 3, 5, 2, 0, -2), (0, -3, -5, -1, 2, 0),
                          (0, 2, -2, 4, 3, 1), (0, -2, 3, 5, 0, -3)])
    center = rng.choice((68, 71, 74, 77))
    chord_center = rng.choice((55, 58, 61, 64))
    last, voices = center, []
    scale_notes = [p for p in range(center - 10, center + 11) if p % 12 in pcs]
    for start, end, chord in harmony:
        bar = start // _BAR
        pattern = call if bar % 2 == 0 else answer
        if bar == 3 and rng.random() < .65:
            pattern = rng.choice(shapes)
        if lane == 3 and genre not in _DANCE and not sparse and end - start == _BAR:
            kicks = {round((n.start - start) / _STEP) for n in loops.get(_DRUMS, ())
                     if n.pitch in (35, 36) and start < n.start < end}
            if kicks and rng.random() < .8:
                pattern = sorted(set(pattern) | {rng.choice(sorted(kicks))})
                pattern = [p for p in pattern if p < 16]
        if lane == 1:
            voices = _voicing(chord, chord_center, voices, rng)
        for j, (tick, until) in enumerate(_pulse(start, end, pattern)):
            span = until - tick
            strong = j == 0 or (tick - start) % (2 * core.PPQ) == 0
            accent = (8 if strong else 0) + rng.randint(-5, 5)
            if lane == 1:
                hold = rng.uniform(.88, 1) if sparse else rng.uniform(.57, .97)
                for p in voices:
                    yield _note(tick, p, span * hold, 70 + accent + rng.randint(-4, 4))
            elif lane == 3:
                # Anchor the bass to the actual root, with short octave pickups.
                p = 28 + (chord[0] - 28) % 12
                if not strong and not sparse and rng.random() < .24:
                    p += 12
                yield _note(tick, p, span * rng.uniform(.70, .98), 99 + accent)
            else:
                landing = until == end
                direction = -1 if bar % 2 else 1
                target = center + direction * contour[j % len(contour)]
                candidates = [p for p in scale_notes if p % 12 in chord]
                if not strong and not landing and rng.random() < .55:
                    # Passing notes are scale steps, not arbitrary leaps.
                    neighbors = [p for p in scale_notes if 0 < abs(p - last) <= 2]
                    candidates = neighbors or candidates
                if landing and bar == 3:
                    candidates = [p for p in candidates if p % 12 == chord[0]] or candidates
                p = min(candidates, key=lambda x: abs(x - target) + .4 * abs(x - last)
                        + (3 if x == last else 0) + rng.random() * 2)
                last = p
                yield _note(tick, p, span * rng.uniform(.60, .96), 81 + accent)


def _drum(pitch, genre, rng):
    dance, sparse = genre in _DANCE, genre in _SPACE
    backbeat = genre in _DANCE | _HEAVY | {"Pop", "Jazz", "R&B"}
    kicks = [(0, 6, 10), (0, 3, 10, 14), (0, 7, 11), (0, 5, 10, 12), (0, 6, 12, 15)]
    if dance:
        kicks = [(0, 4, 8, 12), (0, 4, 8, 12, 15), (0, 4, 8, 11, 12)]
    elif sparse:
        kicks = [(0,), (0, 10), (0, 12)]
    pair = rng.sample(kicks, 2)
    stride = rng.choice((4, 8) if sparse else (2, 2, 4))
    for bar in range(4):
        if pitch in (35, 36):
            steps, power = pair[bar % 2], 109
        elif pitch in (38, 39, 40):
            steps, power = ([4, 12] if backbeat else [8]), 101
            if bar % 2 and rng.random() < .8:
                steps += [rng.choice((3, 11, 15) if backbeat else (6, 7, 14, 15))]
        elif pitch in (42, 44):
            steps, power = list(range(0, 16, stride)), 74
            if not sparse and rng.random() < .75:
                steps += [rng.choice((5, 7, 11, 13, 15))]
        elif pitch == 46:
            steps, power = ((2, 6, 10, 14) if dance else [rng.choice((2, 6, 10, 14))]), 79
        elif pitch == 49:
            steps, power = ([0] if bar == 0 else [rng.choice((8, 12, 14))] if bar == 3 else []), 89
        else:
            steps, power = rng.sample(range(16), rng.randint(1, 3)), 86
        for step in sorted(steps):
            level = power + rng.randint(-8, 8) - (20 if step % 2 else 0)
            yield _note(bar * _BAR + step * _STEP, pitch,
                        rng.randint(55, 110) if pitch not in (46, 49) else rng.randint(160, 300), level)


def vary(loops, lane_index, key, seed, style=None, idea=None, scale=core.SCALE, drum_pitch=None):
    """Copy the loops and recompose one lane. Omit style/idea for imported MIDI.

    drum_pitch accepts one MIDI pitch or an iterable, including absent voices.
    Fills an empty drum lane with a basic kit if no individual pitch is specified.
    """
    if lane_index not in range(4):
        raise ValueError("Select a valid instrument.")
    result = {name: list(notes) for name, notes in loops.items()}
    lane = core.PARTS[lane_index]
    genre = core.resolved_style(style, idea) if style is not None and idea is not None else style
    identity = f"Flynn v1.1/{genre}/{idea}/{seed}/{lane_index}"
    if lane_index == 2:
        old = result.get(_DRUMS, [])
        if drum_pitch is None:
            selected = {n.pitch for n in old} or {36, 38, 42, 46, 49}
        else:
            selected = {drum_pitch} if isinstance(drum_pitch, int) else set(drum_pitch)
        notes = [n for n in old if n.pitch not in selected]
        for pitch in sorted(selected):
            if not isinstance(pitch, int) or not 0 <= pitch < 128:
                raise ValueError("Drum pitch must be a MIDI note number.")
            notes.extend(_drum(pitch, genre, random.Random(f"{identity}/{pitch}")))
    else:
        harmony = _harmony(loops, key, style, idea, scale)
        notes = _pitched(lane_index, harmony, _scale(key, scale), genre,
                         random.Random(identity), loops)
    result[lane] = sorted(notes)
    return result
