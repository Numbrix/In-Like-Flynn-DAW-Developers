# Flynn Studio AI 1.1 | Variation and sound library checks

## What does Randomize change?

The central question is whether a producer can replace one pattern without losing the rest of a four-bar idea. For example, changing an open hat should preserve every existing kick, snare, bass, chord and melody event. A missing open hat can be added to a sparse kit.

An event consists of its start tick, MIDI pitch, duration and velocity. The test compares all four values. It also checks the original input after the operation so an accidental in-place edit cannot hide a change.

## Reproduce the checks

Open a terminal in the folder containing `flynn_core.py`, `flynn_variations.py`, `flynn_samples.py` and `test_variations.py`. Use the Python interpreter that runs the app.

```sh
python -B -m unittest -v test_variations
```

The suite uses the Python standard library. It requires no audio device, DAW, downloaded songs or sample packs. The library check writes a small temporary folder and removes it when the test finishes.

Five test methods run. The generated-idea test uses subtests, so a passing summary reports **five tests**, including **2,808 variation cases** inside one method. A failure in that method identifies the key, style, scale, lane and optional drum pitch. Record the app revision and Python version when comparing results.

## Test matrix

Each case starts from the same unmodified idea for its key, style and scale. The original idea seed is **808**. The variation seed is **223**.

| Variable | Values | Count |
| --- | --- | ---: |
| Tonic | Each chromatic pitch class from C through B | 12 |
| Style | All style choices, including Surprise me | 13 |
| Scale | Natural minor and major | 2 |
| Whole lane | Melody, chords, drums or 808 bass | 4 |
| Individual drum | Kick 36, snare 38, closed hat 42, open hat 46 or crash 49 | 5 |

Each of the 312 starting combinations has nine independent targets. This yields 1,248 whole-lane checks and 1,560 individual-drum checks. Surprise me resolves to one of the other styles, so the case count measures settings coverage. Different settings can produce the same musical material.

### What a pass establishes

- Repeating the same operation with the same inputs produces identical events. The selected part changes for these seeds. A separate check varies the seed and compares melody pitch and timing, so velocity-only differences cannot satisfy it.
- Unselected lanes keep their events and order. For a single drum, all other drum events match after sorting, including repeated hits. The test checks bounds on newly generated events only.
- Each generated pitch and velocity fits MIDI. Durations are positive. Each new note ends no later than the next bar line, including the final loop boundary.
- Pitched parts stay in the chosen scale. Chord attacks contain the expected triad, bass notes use its root in any octave, and melody attacks on beats one and three use chord tones. Other melody attacks can include passing notes.

The engine reconstructs the generated progression from the original idea seed and style. The tests use that progression to calculate expected pitch classes. A defect shared by the progression lookup and generator could escape this check. Imported MIDI has no original seed. The engine estimates harmony from sustained chord tones, bass and available melody. A separate fixture checks a change from C minor to F minor halfway through a bar. Sparse voicings, chromatic harmony, pedal tones and arpeggios can still give ambiguous results.

## Regression case for open hats

In EDM, the last open hat can start at tick 1,680 of a 1,920-tick bar. Just 240 ticks remain. Previously the generated duration could reach 300 ticks and carry up to 60 ticks into the next bar. New durations are capped at the remaining space in the bar. The focused test checks all four late attacks, including the three internal boundaries that a loop-end check alone would miss.

```sh
python -B -m unittest -v test_variations.VariationTests.test_edm_open_hat_stops_at_bar_line
```

This check measures MIDI note length. A sample player can let a cymbal tail ring after note-off.

## Synthetic WAV check

The test creates two folders containing files with the same name, an overlapping scan root and a deliberately incomplete WAV. The scan should keep both distinct paths, count the overlap once and find just the requested kick when filtered by folder. An incomplete file remains discoverable by extension and should give a clear decode error when opened.

Each valid fixture contains a short, known sequence of unsigned 8-bit sample values at 8 kHz. Decoding 50 milliseconds at 16 kHz should produce 800 mono samples. The test verifies the first five values to catch offset, scaling and interpolation errors. This small fixture does not measure large-library speed, cover every codec or verify sound-card playback.

## Listening and feedback

Keep the tempo, sounds, level and arrangement fixed. Audition the original and one variation in both orders, first solo and then with the full mix. Note the bar and beat where the change helps or hurts the groove. For bass, listen for alignment with the kick. For melody, listen for a convincing return to the chord after passing notes. Check that Undo brings the original part back.

For a reproducible report, give the app and Python versions, style, tonic, scale, tempo, idea seed, variation seed if known, target and a short description of expected and actual behavior. For library problems include format, bit depth, channel count, sample rate and approximate folder size. Use invented folder names and synthetic files when sharing examples. Keep personal paths, recordings, third-party sample packs, project files and unedited logs private.

Passing the automated checks establishes these specific structural properties. Timing feel, arrangement quality, sample choice, export behavior and DAW playback still need separate listening or integration checks.
