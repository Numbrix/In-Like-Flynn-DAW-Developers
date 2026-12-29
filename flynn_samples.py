"""Flynn Studio AI • local sample browser and bounded WAV preview reader.

Indexing examines paths only. Decode on demand, never while scanning a pack.
"""
from array import array
from collections import Counter
from math import isfinite
import os
from pathlib import Path
import re
import struct
import sys
from typing import NamedTuple
from unicodedata import normalize


GROUPS = ("Melody", "Chords", "808", "Kick", "Snare", "Clap", "Hi-hat",
          "Percussion", "FX", "Loops", "Other")
_DRUMS = GROUPS[3:8]
_RULES = tuple((name, re.compile(r"\b(?:" + pattern + r")\b")) for name, pattern in (
    ("Loops", r"loops?|breakbeats?|breaks|backings?|stems?"),
    ("Hi-hat", r"(?:(?:open|closed?) ?)?(?:hi ?|high ?)?hats?|hhs?|oh|ch|hhc|hho"),
    ("Clap", r"(?:hand ?)?claps?|clp|cp"),
    ("Snare", r"snares?|snr|sn|sd|rim ?shots?|rims?|sidesticks?"),
    ("Kick", r"kicks?|bd|bass ?drums?|kik"),
    ("808", r"808s?|subs?|sub ?bass(?:es)?|bass(?:es)?|reese|basses"),
    ("Percussion", r"percs?|percussions?|shakers?|cymbals?|crash(?:es)?|rides?|toms?|"
                   r"sticks?|congas?|bongos?|tambourines?|cowbells?|drums?|kicksnare"),
    ("FX", r"s?fx|effects?|risers?|sweeps?|noises?|impacts?|transitions?|ambien[ct]e?|"
           r"textures?|foley|scratches?|vocals?|vox|chants?"),
    ("Chords", r"chords?|pads?|strings?|choirs?|organs?|keys?|pianos?|rhodes|stabs?"),
    ("Melody", r"melod(?:y|ic|ies)|leads?|plucks?|synths?|flutes?|bells?|guitars?|"
               r"arps?|brass|horns?|mallets?|violins?|winds?|sax(?:ophone)?s?"),
))
_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Za-z])(?=\d)|(?<=\d)(?=[a-zA-Z])")
_SPLIT = re.compile(r"[\W_]+")


def sample_group(path):
    """Prefer a specific filename, then look up through the enclosing pack."""
    p = Path(path)
    for part in (p.stem, *reversed(p.parts[:-1])):
        text = _SPLIT.sub(" ", _CAMEL.sub(" ", part).casefold())
        for group, pattern in _RULES:
            if pattern.search(text):
                return group
    return "Other"


def _fold(text):
    return normalize("NFKC", str(text)).casefold().replace("\\", "/")


class Library:
    def __init__(self, paths, errors=()):
        self.paths = tuple(sorted(paths, key=lambda p: (p.name.casefold(), str(p).casefold())))
        self.errors = tuple(errors)
        self._rows = tuple((p, _fold(p), sample_group(p)) for p in self.paths)
        self.group_counts = Counter(g for _, _, g in self._rows)

    def search(self, query="", group=None, limit=None):
        """Return paths. Match every search word in any order, including folders."""
        terms = _fold(query or "").split()
        group = _fold(group or "").strip()
        accepted = None if group in ("", "all", "all sounds", "all samples") else (
            _DRUMS if group == "drums" else tuple(g for g in GROUPS if g.casefold() == group))
        found = []
        for path, text, label in self._rows:
            if limit is not None and len(found) >= limit:
                break
            if accepted is not None and label not in accepted:
                continue
            if all(word in text for word in terms):
                found.append(path)
        return found


def scan_library(roots):
    """Recursively index WAV/WAVE packs, retaining nested and duplicate basenames.

    A root may be a folder or a single file. Overlapping roots never double-count
    one path. Never follow directory links or junctions inside an imported pack.
    """
    if isinstance(roots, (str, os.PathLike)):
        roots = [roots]
    todo = [Path(p).expanduser().absolute() for p in roots if p]
    seen, files, errors = set(), {}, []

    def add(path):
        if path.suffix.casefold() in (".wav", ".wave") and not path.name.startswith("._"):
            files[path] = None

    while todo:
        root = todo.pop()
        if root in seen:
            continue
        seen.add(root)
        try:
            if root.is_file():
                add(root)
                continue
            with os.scandir(root) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if not getattr(entry, "is_junction", lambda: False)():
                                todo.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            add(Path(entry.path))
                    except OSError as exc:
                        errors.append(str(exc))
        except OSError as exc:
            errors.append(str(exc))
    return Library(files, errors)


class SampleInfo(NamedTuple):
    rate: int
    channels: int
    bits: int
    frames: int
    format: str

    @property
    def duration(self):
        return self.frames / self.rate


