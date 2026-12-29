"""Flynn's Studio AI v1.0 | Local multi-genre MIDI generator and FL Studio arranger.

The arranger runs on the Dell. No credentials, network or third-party packages.
Choose a genre or Surprise me, describe sections, check the preview, then export.
"""
import re
from collections import Counter
from math import pi, sin, sqrt
from pathlib import Path
import json
import os
import random
import struct
import tempfile
from typing import NamedTuple

KEYS = tuple("C C# D D# E F F# G G# A A# B".split())
SCALE = (0, 2, 3, 5, 7, 8, 10)
PPQ = 480
BAR = 4 * PPQ
PARTS = ("Dark Melody", "Dark Chords", "Trap Drums", "808 Bassline")
# The on-screen channel order follows the original FL Studio Channel Rack.
# These are musician-facing MIDI channels. Status bytes use channel - 1.
CHANNELS = (1, 2, 10, 3)
START_BARS = (1, 1, 9, 17)
# Playback hints for General MIDI players, only on combined exports.
PROGRAMS = (45, 89, None, 38)


class Note(NamedTuple):
    start: int
    pitch: int
    duration: int
    velocity: int


def make_loops(key):
    """Build all four v0.2 parts together so solos and full exports agree."""
    if key not in KEYS:
        raise ValueError("Choose a minor key from the list.")
    root = 60 + KEYS.index(key)
    # Repeatable dynamics for a chosen key, even across separate exports.
    rng = random.Random("Flynn v03 " + key)
    loops = {name: [] for name in PARTS}
    melody, chords, drums, bass = (loops[name] for name in PARTS)

    def degree(step):
        return root + SCALE[step % 7] + 12 * (step // 7)

    for bar, step in enumerate((0, 5, 2, 6)):
        base = bar * BAR
        for offset in (0, 2, 4):
            chords.append(Note(base, degree(step + offset) - 12, 1840, 78))
        for tick, shift in zip((0, 240, 720, 960, 1440, 1680), (0, 2, 4, 2, 0, 4)):
            melody.append(Note(base + tick, degree(step + shift), 200, rng.randint(70, 95)))
        for tick, duration in ((0, 660), (720, 360), (1200, 600)):
            bass.append(Note(base + tick, degree(step) - 36, duration, 105))
        for tick in (0, 720, 1320):
            drums.append(Note(base + tick, 36, 90, 115))
        drums.append(Note(base + 960, 38, 100, 110))
        for tick in range(0, BAR, 240):
            drums.append(Note(base + tick, 42, 70, rng.randint(55, 90)))
        # The normal hat already occupies tick 1680. Add only the extra hit.
        if bar % 2:
            drums.append(Note(base + 1800, 42, 50, 75))
    return loops


def vlq(number):
    """Encode a nonnegative MIDI delta time or field length."""
    if not 0 <= number <= 0x0FFFFFFF:
        raise ValueError("Invalid MIDI time or length.")
    out = [number & 127]
    while number > 127:
        number >>= 7
        out.append(128 | (number & 127))
    return bytes(reversed(out))


def meta(kind, payload):
    return bytes((255, kind)) + vlq(len(payload)) + payload


def track_chunk(name, events, end):
    """Serialize absolute times and end all tracks on the same bar line."""
    data = bytearray(b'\x00' + meta(3, name.encode("ascii")))
    previous = 0
    for tick, priority, message in sorted(events):
        data.extend(vlq(tick - previous))
        data.extend(message)
        previous = tick
    data.extend(vlq(end - previous) + b'\xff\x2f\x00')
    return b'MTrk' + struct.pack(">I", len(data)) + data


def save_midi(path, data):
    """Replace only after a complete write in the destination folder."""
    path = Path(path)
    if path.suffix.lower() != ".mid":
        raise ValueError("Use the .mid extension for FL Studio.")
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(data)
        os.replace(temp, path)
    finally:
        if temp is not None and temp.exists():
            temp.unlink()


def _read_v02(path):
    """Read the exact single-track layout emitted by v0.2, independent of filename."""
    path = Path(path)
    invalid = ValueError(f"{path.name} is not an original Flynn v0.2 MIDI export.")
    with path.open("rb") as stream:
        data = stream.read(4097)
    header = struct.pack(">4sIHHH4sI", b"MThd", 6, 0, 1, 480, b"MTrk", max(0, len(data) - 22))
    if not 36 <= len(data) <= 4096 or not data.startswith(header + b"\x00\xff\x51\x03"):
        raise invalid
    tempo = int.from_bytes(data[26:29], "big")
    bpm = round(60000000 / max(1, tempo))
    if not 40 <= bpm <= 240 or 60000000 // bpm != tempo:
        raise invalid

    # Each v0.2 part starts at tick zero in a distinct register or on channel 10.
    status, first_pitch = data[30:32]
    if status == 0x99 and first_pitch == 36:
        part, key = PARTS[2], None
    elif status == 0x90 and first_pitch // 12 in (2, 4, 5):
        part = {5: PARTS[0], 4: PARTS[1], 2: PARTS[3]}[first_pitch // 12]
        key = KEYS[first_pitch % 12]
    else:
        raise invalid

    notes = make_loops(key or "C")[part]
    expected = []
    for note in notes:
        expected.append((note.start, status, note.pitch))
        expected.append((note.start + note.duration, status - 16, note.pitch))
    if part == PARTS[2]:
        # v0.2 doubled the first roll hit. Validate both but keep one velocity.
        for tick in (BAR + 1680, 3 * BAR + 1680):
            expected.extend([(tick, 0x99, 42), (tick + 50, 0x89, 42)])
    expected.append((4 * BAR, 0xff, 0x2f))

    pos, previous = 29, 0
    velocities = {}
    for tick, command, pitch in sorted(expected):
        delta = tick - previous
        encoded = vlq(delta)
        if not data.startswith(encoded + bytes([command, pitch]), pos):
            raise invalid
        pos += len(encoded) + 3
        if pos > len(data):
            raise invalid
        value = data[pos - 1]
        if command == status:
            if not 1 <= value <= 127:
                raise invalid
            velocities.setdefault((tick, pitch), value)
        elif value != 0:
            raise invalid
        previous = tick
    if pos != len(data):
        raise invalid
    return part, key, bpm, [n._replace(velocity=velocities[n.start, n.pitch]) for n in notes]


def load_v02(paths):
    """Load four original v0.2 parts in any order, preserving their velocities."""
    if len(paths) != 4:
        raise ValueError("Select all four v0.2 MIDI files together.")
    loops, keys, tempos = {}, set(), set()
    for path in paths:
        part, key, bpm, notes = _read_v02(path)
        if part in loops:
            raise ValueError(f"Two files contain {part}. Choose one file per part.")
        loops[part] = notes
        if key is not None:
            keys.add(key)
        tempos.add(bpm)
    if len(keys) != 1 or len(tempos) != 1:
        raise ValueError("Choose v0.2 files with the same minor key and BPM.")
    return keys.pop(), tempos.pop(), {part: loops[part] for part in PARTS}


def original_paths(folder):
    return [Path(folder) / ("Flynn_" + p.replace(" ", "_") + ".mid") for p in PARTS]


class Section(NamedTuple):
    name: str
    bars: int
    parts: tuple  # Pluck, pad, drums, 808


# The arrangement you tested is available as the first preset.
PRESETS = {
    "Street session": "4-bar intro, 8-bar hook, 16-bar verse with drums and 808 without pad, 8-bar hook, 4-bar outro with pad only.",
    "Original 24 bars": "8 bars of intro with pad and pluck, 8 bars of build with drums, 8 bars of hook with all four parts.",
    "Verse and hook": "Eight bars of intro, sixteen bars of verse, eight bars of hook.",
    "Full song": "8-bar intro, 16-bar verse, 8-bar hook, repeat the verse and hook, 4-bar outro with pad only.",
    "Four-bar loop": "4-bar loop with all four parts.",
}


# Default lengths apply when the prompt leaves a section's length open.
ROLES = {
    "Intro": (8, "1100"), "Verse": (16, "1110"), "Build": (8, "1110"),
    "Hook": (8, "1111"), "Bridge": (8, "1100"), "Break": (4, "0100"),
    "Outro": (4, "1100"), "Loop": (4, "1111"), "Pause": (1, "0000"),
}
ALIASES = {
    "intro": "Intro", "introduction": "Intro", "opening": "Intro",
    "verse": "Verse", "verses": "Verse", "build": "Build", "buildup": "Build",
    "prechorus": "Build", "prehook": "Build", "hook": "Hook", "chorus": "Hook",
    "bridge": "Bridge", "break": "Break", "breakdown": "Break",
    "outro": "Outro", "ending": "Outro", "loop": "Loop",
    "silence": "Pause", "pause": "Pause", "rest": "Pause",
}
ROLE_RE = re.compile(r"\b(" + "|".join(ALIASES) + r")\b")
PART_WORDS = (
    r"\b(?:plucks?|melody|melodies|lead|bells?)\b",
    r"\b(?:pads?|chords?|keys|piano)\b",
    r"\b(?:drums?|percussion|kicks?|snares?|hats?|hi hats?)\b",
    r"\b(?:808s?|sub|bass|bassline|subbass)\b",
)
NUMBERS = dict(zip(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(),
    range(20)))
NUMBERS.update(twenty=20, thirty=30, forty=40, fifty=50, sixty=60,
               seventy=70, eighty=80, ninety=90)
NUMBER_RE = re.compile(r"\b(" + "|".join(NUMBERS) + r")\b")


def normalize(text):
    if len(text) > 2500:
        raise ValueError("Shorten the request to 2,500 characters or fewer.")
    s = text.lower().replace("→", ",").replace("->", ",").replace("’", "'")
    s = re.sub(r"\bpre[ -]?(?:chorus|hook)\b", "prehook", s)
    s = re.sub(r"\bbuild[ -]up\b", "buildup", s)
    s = re.sub(r"\bbars?\s+(\d+) +[-–] +(\d+)\b", r"bars \1 to \2", s)
    s = s.replace("eight oh eight", "808").replace("eight o eight", "808")
    s = re.sub(r"\b(twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)[ -](one|two|three|four|five|six|seven|eight|nine)\b",
               lambda m: str(NUMBERS[m[1]] + NUMBERS[m[2]]), s)
    s = NUMBER_RE.sub(lambda m: str(NUMBERS[m[0]]), s)
    if re.search(r"(?<!\d)-\d|\d\.\d", s):
        raise ValueError("Use positive, whole bar counts.")
    s = re.sub(r"(\d)[ -]+(?=bars?\b|measures?\b)", r"\1 ", s)
    s = re.sub(r"\bmeasures?\b", "bars", s)
    return re.sub(r"[ \t]+", " ", s).strip()


# A compact, offline nearest-neighbor classifier for musical descriptions.
# Explicit section names and instrument requests take priority over examples.
EXAMPLES = {
    "Intro": ["ease in slowly", "start soft", "open softly", "a soft start", "slow start", "set the mood"],
    "Verse": ["make room for vocals", "space for vocals", "leave room to rap", "a rap section", "space to sing", "let me rap"],
    "Build": ["build tension", "raise the energy", "ramp up the energy", "pick up the pace", "gradually get louder"],
    "Hook": ["go hard", "full energy", "bring everything in", "make it hit hard", "big drop", "go all in", "the big part"],
    "Break": ["strip it back", "pull it back", "quiet break", "take a breather", "let it breathe"],
    "Outro": ["wind down", "finish softly", "end softly", "close it out", "ease out", "finish quietly"],
}


def features(text):
    words = [w for w in re.findall("[a-z]+", text) if w not in
             "please make it an a the for to bars bar of me i my then and".split()]
    return Counter(words + [" ".join(pair) for pair in zip(words, words[1:])])


def norm(row):
    return sqrt(sum(x*x for x in row.values())) or 1


SAMPLES = [(name, features(s)) for name, lines in EXAMPLES.items() for s in lines]


def recognize(text):
    row = features(text)
    scores = Counter()
    for name, sample in SAMPLES:
        common = row.keys() & sample.keys()
        if len(common) < 2:
            continue
        score = sum(row[w] * sample[w] for w in common) / (norm(row)*norm(sample))
        scores[name] = max(scores[name], score)
    best = scores.most_common(2)
    if best and best[0][1] >= .51 and (len(best) == 1 or best[0][1] - best[1][1] > .09):
        return best[0][0]
    return None


def instruments(phrase):
    if re.search(r"\b(?:all(?: 4)?(?: parts| instruments| tracks| layers)?|everything|full beat|full band)\b", phrase):
        return set(range(4))
    return {i for i, expr in enumerate(PART_WORDS) if re.search(expr, phrase)}


def mask(active):
    return tuple(i in active for i in range(4))


def default_parts(name):
    return {i for i, bit in enumerate(ROLES[name][1]) if bit == "1"}


def choices(text, name, previous, initial=None):
    """Interpret entrances as additions and 'only' as an explicit selection."""
    base = set(initial) if initial is not None else default_parts(name) if name else set(range(4))
    # A timed entrance adds the specified instrument to the preceding bar.
    entrance = re.search(
        r"\b(?:comes? in|enter[s]?|joins?|kicks? in|starts?|bring .+ in|at bar|from bar|on bar|in at)\b", text)
    text = re.sub(r"\ball but\b", "all except", text)
    text = re.sub(r"\b(leave|take|cut) (?:the )?([a-z0-9 ]+?) out\b", r"remove \2", text)
    text = re.sub(r"\b(?:don't|do not) (?:use|include|play|add)\b", "without", text)
    minus = ("without","except","minus","no","remove","mute","take out","leave out","cut out","drop out")
    plus = ("bring in","add","bring back","plus","keep","include")
    pieces = re.split(r"\b(" + "|".join(minus + plus + ("with",)) + r")\b", text)
    active, changed = set(base), False
    for pos in range(0, len(pieces), 2):
        op = pieces[pos-1] if pos else ""
        phrase = pieces[pos]
        selected = instruments(phrase)
        if not selected:
            continue
        only = re.search(r"\b(only|just|alone|solo)\b", phrase)
        if op in minus:
            if not name and not changed and previous and op not in ("no","without","except","minus"):
                active = set(previous)
            active -= selected
        elif only:
            active = selected
        elif op in plus or entrance or "bring " in phrase:
            if not name and not changed and initial is None:
                active = set(previous)
            active |= selected
        elif not name and initial is None:
            active = selected
        else:
            active |= selected
        changed = True
    return mask(active)


def repeat_count(row):
    match = re.search(r"\b(?:x\s*(\d+)|(\d+)\s*(?:times|x)|twice)\b", row)
    times = int(match[1] or match[2] or 2) if match else 1
    if not 1 <= times <= 32:
        raise ValueError("Repeat between 1 and 32 times.")
    return times


def clauses(text):
    """Keep instrument lists together and break on musical instructions."""
    s = normalize(text)
    s = re.sub(r"\b(?:followed by|and then|then|next up|after that|finally|finish with|follow it with)\b", ";", s)
    s = re.sub(r"\s+and\s+(?=(?:an? )?(?:\d+ bars?\b|repeat\b|add\b|bring\b|take out\b))", ";", s)
    s = re.sub(r"\b(?:and|into|followed by)\s+(?=(?:an? )?\d+[ ]bars?)", ";", s)
    s = re.sub(r"\b(intro|verse|hook|chorus|bridge|break|build|outro)\s+(?=\d+ bars? (?:intro|verse|hook|chorus|bridge|break|build|outro)\b)", r"\1;", s)
    s = re.sub(r"\s+and (?=(?:the )?(?:drums?|808|bass|pluck|pad) (?:at |on |comes? in|enters?|starts?))", ";", s)
    items = []
    for token in re.split(r"[\n,;.!?|]+", s):
        chunk = token.strip(" :")
        if not chunk:
            continue
        if (items and not ROLE_RE.search(chunk) and not re.search(
                r"\b(?:bars?|repeat|add|bring|remove|mute|cut|take|drop)\b", chunk)
                and instruments(chunk)):
            items[-1] += " and " + chunk
        else:
            items.append(chunk)
    return items


def parse_plan(text):
    """Translate sections, ranges, entrance points and repeats into a timeline."""
    plan, fixed = [], []
    for raw in clauses(text):
        row = raw.strip()
        names = [ALIASES[m[1]] for m in ROLE_RE.finditer(row)]
        if re.match(r"^(?:and )?(?:repeat|replay|run back)\b", row):
            copies = []
            for name in names:
                match = next((s for s in reversed(plan) if s.name == name), None)
                if not match:
                    raise ValueError(f"Add a {name.lower()} before asking to repeat it.")
                copies.append(match)
            if not names:
                if row in ("repeat", "repeat it", "repeat that", "repeat last section"):
                    copies = plan[-1:]
                elif row in ("repeat all", "repeat everything", "repeat the whole thing"):
                    copies = list(plan)
            if not copies:
                raise ValueError("Name a previous section to repeat.")
            if re.search(r"\b\d+ bars?\b", row):
                raise ValueError("Give a length to the original section. A repeat keeps that length.")
            if instruments(row) and not re.search(r"\brepeat (all|everything)\b", row):
                copies = [s._replace(parts=choices(row, s.name, set(), {i for i,v in enumerate(s.parts) if v}))
                          for s in copies]
            copies *= repeat_count(row)
            plan.extend(copies)
            fixed.extend([True] * len(copies))
            if len(plan) > 32:
                raise ValueError("Keep the arrangement within 32 sections.")
            continue
        if len(names) > 1:
            raise ValueError(f"Put a comma between sections in “{raw}”.")
        name = names[0] if names else recognize(row)
        if not name and not instruments(row):
            raise ValueError(f"Couldn’t place “{raw}”. Name a section or instrument.")
        if re.search(r"\b(?:bpm|tempo|major|minor)\b", row):
            raise ValueError("Use the tempo and key boxes above the request.")
        if re.search(r"\b(?:fade|automation|riser|reverb|reverse|filter)\b", row):
            raise ValueError("Use parts and bar counts here. Add effects in FL Studio.")
        span = re.search(r"\bbars?\s*(\d+)\s*(?:to|through|[-–])\s*(\d+)\b", row)
        start = re.search(r"\b(?:starting (?:on |at )?|from |at |on |in )bar\s+(\d+)\b", row)
        length = re.findall(r"\b(\d+)\s*bars?\b", row)
        if len(length) > 1:
            raise ValueError("Use a comma between each section and its bar count.")
        number = int(length[0]) if length else None
        if not span and not start and not length and name:
            short = re.search(r"\b(?:" + "|".join(ALIASES) + r")\s*[:=]?\s*(?!808\b)(\d+)\b", row)
            if short and not (name == "Verse" and short[1] in ("1","2","3") and ":" not in short[0]):
                number = int(short[1])
        if span or start:
            first = int((span or start)[1])
            expected = 1 + sum(p.bars for p in plan)
            if first != expected:
                if plan and not fixed[-1] and first > expected - plan[-1].bars:
                    plan[-1] = plan[-1]._replace(bars=plan[-1].bars + first - expected)
                else:
                    raise ValueError(f"Start “{raw}” on bar {expected}, or adjust the earlier length.")
            if span:
                number = int(span[2]) - first + 1
        if number is not None and not 1 <= number <= 256:
            raise ValueError("Each section needs between 1 and 256 whole bars.")
        previous = {i for i, enabled in enumerate(plan[-1].parts) if enabled} if plan else set()
        bits = choices(row, name, previous)
        if not name:
            name = { "1100":"Intro", "1110":"Build", "1111":"Hook" }.get(
                "".join("1" if b else "0" for b in bits), "Section")
        if not any(bits) and name != "Pause":
            raise ValueError("A section needs at least one part. Use ‘pause’ for silence.")
        count = number if number is not None else ROLES.get(name, (8,))[0]
        times = repeat_count(row)
        if not 1 <= times <= 32 or len(plan) + times > 32:
            raise ValueError("Use 1 to 32 sections including repeats.")
        plan.extend([Section(name, count, bits)] * times)
        fixed.extend([number is not None or times > 1] * times)
    validate_plan(plan)
    return plan


def validate_plan(plan):
    if not 1 <= len(plan) <= 32:
        raise ValueError("Describe one to 32 sections. Try ‘8 bars of intro, 8 bars of hook’.")
    if any(type(s.bars) is not int or not 1 <= s.bars <= 256 or len(s.parts) != 4
           or any(type(enabled) is not bool for enabled in s.parts) for s in plan):
        raise ValueError("Check the bar counts and part choices.")
    if sum(s.bars for s in plan) > 256:
        raise ValueError("Use 256 bars or fewer in one arrangement.")
    if not any(any(s.parts) for s in plan):
        raise ValueError("Turn on at least one part before exporting.")


def backing(style, roots, seed):
    """Four bars of half-time drums and monophonic bass, in sixteenth steps."""
    rng = random.Random(f"{style}:{seed}")
    street = style == "Street trap"
    if style not in ("Dark trap", "Street trap"):
        raise ValueError("Select Dark trap or Street trap.")
    # Bass hits are (step, length in sixteenths, semitones above root).
    lines = (
        ((0, 6, 0), (7, 1, 0), (10, 5, 0)),
        ((0, 4, 0), (5, 2, 0), (9, 5, 0), (15, 1, 0)),
        ((0, 7, 0), (9, 2, 0), (12, 3, 0)),
        ((0, 5, 0), (6, 1, 12), (7, 1, 0), (11, 4, 0)),
    ) if street else (
        ((0, 6, 0), (6, 2, 0), (11, 4, 0)),
        ((0, 3, 0), (3, 4, 0), (10, 4, 0)),
        ((0, 7, 0), (7, 3, 0), (12, 4, 0)),
        ((0, 6, 0), (10, 2, 7), (12, 3, 0)),
    )
    drums, bass = [], []
    for bar, root in enumerate(roots):
        def hit(step, pitch, strength, offset=0):
            drums.append(Note(bar * BAR + 120 * step + offset, pitch, 48,
                              strength + rng.randint(-5, 5)))
        line = lines[bar if bar in (0, 3) else rng.randrange(3)]
        for step, length, shift in line:
            hit(step, 36, 114 if not step else 100)
            bass.append(Note(bar * BAR + 120 * step, root + shift, 120 * length - 24,
                             rng.randint(96, 108) if street else rng.randint(86, 97)))
        hit(8, 38, 107)
        if street:
            hit(8, 39, 87, 10)
            hit(rng.choice((3, 13, 15)), 37, 55)
        roll = (rng.choice((4, 12, 14)) if bar % 2 else 6) if street else -1
        for step in range(0, 16, 2):
            if step == roll:
                for i in range(4):
                    hit(step, 42, 74 - 8 * i, i * 60)
            else:
                opened = step == 14 and bar == 2
                hit(step, 46 if opened else 42, 56 if step % 4 else 73)
        if not street and bar % 2:
            hit(15, 42, 54)
    return sorted(drums), sorted(bass)


STYLES = ("Surprise me", "Trap", "Hip-hop", "Pop", "EDM", "House", "Rock",
          "Cinematic", "Ambient", "R&B", "Jazz", "Country", "Metal")

# These are native FL Studio starting-point recommendations.  The app exports MIDI
# and a labeled FLP handoff; it never claims to automate plugin parameters.
FL_NATIVE_PLUGIN_CATALOG = {
    "Melody": ("FLEX", "Sytrus", "Harmless", "Sakura", "GMS"),
    "Chords": ("FLEX", "Sytrus", "Harmless", "FL Keys", "Sakura"),
    "Drums": ("FPC", "Slicex", "Sampler", "Drumaxx"),
    "Bass": ("FLEX", "3x OSC", "Transistor Bass", "GMS", "Sytrus"),
    "Effects": ("Fruity Reeverb 2", "Fruity Delay 3", "Fruity Parametric EQ 2",
                "Fruity Limiter", "Maximus", "Gross Beat"),
}


def resolved_style(style, seed):
    """Choose a deterministic concrete genre for Surprise me."""
    if style not in STYLES:
        raise ValueError("Choose a genre from the Groove list.")
    if style == "Surprise me":
        return random.Random("Flynn surprise/" + str(seed)).choice(STYLES[1:])
    return style


# These recipes intentionally change musical material, not merely the preview
# sound.  Each genre has its own harmonic motion and lead rhythm.
GENRE_RECIPES = {
    "Trap": (((0, 0, 5, 4), (0, 5, 0, 6)), ((0, 3, 6, 10), (0, 2, 7, 9))),
    "Hip-hop": (((0, 3, 5, 4), (0, 0, 3, 5)), ((0, 4, 7, 11), (0, 2, 6, 10))),
    "Pop": (((0, 5, 3, 4), (0, 3, 4, 0)), ((0, 2, 4, 6, 8, 10), (0, 3, 5, 7, 9, 12))),
    "EDM": (((0, 5, 6, 4), (0, 3, 5, 4)), ((0, 4, 8, 10, 12, 14), (0, 2, 6, 8, 10, 14))),
    "House": (((0, 3, 4, 5), (0, 5, 3, 4)), ((0, 4, 8, 12), (2, 6, 10, 14))),
    "Rock": (((0, 3, 4, 0), (0, 5, 3, 4)), ((0, 2, 4, 8, 10, 12), (0, 3, 6, 9, 12))),
    "Cinematic": (((0, 6, 3, 5), (0, 4, 6, 5)), ((0, 6, 10), (0, 4, 8, 12))),
    "Ambient": (((0, 5, 3, 6), (0, 3, 0, 5)), ((0, 7), (0, 5, 11))),
    "R&B": (((0, 3, 5, 4), (0, 6, 3, 4)), ((0, 3, 7, 11), (0, 5, 8, 12))),
    "Jazz": (((0, 2, 5, 1), (0, 3, 6, 4)), ((0, 3, 5, 9, 12), (0, 4, 7, 10, 13))),
    "Country": (((0, 4, 5, 0), (0, 5, 4, 0)), ((0, 2, 4, 6, 8, 12), (0, 3, 6, 9, 12))),
    "Metal": (((0, 0, 6, 5), (0, 5, 6, 4)), ((0, 2, 4, 6, 8, 10, 12), (0, 3, 5, 7, 9, 11, 13))),
}


def genre_backing(genre, roots, seed, fifths=None):
    """Create genuinely different drums and bass patterns for each genre."""
    rng = random.Random(f"Flynn v08 backing/{genre}/{seed}")
    drums, bass = [], []
    four_floor = genre in ("EDM", "House")
    driving = genre in ("Techno", "Rock", "Metal")
    sparse = genre in ("Ambient", "Cinematic")
    for bar, root in enumerate(roots):
        at = bar * BAR
        def drum(step, pitch, velocity=100, duration=54):
            drums.append(Note(at + step * 120, pitch, duration, velocity))
        if four_floor:
            for step in (0, 4, 8, 12): drum(step, 36, 118, 75)
            for step in (4, 12): drum(step, 38, 100)
            for step in range(2, 16, 2): drum(step, 42, 68)
            if genre == "EDM": drum(14, 46, 82, 100)
            bass_steps = (0, 4, 8, 12)
        elif genre == "Rock" or genre == "Metal":
            for step in ((0, 3, 8, 11) if genre == "Rock" else (0, 2, 4, 7, 8, 10, 12, 14)):
                drum(step, 36, 112, 70)
            for step in (4, 12): drum(step, 38, 112, 75)
            for step in range(0, 16, 2): drum(step, 42, 64)
            bass_steps = (0, 4, 8, 12)
        elif sparse:
            if bar in (1, 3): drum(8, 38, 55)
            if genre == "Cinematic": drum(0, 49, 70, 180)
            bass_steps = (0, 8)
        elif genre in ("Jazz", "R&B"):
            drum(0, 36, 95); drum(9, 36, 82); drum(6, 38, 88); drum(14, 38, 76)
            for step in (2, 5, 8, 11, 14): drum(step, 42, 52)
            bass_steps = (0, 6, 10)
        else:
            drum(0, 36, 112); drum(rng.choice((6, 10, 11)), 36, 94); drum(8, 38, 106)
            for step in range(0, 16, 2): drum(step, 42, 66)
            bass_steps = (0, 7, 11) if genre in ("Trap", "Hip-hop") else (0, 4, 8, 12)
        for index, step in enumerate(bass_steps):
            shift = 0 if index != len(bass_steps) - 1 else rng.choice((0, 0, 7, 12))
            length = 120 * (3 if four_floor else 4) - 20
            if shift == 7 and fifths:
                shift = fifths[bar]
            bass.append(Note(at + step * 120, root + shift, length,
                             rng.randint(88, 110)))
    return sorted(drums), sorted(bass)


def generate_idea(key, seed, style, scale=SCALE):
    """Generate a repeatable phrase. The same number keeps its lead across styles."""
    if key not in KEYS or style not in STYLES:
        raise ValueError("Choose a minor key and genre.")
    if type(seed) is not int or not 1 <= seed <= 999999:
        raise ValueError("Use an idea number from 1 to 999999.")
    style = resolved_style(style, seed)
    rng = random.Random(f"Flynn idea v08/{style}/{seed}")
    tonic = 60 + KEYS.index(key)
    def degree(d):
        return tonic + scale[d % 7] + 12 * (d // 7)

    progressions, rhythms = GENRE_RECIPES[style]
    progression = rng.choice(progressions)
    # Different genres use different rhythmic densities and accents.
    rhythm = rng.choice(rhythms)
    head = rng.choice((2, 4, 7, 4))
    turn = rng.choice((-1, 1))
    motif = (head, head + turn, rng.choice((0, 2, 4)), rng.choice((0, 2, 4)))
    lead, pad, roots = [], [], []
    for bar, d in enumerate(progression):
        start = bar * BAR
        root = degree(d)
        roots.append(28 + (root - 28) % 12)
        tones = [degree(d + n) for n in (0, 2, 4)]
        # Voice each chord in one middle register, clear of the sub.
        voiced = sorted(49 + (p - 49) % 12 for p in tones)
        punchy = style in ("Trap", "Hip-hop", "EDM", "House", "Metal")
        if punchy:
            for p in (voiced[0], voiced[-1]):
                pad.append(Note(start, p, 405 if bar % 2 else 615, 68))
        else:
            pad.extend(Note(start, p, BAR - 66, 65) for p in voiced)
        pitches = [degree(motif[i % len(motif)] + (2 if i >= len(motif) else 0))
                   for i in range(len(rhythm))]
        for idx in range(min(4, len(pitches))):
            wanted = pitches[idx]
            candidates = [n + t for n in tones for t in (-12, 0, 12)
                          if tonic - 2 <= n + t <= tonic + 12]
            pitches[idx] = min(candidates, key=lambda v: abs(v - wanted))
        if bar % 2:
            pitches[-1] = min(candidates, key=lambda v: abs(v - tonic))
        if bar == 3 and len(pitches) > 2:
            pitches[2] = pitches[-1]
        for i, step in enumerate(rhythm):
            if i == len(rhythm) - 1 and bar == 3 and style in ("Trap", "Hip-hop", "R&B"):
                continue
            gap = (rhythm[i+1] if i < len(rhythm) - 1 else 16) - step
            length = min(120 * gap - 24, 290 if style not in ("Ambient", "Cinematic") else 720)
            lead.append(Note(start + step * 120, pitches[i], length,
                             (72 + (i * 11) % 25) + rng.randint(-7, 7)))
    drums, bass = genre_backing(style, roots, seed, [degree(d+4)-degree(d) for d in progression])
    return dict(zip(PARTS, (lead, pad, drums, bass)))


def compare_midi(key, bpm, seed, major=False):
    """A compact, four-genre sampler with the same key, tempo and idea number."""
    names = ("Trap", "Pop", "EDM", "Cinematic")
    styles = [generate_idea(key, seed, name, (0,2,4,5,7,9,11) if major else SCALE) for name in names]
    plan = [Section(name, 8, (True, True, True, True)) for name in names]
    return build_midi(key, bpm, loops=styles[0], plan=plan, sections=styles, major=major)


def build_midi(key, bpm, part=None, bars=4, loops=None, plan=None, sections=None, major=False):
    """Return one MIDI file. None selects the four-track export."""
    if key not in KEYS or part not in (None,) + PARTS:
        raise ValueError("Select a valid key and part.")
    if not isinstance(bpm, int) or not 40 <= bpm <= 240:
        raise ValueError("Enter a whole tempo from 40 to 240 BPM.")
    if plan is None:
        if bars not in (4, 24):
            raise ValueError("Provide a section plan for a custom length.")
        plan = parse_plan(PRESETS["Original 24 bars" if bars == 24 else "Four-bar loop"])
    validate_plan(plan)
    bars = sum(section.bars for section in plan)
    if loops is None:
        loops = make_loops(key)
    if sections is None:
        sections = [loops] * len(plan)
    if len(sections) != len(plan):
        raise ValueError("Every section needs a set of loops.")
    combined = part is None
    end = BAR * bars
    # Signed fifth counts for the twelve minor keys (enharmonics as needed).
    fifths = (-3, 4, -1, 6, 1, -4, 3, -2, 5, 0, -5, 2)[KEYS.index(key)]
    if major:
        fifths = (0,-5,2,-3,4,-1,6,1,-4,3,-2,5)[KEYS.index(key)]
    conductor = [
        (0, -4, meta(81, round(60_000_000 / bpm).to_bytes(3, "big"))),
        (0, -3, meta(88, bytes((4, 2, 24, 8)))),
        (0, -2, meta(89, struct.pack(">bB", fifths, int(not major)))),
    ]
    offset = 0
    timeline = []
    for section in plan:
        conductor.append((offset * BAR, -1, meta(6, section.name.encode("ascii"))))
        timeline.extend([section.parts] * section.bars)
        offset += section.bars
    tracks = []
    if combined:
        tracks.append(track_chunk("Tempo and sections", conductor, end))
    for index, name in enumerate(PARTS):
        if not combined and name != part:
            continue
        channel = CHANNELS[index] - 1
        events = [] if combined else list(conductor)
        if combined and PROGRAMS[index] is not None:
            events.append((0, 0, bytes((0xC0 | channel, PROGRAMS[index]))))
        if not combined and not any(row[index] for row in timeline):
            raise ValueError("This part is silent. Enable it in at least one section.")
        # Stay in phase with the same chord progression across odd-length sections.
        by_section = []
        for source, section in zip(sections, plan):
            source_bars = [[] for _ in range(4)]
            for note in source[name]:
                source_bars[note.start // BAR].append(note)
            by_section.extend([source_bars] * section.bars)
        for bar, active in enumerate(timeline):
            if not active[index]:
                continue
            for note in by_section[bar][bar % 4]:
                tick = bar * BAR + note.start % BAR
                events.append((tick, 2, bytes((0x90 | channel, note.pitch, note.velocity))))
                events.append((tick + note.duration, 1, bytes((0x80 | channel, note.pitch, 0))))
        tracks.append(track_chunk(name, events, end))
    return struct.pack(">4sIHHH", b"MThd", 6, int(combined), len(tracks), PPQ) + b"".join(tracks)


# Only the exact personal FL Studio 26.2.3 template below is supported. All
# generator, effect and mixer data stay on this computer, copied verbatim.
SOUND_BANK = ("Synpluck Musicbox", "Dark Chords", "Drum Analog Kit", "808 Beneath")
PART_LABELS = ("Melody", "Chords", "Drums", "808")
# These are local synthesis recipes, not downloaded sample files. The first
# choice in each row matches the pinned FL template's existing channel label.
SOUND_CHOICES = (
    ("Synpluck Musicbox", "Glass Bell", "Soft Lead", "Electric Guitar",
     "Clean Guitar", "Digital Synth", "Rave Lead", "Dubstep Growl"),
    ("Dark Chords", "Warm Pad", "Wide Pad", "Electric Piano", "Guitar Chords",
     "Dream Pad", "Supersaw Pad", "Techno Stab"),
    ("Drum Analog Kit", "Dry Trap Kit", "Lo-fi Kit", "EDM Kit", "Techno Kit",
     "Dubstep Kit"),
    ("808 Beneath", "Saturated 808", "Short Sub", "Nasty 808", "Reese Bass",
     "EDM Sub", "Wobble Bass"),
)
IMPORT_WAV_CHOICE = "Import a WAV file..."
PREVIEW_RATE = 12000
_PREVIEW_TABLE_SIZE = 2048
_PREVIEW_TABLE_MASK = _PREVIEW_TABLE_SIZE - 1
_PREVIEW_SINE = tuple(
    int(32767 * sin(2 * pi * i / _PREVIEW_TABLE_SIZE))
    for i in range(_PREVIEW_TABLE_SIZE)
)
TEMPLATE_SHA = "0ae957cc9cc9821771445782c858bdf240aaf027088c00e17d5581ae62685290"
HOME = Path(__file__).resolve().parent
TEMPLATE = HOME / "Clean template v0.6" / "Flynn_Clean_Trap_16bars.flp"
CLEAN_LIBRARY = HOME / "Beats v0.7"
# Original/generated WAV assets bundled beside this app.  These are selected
# automatically for their matching names, so the preview is real audio rather
# than an oscillator approximation.
BUNDLED_WAVS = {
    "Synpluck Musicbox": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Synpluck_Musicbox_A3.wav",
    "Glass Bell": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Glass_Bell_A3.wav",
    "Soft Lead": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Soft_Lead_A3.wav",
    "Digital Synth": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Digital_Synth_A3.wav",
    "Electric Guitar": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Clean_Electric_Guitar_A3.wav",
    "Clean Guitar": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Clean_Electric_Guitar_A3.wav",
    "Electric Piano": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Electric_Piano_A3.wav",
    "Dream Pad": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Dream_Pad_A3.wav",
    "Nasty 808": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Nasty_808_A1.wav",
    "Dubstep Growl": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Dubstep_Growl_A3.wav",
    "EDM Kit": HOME / "FlynnStudioAI_v10_SoundLibrary" / "EDM_Kick.wav",
    # The remaining named choices use curated variants from the bundled core
    # library until their dedicated expansion packs are installed.
    "Rave Lead": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Digital_Synth_A3.wav",
    "Dark Chords": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Dream_Pad_A3.wav",
    "Warm Pad": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Dream_Pad_A3.wav",
    "Wide Pad": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Dream_Pad_A3.wav",
    "Guitar Chords": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Clean_Electric_Guitar_A3.wav",
    "Supersaw Pad": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Digital_Synth_A3.wav",
    "Techno Stab": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Digital_Synth_A3.wav",
    "Drum Analog Kit": HOME / "FlynnStudioAI_v10_SoundLibrary" / "EDM_Kick.wav",
    "Dry Trap Kit": HOME / "FlynnStudioAI_v10_SoundLibrary" / "EDM_Kick.wav",
    "Lo-fi Kit": HOME / "FlynnStudioAI_v10_SoundLibrary" / "EDM_Kick.wav",
    "Techno Kit": HOME / "FlynnStudioAI_v10_SoundLibrary" / "EDM_Kick.wav",
    "Dubstep Kit": HOME / "FlynnStudioAI_v10_SoundLibrary" / "EDM_Kick.wav",
    "808 Beneath": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Nasty_808_A1.wav",
    "Saturated 808": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Nasty_808_A1.wav",
    "Short Sub": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Nasty_808_A1.wav",
    "Reese Bass": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Dubstep_Growl_A3.wav",
    "EDM Sub": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Nasty_808_A1.wav",
    "Wobble Bass": HOME / "FlynnStudioAI_v10_SoundLibrary" / "Dubstep_Growl_A3.wav",
}


def normalize_sounds(values=None):
    """Return four validated preview/handoff sound names in part order."""
    if values is None:
        values = SOUND_BANK
    if isinstance(values, dict):
        values = tuple(values.get(part, SOUND_BANK[i]) for i, part in enumerate(PARTS))
    try:
        values = tuple(values)
    except TypeError as error:
        raise ValueError("Choose one built-in sound for each part.") from error
    if len(values) != len(PARTS):
        raise ValueError("Choose one built-in sound for melody, chords, drums and 808.")
    for index, value in enumerate(values):
        if value not in SOUND_CHOICES[index] and not value.startswith("Custom WAV: "):
            raise ValueError(f"Unknown {PART_LABELS[index].lower()} sound: {value}")
    return values


def arrangement_metadata(plan):
    """Serialize the editable arrangement without leaking internal tuples."""
    validate_plan(plan)
    return [
        {
            "name": section.name,
            "bars": section.bars,
            "parts": {PART_LABELS[i]: bool(enabled)
                      for i, enabled in enumerate(section.parts)},
        }
        for section in plan
    ]


def export_metadata(key, bpm, plan, sound_names=None, sample_paths=None, kind="",
                    style=None, idea=None, request="", source="Generated"):
    """Build a truthful sidecar record for MIDI and FL Studio handoff files."""
    sound_names = normalize_sounds(sound_names)
    custom = {}
    if sample_paths is not None:
        for index, path in enumerate(sample_paths):
            if path:
                custom[PART_LABELS[index]] = {
                    "path": str(Path(path).resolve()),
                    "preview": "WAV one-shot. A note and octave in the filename set the root. Default C4.",
                }
    record = {
        "application": "Flynn's Studio AI",
        "version": "1.1",
        "source": source,
        "kind": kind,
        "key": key,
        "bpm": bpm,
        "style": style,
        "idea": idea,
        "request": request,
        "sound_choices": dict(zip(PART_LABELS, sound_names)),
        "native_fl_plugin_catalog": FL_NATIVE_PLUGIN_CATALOG,
        "arrangement": arrangement_metadata(plan),
        "handoff": {
            "preview": "Local PCM WAV generated from the current MIDI arrangement.",
            "fl_project": "Sound choices are carried as pattern labels, MIDI names and this metadata.",
            "sample_embedding": "The pinned FL Studio template is reused; arbitrary audio samples are not embedded.",
        },
    }
    if custom:
        record["custom_samples"] = custom
        record["handoff"]["custom_sample_files"] = "Selected local paths are recorded for manual FL Studio replacement; files are not copied into the FLP."
    return record


def write_json(path, data):
    """Atomically write a UTF-8 JSON sidecar next to a new export."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                         delete=False, suffix=".tmp") as stream:
            temp = Path(stream.name)
            json.dump(data, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
        os.replace(temp, path)
    finally:
        if temp is not None and temp.exists():
            temp.unlink()


def safe_sound_filename(value):
    """Keep a sound label usable as a Windows MIDI filename."""
    clean = re.sub(r"[^A-Za-z0-9._ -]+", "_", value).strip(" .")
    return clean[:65].strip(" .") or "Preview sound"


def inspect_wav(path):
    """Validate the small, predictable WAV subset supported by the preview."""
    import wave
    path = Path(path)
    if path.suffix.lower() != ".wav":
        raise ValueError(f"{path.name} is not a .wav file.")
    try:
        with wave.open(str(path), "rb") as stream:
            channels = stream.getnchannels()
            width = stream.getsampwidth()
            rate = stream.getframerate()
            frames = stream.getnframes()
            compression = stream.getcomptype()
    except (OSError, EOFError, wave.Error) as error:
        raise ValueError(f"Could not read {path.name} as a WAV file.") from error
    if compression != "NONE":
        raise ValueError(f"{path.name} must be uncompressed PCM WAV audio.")
    if channels not in (1, 2) or width not in (1, 2):
        raise ValueError(f"{path.name} must be mono/stereo 8-bit or 16-bit PCM WAV.")
    if not 8000 <= rate <= 48000:
        raise ValueError(f"{path.name} must use a sample rate from 8,000 to 48,000 Hz.")
    if frames < 1:
        raise ValueError(f"{path.name} is empty.")
    if frames > rate * 30:
        raise ValueError(f"{path.name} is longer than the 30-second preview limit.")
    return {"path": path.resolve(), "channels": channels, "width": width,
            "rate": rate, "frames": frames}


def load_preview_sample(path):
    """Load a validated WAV into mono floats for one-shot preview playback."""
    from array import array
    import sys
    import wave
    info = inspect_wav(path)
    with wave.open(str(info["path"]), "rb") as stream:
        raw = stream.readframes(info["frames"])
    if info["width"] == 1:
        values = [sample - 128 for sample in raw]
        scale = 128
    else:
        values = array("h")
        values.frombytes(raw)
        if sys.byteorder != "little":
            values.byteswap()
        scale = 32768
    if info["channels"] == 2:
        # Materialize the stereo downmix.  A generator here is unsafe because
        # the preview renderer later needs a concrete sequence of samples.
        values = [(values[i] + values[i + 1]) / 2 for i in range(0, len(values), 2)]
    return info["rate"], array("f", (value / scale for value in values))


def _preview_wave(phase, shape="sine"):
    """Read a tiny wavetable so local preview rendering stays dependency-free."""
    position = int(phase) & _PREVIEW_TABLE_MASK
    if shape == "sine":
        return _PREVIEW_SINE[position] / 32767
    half = _PREVIEW_TABLE_SIZE // 2
    if shape == "triangle":
        return (2 * position / half - 1 if position < half
                else 3 - 2 * position / half)
    return 2 * position / _PREVIEW_TABLE_SIZE - 1


def _preview_note(mix, offset, length, note, lane, sound, seed, sample=None):
    """Mix one MIDI note into one bar of the local preview."""
    if length <= 0 or offset >= len(mix):
        return
    length = min(length, len(mix) - offset)
    velocity = max(1, min(127, note.velocity)) / 127
    rate = PREVIEW_RATE

    if sample is not None:
        source_rate, values, *root = sample
        ratio = 1 if lane == 2 else 2 ** ((note.pitch - (root[0] if root else 60)) / 12)
        source_step = source_rate / rate * ratio
        available = max(1, int(len(values) / source_step))
        if lane == 2:
            length = min(len(mix) - offset, max(length, min(rate, available)))
        else:
            length = min(length, available)
        for i in range(length):
            source_index = min(len(values) - 1, int(i * source_step))
            progress = i / max(1, length)
            attack = min(1, (i + 1) / max(1, int(rate * .004)))
            release = min(1, (length - i) / max(1, int(rate * .08)))
            mix[offset + i] += int(values[source_index] * 7200 * velocity *
                                   attack * release)
        return

    if lane == 2:
        # A few deliberately simple drum voices keep the preview musical while
        # avoiding an external kit or a hidden sample download.
        state = ((seed + note.pitch * 7919) & 0x7fffffff) or 1
        phase = 0.0
        for i in range(length):
            progress = i / max(1, length)
            kit_gain = 1.18 if sound in ("EDM Kit", "Techno Kit", "Dubstep Kit") else 1
            if note.pitch == 36:       # kick
                phase += (150 - 105 * progress) * _PREVIEW_TABLE_SIZE / rate
                signal = _preview_wave(phase)
                envelope = (1 - progress) ** 1.8
                amplitude = int(6500 * kit_gain)
            elif note.pitch in (37, 38, 39):  # snare, clap or rim
                state = (1103515245 * state + 12345) & 0x7fffffff
                noise = 2 * state / 0x7fffffff - 1
                phase += 180 * _PREVIEW_TABLE_SIZE / rate
                signal = noise * .78 + _preview_wave(phase) * .22
                envelope = (1 - progress) ** 1.5
                amplitude = int((4300 if note.pitch in (38, 39) else 2600) * kit_gain)
            else:                       # closed/open hat and other percussion
                state = (1103515245 * state + 12345) & 0x7fffffff
                signal = 2 * state / 0x7fffffff - 1
                envelope = (1 - progress) ** 2
                amplitude = int((2200 if note.pitch == 46 else 1800) * kit_gain)
            mix[offset + i] += int(signal * amplitude * velocity * envelope)
        return

    frequency = 440 * 2 ** ((max(0, min(127, note.pitch)) - 69) / 12)
    phase = 0.0
    detuned = 0.0
    step = frequency * _PREVIEW_TABLE_SIZE / rate
    detuned_step = step * 1.006
    if lane == 0:                     # melody
        if sound == "Glass Bell":
            amplitude, attack, release = 3000, .002, .13
        elif sound == "Soft Lead":
            amplitude, attack, release = 2500, .006, .08
        elif sound in ("Electric Guitar", "Clean Guitar"):
            amplitude, attack, release = 2400, .004, .16
        elif sound in ("Digital Synth", "Rave Lead", "Dubstep Growl"):
            amplitude, attack, release = 2700, .003, .09
        else:
            amplitude, attack, release = 2850, .002, .10
    elif lane == 1:                   # chords
        amplitude, attack, release = 1050, .045, .18
    else:                             # 808
        amplitude, attack, release = (7000, .004, .10)
        if sound == "Short Sub":
            amplitude, release = 5600, .055

    attack_samples = max(1, int(rate * attack))
    release_samples = max(1, int(rate * release))
    for i in range(length):
        phase += step
        detuned += detuned_step
        if i < attack_samples:
            attack_gain = (i + 1) / attack_samples
        else:
            attack_gain = 1
        release_gain = min(1, (length - i) / release_samples)
        envelope = attack_gain * release_gain
        sine_wave = _preview_wave(phase)
        if lane == 0:
            if sound == "Glass Bell":
                signal = (sine_wave + .25 * _preview_wave(phase * 2) +
                          .12 * _preview_wave(phase * 3))
            elif sound == "Soft Lead":
                signal = .55 * _preview_wave(phase, "saw") + .45 * sine_wave
            elif sound in ("Electric Guitar", "Clean Guitar"):
                signal = .62 * _preview_wave(phase, "triangle") + .28 * sine_wave + .10 * _preview_wave(phase * 2)
            elif sound in ("Digital Synth", "Rave Lead", "Dubstep Growl"):
                signal = .68 * _preview_wave(phase, "saw") + .22 * _preview_wave(detuned) + .10 * sine_wave
                if sound == "Dubstep Growl":
                    signal *= .45 + .55 * _preview_wave(phase / 8, "triangle")
            else:
                signal = sine_wave + .16 * _preview_wave(phase * 2)
        elif lane == 1:
            if sound == "Dark Chords":
                signal = (.70 * sine_wave + .18 * _preview_wave(phase, "triangle") +
                          .12 * _preview_wave(phase * 2))
            elif sound == "Wide Pad":
                signal = (.52 * sine_wave + .28 * _preview_wave(detuned) +
                          .16 * _preview_wave(phase, "triangle"))
            elif sound in ("Dream Pad", "Supersaw Pad", "Techno Stab"):
                signal = .44 * _preview_wave(phase, "saw") + .33 * _preview_wave(detuned) + .23 * sine_wave
                if sound == "Techno Stab":
                    signal *= 1 - .40 * (i / max(1, length))
            elif sound in ("Electric Piano", "Guitar Chords"):
                signal = .68 * sine_wave + .20 * _preview_wave(phase * 2) + .12 * _preview_wave(phase, "triangle")
            else:
                signal = .78 * sine_wave + .24 * _preview_wave(detuned)
        else:
            if sound in ("Saturated 808", "Nasty 808"):
                signal = .82 * sine_wave + .30 * _preview_wave(phase * 2)
                signal = max(-1, min(1, signal * (1.55 if sound == "Nasty 808" else 1.35)))
            elif sound in ("Reese Bass", "Wobble Bass"):
                signal = .54 * _preview_wave(phase, "saw") + .34 * _preview_wave(detuned) + .12 * sine_wave
                if sound == "Wobble Bass":
                    signal *= .40 + .60 * _preview_wave(phase / 10, "triangle")
            else:
                signal = sine_wave
                if sound == "Short Sub":
                    signal *= 1 - .35 * (i / max(1, length))
        mix[offset + i] += int(signal * amplitude * velocity * envelope)


def _write_preview_mix(stream, mix):
    from array import array
    import sys
    frames = array("h")
    for sample in mix:
        sample = int(sample * .78)
        frames.append(max(-32768, min(32767, sample)))
    if sys.byteorder != "little":
        frames.byteswap()
    stream.writeframes(frames.tobytes())


def render_preview_wav(path, key, bpm, loops, plan, sound_names=None,
                       sample_paths=None, loader=None, drum_paths=None, cancel=None):
    """Render the same bar/part timeline used by the MIDI export to a WAV."""
    from array import array
    import wave
    if key not in KEYS or not isinstance(bpm, int) or not 40 <= bpm <= 240:
        raise ValueError("Choose a valid minor key and tempo for the preview.")
    validate_plan(plan)
    sound_names = normalize_sounds(sound_names)
    if sample_paths is None:
        sample_paths = (None,) * len(PARTS)
    elif isinstance(sample_paths, dict):
        sample_paths = tuple(sample_paths.get(part) for part in PARTS)
    else:
        sample_paths = tuple(sample_paths)
    if len(sample_paths) != len(PARTS):
        raise ValueError("Choose at most one custom WAV for each part.")
    loader = loader or load_preview_sample
    samples = [loader(p) if p else None for p in sample_paths]
    kit = {int(k): loader(p) for k,p in (drum_paths or {}).items() if p}
    source_bars = {}
    for index, part in enumerate(PARTS):
        bars = [[] for _ in range(4)]
        for note in loops[part]:
            bars[(note.start // BAR) % 4].append(note)
        source_bars[index] = bars

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ticks_to_samples = 60 * PREVIEW_RATE / (bpm * PPQ)
    total_bars = sum(section.bars for section in plan)
    with wave.open(str(path), "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(PREVIEW_RATE)
        global_bar = 0
        for section in plan:
            for _ in range(section.bars):
                if cancel is not None and cancel.is_set():
                    raise InterruptedError("Preview stopped.")
                start_sample = round(global_bar * BAR * ticks_to_samples)
                end_sample = round((global_bar + 1) * BAR * ticks_to_samples)
                mix = array("i", [0]) * max(1, end_sample - start_sample)
                phase = global_bar % 4
                for lane, enabled in enumerate(section.parts):
                    if not enabled:
                        continue
                    for note in source_bars[lane][phase]:
                        offset = round((note.start % BAR) * ticks_to_samples)
                        length = max(1, round(note.duration * ticks_to_samples))
                        _preview_note(mix, offset, length, note, lane,
                                      sound_names[lane], start_sample + note.start,
                                      kit.get(note.pitch, samples[lane]) if lane == 2 else samples[lane])
                _write_preview_mix(stream, mix)
                global_bar += 1
    return path


def render_parts(key, bpm, loops, plan, major=False):
    """One aligned MIDI per audible channel, with no instrument changes."""
    validate_plan(plan)
    return {part: build_midi(key, bpm, part=part, loops=loops, plan=plan, major=major)
            for index, part in enumerate(PARTS) if any(s.parts[index] for s in plan)}


def fl_event(tag, data):
    length = len(data)
    out = bytearray([tag])
    while length >= 128:
        out.append(128 | (length & 127))
        length >>= 7
    out.append(length)
    return bytes(out) + data


def fl_string(tag, value):
    return fl_event(tag, (value + "\0").encode("utf-16le"))


def layout(plan):
    """Place clips on the shared bar grid. Partial phrases keep their original phase."""
    validate_plan(plan)
    start, seq, clips, markers = 0, {}, [], []
    for sec in plan:
        markers.append((start, sec.name))
        end = start + sec.bars
        while start < end:
            phase = start % 4
            span = min(4 - phase, end - start)
            for lane, enabled in enumerate(sec.parts):
                if enabled:
                    spec = (lane, phase, span)
                    seq[spec] = None
                    clips.append((start, lane, spec))
            start += span
    return sorted(seq), sorted(clips, key=lambda x: (x[0], -x[1])), markers


def fl_notes(notes, lane, phase, bars, sound_names=None):
    """Map the 480 PPQ score to the 96 PPQ used by this FL session."""
    sound_names = normalize_sounds(sound_names)
    events = []
    for n in notes:
        at = n.start - phase * BAR
        if not 0 <= at < bars * BAR:
            continue
        if not (0 <= n.pitch <= 127 and 1 <= n.velocity <= 127 and
                n.duration > 0 and at + n.duration <= bars * BAR):
            raise ValueError("A note extends outside its pattern.")
        events.append((at // 5, n.pitch, max(1, n.duration // 5), n.velocity))
    if not events:
        raise ValueError("Missing notes for " + sound_names[lane])
    return b"".join(struct.pack("<IHHIHH8B", tick, 0x4000, lane, dur, key, 0,
                      120, 0, 0, CHANNELS[lane] - 1, 64, vel, 128, 128)
                    for tick, key, dur, vel in sorted(events, key=lambda e: (e[0], -e[1])))


def load_template(path=TEMPLATE):
    import hashlib
    with Path(path).open("rb") as f:
        template = f.read(69502)
    if hashlib.sha256(template).hexdigest() != TEMPLATE_SHA:
        raise ValueError("The clean template has changed. Use Export MIDI or restore the original template.")
    return template


def make_project(template, name, bpm, loops, plan, sound_names=None):
    """Make a new native project, never editing the source or the open project."""
    import hashlib
    sound_names = normalize_sounds(sound_names)
    if hashlib.sha256(template).hexdigest() != TEMPLATE_SHA:
        raise ValueError("Unexpected FL project version. The original has not been touched.")
    if not isinstance(bpm, int) or not 40 <= bpm <= 240:
        raise ValueError("Use a tempo between 40 and 240 BPM.")
    specs, clips, markers = layout(plan)
    ids = {key: idx for idx, key in enumerate(specs, 1)}
    tempo = struct.pack("<I", 1000 * bpm)
    patterns, labels, playlist, cues = (bytearray() for _ in range(4))
    # The source has a single tempo initialization at the beginning of pattern 1.
    # Store the tempo in the project instead, including for sections with a silent lead.
    for spec, pat in ids.items():
        lane, phase, span = spec
        first = struct.pack("<BH", 65, pat)
        patterns.extend(first + fl_event(224, fl_notes(
            loops[PARTS[lane]], lane, phase, span, sound_names)))
        label = f"{PART_LABELS[lane]}: {sound_names[lane]}"
        if span != 4:
            label += f"  [{phase + 1}-{phase + span}]"
        labels.extend(first + fl_string(193, label))
        labels.extend(template[13319:13334] + template[13365:13431])
    for num, (bar, lane, spec) in enumerate(clips, 1):
        playlist.extend(struct.pack("<IHHII18I", bar * 384, 0x5000,
            0x5000 + ids[spec], spec[2] * 384, 499 - lane,
            0x400078, 0x80806440, 0xffffffff, 0xffffffff, num,
            0, 0, 0, 0, 0, 0, 0, 0, 0x3ff00000, 0, 0xffffffff, 0, 0))
    for bar, label in markers:
        cues.extend(struct.pack("<BI", 148, bar * 384) + template[24112:24128] + fl_string(205, label))
    # Offsets refer only to the pinned, byte-identical FLP. Set SONG mode,
    # replace pattern and arrangement data, and keep the four FLEX channels.
    out = bytearray(template[:129] + tempo + template[133:137] + b"\x01" +
                    template[138:206] + fl_string(231, name) + template[280:287])
    out.extend(patterns)
    out.extend(template[9619:13242])
    out.extend(labels)
    out.extend(template[13431:24105])
    out.extend(fl_event(233, playlist))
    out.extend(cues)
    out.extend(template[24197:])
    struct.pack_into("<I", out, 18, len(out) - 22)
    return bytes(out)


def clean_export(key, bpm, loops, plan, kind, library=CLEAN_LIBRARY, source=TEMPLATE,
                 sound_names=None, sample_paths=None, metadata=None, major=False):
    """Write each take to its own new directory. Publish the FLP last."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,42}", kind):
        raise ValueError("Choose a valid groove.")
    sound_names = normalize_sounds(sound_names)
    template = load_template(source)
    parts = render_parts(key, bpm, loops, plan, major)
    bars = sum(s.bars for s in plan)
    base = f"Flynn_{kind}_{key}{'maj' if major else 'm'}_{bpm}_{bars}bars"
    raw = make_project(template, base, bpm, loops, plan, sound_names)
    library = Path(library)
    library.mkdir(parents=True, exist_ok=True)
    for count in range(1,10000):
        tag = base if count == 1 else f"{base}_{count:02d}"
        folder = library / tag
        try:
            folder.mkdir()
            break
        except FileExistsError:
            continue
    else:
        raise ValueError("Choose a new idea number.")
    out = folder / (tag + ".flp")
    midi = folder / "MIDI"
    midi.mkdir()
    for i, name in enumerate(PARTS, 1):
        if name in parts:
            with (midi / f"{i:02d} {safe_sound_filename(sound_names[i-1])}.mid").open("xb") as f:
                f.write(parts[name])
    with out.open("xb") as f:
        f.write(raw)
    if out.read_bytes() != raw:
        raise OSError("Could not verify the new project.")
    record = dict(metadata or {})
    record.setdefault("application", "Flynn's Studio AI")
    record.setdefault("version", "0.7")
    record["sound_choices"] = dict(zip(PART_LABELS, sound_names))
    if sample_paths is not None:
        custom = {}
        for index, path in enumerate(sample_paths):
            if path:
                custom[PART_LABELS[index]] = {
                    "path": str(Path(path).resolve()),
                    "preview": "WAV one-shot. A note and octave in the filename set the root. Default C4.",
                }
        if custom:
            record["custom_samples"] = custom
            record.setdefault("handoff", {})["custom_sample_files"] = (
                "Selected local paths are recorded for manual FL Studio replacement; "
                "files are not copied into the FLP.")
    record["arrangement"] = arrangement_metadata(plan)
    record["files"] = {
        "fl_project": out.name,
        "midi_folder": midi.name,
        "midi_parts": [path.name for path in sorted(midi.glob("*.mid"))],
    }
    record["fl_studio_template"] = {
        "source": Path(source).name,
        "sha256": TEMPLATE_SHA,
        "arbitrary_samples_embedded": False,
        "selection_delivery": "Pattern labels, MIDI filenames and this JSON metadata",
    }
    write_json(folder / (tag + ".json"), record)
    return out

