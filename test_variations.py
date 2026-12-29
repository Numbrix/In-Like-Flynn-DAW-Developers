"""Deterministic checks for Flynn Studio AI. Run python -m unittest -v test_variations."""
import itertools
import tempfile
import unittest
import wave
from pathlib import Path

import flynn_core as core
import flynn_samples as samples
import flynn_variations as variations


MAJOR = (0, 2, 4, 5, 7, 9, 11)
MINOR = (0, 2, 3, 5, 7, 8, 10)
IDEA = 808
SEED = 223
MELODY, CHORDS, DRUMS, BASS = core.PARTS
HITS = (36, 38, 42, 46, 49)
TARGETS = [(i, None) for i in range(4)] + [(2, p) for p in HITS]


class VariationTests(unittest.TestCase):
    def check_bounds(self, notes):
        for n in notes:
            for value in (n.start, n.pitch, n.duration, n.velocity):
                self.assertIsInstance(value, int)
            self.assertTrue(0 <= n.pitch <= 127, n)
            self.assertTrue(1 <= n.velocity <= 127, n)
            self.assertTrue(0 <= n.start < 4 * core.BAR, n)
            self.assertTrue(0 < n.duration <= core.BAR - n.start % core.BAR, n)

    def check_harmony(self, part, notes, scale_pcs, degrees):
        self.assertEqual({n.start // core.BAR for n in notes}, set(range(4)))
        for bar, degree in enumerate(degrees):
            triad = {scale_pcs[(degree + i) % 7] for i in (0, 2, 4)}
            chord_attacks = {}
            for n in notes:
                if n.start // core.BAR != bar:
                    continue
                pc = n.pitch % 12
                self.assertIn(pc, scale_pcs)
                if part == BASS:
                    self.assertEqual(pc, scale_pcs[degree])
                elif part == MELODY and n.start % (core.PPQ * 2) == 0:
                    self.assertIn(pc, triad)
                elif part == CHORDS:
                    chord_attacks.setdefault(n.start, set()).add(pc)
            for event in chord_attacks.values():
                self.assertEqual(event, triad)

    def test_generated_matrix(self):
        count = 0
        for key, style, scale in itertools.product(core.KEYS, core.STYLES, (MINOR, MAJOR)):
            source = core.generate_idea(key, IDEA, style, scale)
            snapshot = {part: list(notes) for part, notes in source.items()}
            degrees = variations.progression(source, key, style, IDEA, scale)
            self.assertEqual(len(degrees), 4)
            pcs = [(core.KEYS.index(key) + s) % 12 for s in scale]
            for lane, pitch in TARGETS:
                count += 1
                selected = core.PARTS[lane]
                with self.subTest(key=key, style=style, scale=scale, lane=selected, hit=pitch):
                    args = (source, lane, key, SEED, style, IDEA, scale, pitch)
                    result = variations.vary(*args)
                    self.assertEqual(result, variations.vary(*args))
                    self.assertEqual(source, snapshot)
                    self.assertEqual(result.keys(), source.keys())
                    for part in source:
                        self.assertIsNot(result[part], source[part])
                        if part != selected:
                            self.assertEqual(result[part], snapshot[part])
                    changed = result[selected]
                    original = snapshot[selected]
                    if pitch is not None:
                        self.assertEqual(sorted(n for n in changed if n.pitch != pitch),
                                         sorted(n for n in original if n.pitch != pitch))
                        changed = [n for n in changed if n.pitch == pitch]
                        original = [n for n in original if n.pitch == pitch]
                    self.assertTrue(changed)
                    self.assertNotEqual(sorted(changed), sorted(original))
                    self.check_bounds(changed)
                    if selected != DRUMS:
                        self.check_harmony(selected, changed, pcs, degrees)
        self.assertEqual(count, 2808, "Update the documented matrix if supported inputs change.")

    def test_edm_open_hat_stops_at_bar_line(self):
        # Step 14 leaves two sixteenths. Prior versions could request up to 300 ticks.
        source = {p: [] for p in core.PARTS}
        result = variations.vary(source, 2, 'A', SEED, 'EDM', IDEA, MINOR, 46)
        tail = [n for n in result[DRUMS] if n.start % core.BAR == 14 * core.BAR // 16]
        self.assertEqual(len(tail), 4)
        self.check_bounds(tail)

    def test_imported_midbar_change(self):
        # Two simultaneous triads, each lasting half a bar, with no generator metadata.
        source = {p: [] for p in core.PARTS}
        half = core.BAR // 2
        pairs = [(0, (60, 63, 67)), (half, (65, 68, 72))]
        source[CHORDS] = [core.Note(tick, p, half, 82) for tick, chord in pairs for p in chord]
        result = variations.vary(source, 1, 'C', SEED, scale=MINOR)
        for tick, chord in pairs:
            actual = {n.pitch % 12 for n in result[CHORDS] if n.start == tick}
            self.assertEqual(actual, {p % 12 for p in chord})
        self.assertTrue(all(n.start + n.duration <= half for n in result[CHORDS] if n.start < half))

    def test_seed_changes_pattern(self):
        source = core.generate_idea('A', IDEA, 'Trap', MINOR)
        patterns = set()
        for seed in range(4):
            result = variations.vary(source, 0, 'A', seed, 'Trap', IDEA, MINOR)
            patterns.add(tuple((n.start, n.pitch) for n in result[MELODY]))
        self.assertGreater(len(patterns), 1)


class SyntheticLibraryTests(unittest.TestCase):
    def test_nested_search_and_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).absolute()
            # Same basename in different folders. Unsigned 8-bit silence and pulses.
            files = [root / pack / 'Hits' / 'Kick.WAV' for pack in ('North', 'South')]
            for file in files:
                file.parent.mkdir(parents=True)
                with wave.open(str(file), 'wb') as f:
                    f.setparams((1, 1, 8000, 0, 'NONE', 'not compressed'))
                    f.writeframes(bytes([128, 192, 64, 128]) * 200)
            broken = root / 'Broken.wave'
            broken.write_bytes(b'incomplete')
            library = samples.scan_library([root, files[0].parent])
            self.assertFalse(library.errors)
            self.assertCountEqual(library.paths, [*files, broken])
            self.assertEqual(library.search('north kick', 'Kick'), [files[0]])
            preview = samples.read_sample(files[0], rate=16000, max_seconds=.05)
            self.assertEqual(len(preview), 800)
            self.assertEqual(list(preview[:5]), [0, .25, .5, 0, -.5])
            with self.assertRaises(ValueError):
                samples.read_sample(broken)


if __name__ == '__main__':
    unittest.main()
