"""Regression for the fifth of a diminished chord in generated bass parts."""
import unittest
import flynn_core as core

class ScaleTest(unittest.TestCase):
    def test_generated_pitches(self):
        for key in core.KEYS:
            for scale in (core.SCALE, (0, 2, 4, 5, 7, 9, 11)):
                for style in core.STYLES:
                    for seed in (1, 25, 73, 219, 808, 7777, 49883, 999999):
                        with self.subTest(key=key, scale=scale, style=style, seed=seed):
                            loops = core.generate_idea(key, seed, style, scale)
                            for lane in (0, 1, 3):
                                for note in loops[core.PARTS[lane]]:
                                    self.assertIn((note.pitch - core.KEYS.index(key)) % 12, scale)

if __name__ == '__main__':
    unittest.main()