def _header(f):
    """Read fmt + data; skip metadata, accounting for the RIFF odd-byte pad."""
    size = os.fstat(f.fileno()).st_size
    signature = f.read(12)
    if signature[:4] not in (b"RIFF", b"RF64") or signature[8:] != b"WAVE":
        raise ValueError("Missing RIFF/WAVE header")
    fmt = data = large_size = None
    for _ in range(4096):
        chunk = f.read(8)
        if len(chunk) != 8:
            break
        name, length = struct.unpack("<4sI", chunk)
        start = f.tell()
        if name == b"data" and length == 0xffffffff and large_size is not None:
            length = large_size
        if start + length > size:
            raise ValueError("Truncated WAV chunk")
        if name == b"fmt ":
            fmt = f.read(min(length, 40))
        elif name == b"ds64" and length >= 16:
            large_size = struct.unpack_from("<Q", f.read(16), 8)[0]
        elif name == b"data" and length:
            data = start, length
        if fmt is not None and data is not None:
            break
        f.seek(start + length + (length & 1))
    if not fmt or len(fmt) < 16 or not data:
        raise ValueError("Missing audio data or format chunk")
    codec, channels, rate, _, stride, bits = struct.unpack_from("<HHIIHH", fmt)
    if codec == 0xfffe:
        if (len(fmt) < 40 or struct.unpack_from("<H", fmt, 16)[0] < 22
                or fmt[28:40] != bytes.fromhex("00001000800000aa00389b71")):
            raise ValueError("Invalid or unsupported extensible WAV header")
        codec = struct.unpack_from("<I", fmt, 24)[0]
    if codec == 1 and bits in (8, 16, 24, 32):
        tag = "PCM"
    elif codec == 3 and bits in (32, 64):
        tag = "Float"
    else:
        raise ValueError(f"Unsupported WAV codec {codec}, {bits} bits. Export as PCM or float WAV.")
    if not (1 <= channels <= 32 and 1 <= rate <= 768000 and stride == channels * (bits // 8)):
        raise ValueError("Invalid WAV channel count, sample rate or frame size")
    start, length = data
    frames = length // stride
    if not frames:
        raise ValueError("WAV has no complete frames")
    return SampleInfo(rate, channels, bits, frames, tag), start, stride


def sample_info(path):
    """Inspect a file without loading the audio. Duration is in seconds."""
    try:
        with open(path, "rb") as f:
            return _header(f)[0]
    except (OSError, ValueError, struct.error) as exc:
        raise ValueError(f"{Path(path).name}: {exc}") from exc


def _mono(raw, info):
    if info.bits == 24:
        samples = array("i", (((raw[i] | raw[i+1] << 8 | raw[i+2] << 16) ^ 0x800000)
                              - 0x800000 for i in range(0, len(raw), 3)))
    elif info.bits == 8:
        samples = raw
    else:
        code = (("f" if info.bits == 32 else "d") if info.format == "Float"
                else ("h" if info.bits == 16 else "i"))
        samples = array(code, raw)
        if sys.byteorder != "little":
            samples.byteswap()
    n = info.channels
    gain = 1.0 / n if info.format == "Float" else 1.0 / (n * (1 << (info.bits - 1)))
    bias = 128 * n if info.bits == 8 else 0
    if n == 1:
        values = samples
    elif n == 2:
        values = (samples[i] + samples[i+1] for i in range(0, len(samples), 2))
    else:
        values = (sum(samples[i:i+n]) for i in range(0, len(samples), n))
    if info.format == "Float":
        return array("f", (max(-1.0, min(1.0, v * gain)) if isfinite(v) else 0.0 for v in values))
    return array("f", ((v - bias) * gain for v in values))


def read_sample(path, rate=None, max_seconds=10.0):
    """Read a bounded mono float preview. Native rate if omitted. Errors are ValueError.

    Cap raw reads at 32 MiB and both input and output at four million frames.
    Samples are normalized to full scale, preserving recorded relative volume.
    """
    try:
        with open(path, "rb") as f:
            info, start, stride = _header(f)
            target = info.rate if rate is None else int(rate)
            if not (1 <= target <= 768000 and isfinite(max_seconds) and max_seconds > 0):
                raise ValueError("Invalid output rate or preview duration")
            frames = min(info.frames, max(1, int(info.rate * min(max_seconds, 600))),
                         32 * 1024**2 // stride, 4_000_000)
            f.seek(start)
            raw = f.read(frames * stride)
            if len(raw) != frames * stride:
                raise ValueError("Incomplete audio data")
        mono = _mono(raw, info)
        if target == info.rate:
            return mono
        count = min(4_000_000, max(1, round(frames * target / info.rate)))
        step = info.rate / target
        result = array("f")
        for i in range(count):
            pos = i * step
            left = int(pos)
            if left >= frames - 1:
                result.append(mono[-1])
            else:
                result.append(mono[left] + (mono[left+1] - mono[left]) * (pos - left))
        return result
    except (OSError, ValueError, struct.error, OverflowError) as exc:
        raise ValueError(f"{Path(path).name}: {exc}") from exc
