# Flynn Studio AI v1.1

**Developed by In Like Flynn.** Flynn Studio AI is a digital audio workstation (DAW) assistant. This repository contains the Windows desktop source and an Android alpha prototype. Download the [Android APK](android/downloads/FlynnStudioAI-v1.1-Android-alpha.apk), or see the [Android notes](android/README.md).

A four-part Windows arranger for making original MIDI ideas and trying them with local WAV sounds. This build uses Python's standard library, Tk, and Windows audio. It runs locally without an API key. The composition engine uses music theory and seeded variation.

## Start

Open **Flynn Studio AI 1.1** on the desktop, or run the following from this folder with Python 3.15 on Windows.

```powershell
python .\FlynnStudioAI_v11.py
```

1. Set a style, key, scale, BPM and idea number. **New beat** changes the whole idea. The four chords appear under these controls.
2. Use **Randomize** on one row. **Solo** plays that part for four bars. **Undo** backs up one pattern change on that row, up to 32 changes. **Edit kit** lets you roll a kick, snare, closed hat, open hat or crash independently.
3. Use the sound drop-down for a built-in tone or **WAV** for a local sample. Search the entire library by name, filter by group or add a folder. Choose a target, preview, then use the sound. A WAV assigned to a drum replaces just that hit. Selecting another built-in drum kit clears its custom hits.
4. **Arrange** accepts section descriptions and presets. Build the arrangement, click cells to switch parts on or off, and choose **Use arrangement**. **Play loop** previews four bars with all four parts. **Play song** follows the arrangement.
5. **Export MIDI** writes the full arrangement. **More exports** offers a single part, a WAV mix, a four-genre sampler and a native FL project. Use fresh names to keep previous takes. Export before closing the app or changing the key, scale, style or idea. Those changes reset variations.

## Sound library

The app reads the existing 1.0 release's sound library where present. Added folders are saved in a local settings file. No samples are copied into the release. WAV playback supports common PCM and floating-point formats. Filenames with a root such as A3 or C#4 control pitch shifting. The default root is C4. Samples are played as one-shots. Long recordings do not automatically follow the project tempo.

## Reference

Use a saved title or video URL, a label such as **F minor 142 BPM piano 808**, or your own local WAV. Choose key, tempo and instrument families independently. Verify estimates by ear, especially half-time and double-time tempos. Instrument tags select an approximate built-in sound per lane. The waveform analyzer offers broad bass or drum hints. It does not isolate stems.

**Get title** requests title metadata from YouTube for a valid video ID. It does not retrieve audio. A title with no musical tags needs a local WAV or manually entered traits. Reference profiles stay on this computer. Changing the reference key or scale regenerates the underlying idea. Tempo and sound changes alone keep the notes.

## Export details

- The default export folder is **FlynnStudioAI / Beats v1.1** under the Windows user folder.
- MIDI stores performance data. The local JSON next to an export records musical settings, selected sample paths and pattern data. It may contain private paths.
- Native FL project creation requires the original matching clean template from version 0.6. The template supplies its existing instruments. Replace sounds in FL Studio using the recorded paths or export the preview WAV to hear custom sounds. The WAV is a 12 kHz mono preview mix.
- Legacy imports accept four matching Flynn v0.2 MIDI parts. Harmony is estimated for those parts.

## Verification and privacy

See [RESEARCH.md](RESEARCH.md) for the variation matrix, regression tests and known limitations. Run `python -B -m unittest -v` in this directory. No DAW or sample packs are required for the automated unit tests.

The local Git history is limited to source, documentation and tests. Keep recordings, sample packs, project files, generated material, profiles and local settings private. This public repository contains source, documentation, and tests only. A distribution license has not yet been selected.
