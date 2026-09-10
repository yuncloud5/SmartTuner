# Guitar-TECHS P1 amplifier-microphone chord holdout

Derived subset of **Guitar-TECHS**, an electric guitar dataset released for
ICASSP 2025. Only the files listed in `dataset_metadata.json` were extracted;
the upstream archives are not stored in this repository.

## Source and licence

| Field | Value |
| --- | --- |
| Dataset | Guitar-TECHS: An Electric Guitar Dataset Covering Techniques, Musical Excerpts, Chords and Scales Using a Diverse Array of Hardware |
| Source | <https://zenodo.org/records/14963133> (Zenodo record `14963133`, parent `14963132`, version `v1`) |
| Published | 2025-04-06 |
| DOI | 10.1109/ICASSP49660.2025.10887996 |
| Licence | CC BY 4.0 |
| Origin archive | `P1_chords.zip`, 981741162 bytes, md5 `be9ef8bbdceb1912d565254e607a6d94` |
| Website | <https://guitar-techs.github.io/> |

Cite the upstream paper when using this data:

> Pedroza, Hegel, et al. "Guitar-TECHS: An Electric Guitar Dataset Covering
> Techniques, Musical Excerpts, Chords and Scales Using a Diverse Array of
> Hardware." *ICASSP 2025 - 2025 IEEE International Conference on Acoustics,
> Speech and Signal Processing (ICASSP)*. IEEE, 2025.

## What the subset contains

Eight amplifier-microphone performances, each paired with a synchronized MIDI
label file:

- `micamp_Set{1..4}_{maj,min}.wav` — 48 kHz mono PCM 16-bit, 152 seconds each.
- `midi_Set{1..4}_{maj,min}.mid` — format 1, 960 ticks per quarter, one tempo
  event, note-on events on several channels.

`Set1` through `Set4` are the upstream string-group voicings (Set1 = strings
1,2,3; Set2 = 2,3,4; Set3 = 3,4,5; Set4 = 4,5,6). The `maj` and `min` files
carry the major and minor quality families respectively.

## Reproducing and verifying

Audio and MIDI files are intentionally not tracked. Re-download
`P1_chords.zip` from the source record, extract the eight pairs into this
directory, then regenerate and check the index:

```powershell
cd Backend
python scripts/prepare_guitar_techs_metadata.py --dataset-root ../experiments/datasets/guitar-techs-14963133-p1-holdout --overwrite
```

The script fails if the file count, the `micamp_SetN_{maj,min}.wav` naming, the
48 kHz mono format, or the agreement between MIDI span and audio duration is
violated. Every generated `audio_sha256` and `midi_sha256` must match
`dataset_metadata.json`.

## Requirements before evaluating against this holdout

1. **Declared misalignment.** Upstream states that signals may be misaligned
   against the MIDI labels by up to 100 ms. Frame-level scoring must apply an
   alignment correction and record the offset used.
2. **MIDI is per string, not per chord.** Note-on events arrive in quick
   succession as the strings are struck, so simultaneous-onset grouping does
   not recover chord spans. A chord segmentation policy must be defined,
   documented, and reviewed before this holdout is used.
3. **No schema-valid `manifest.csv` yet.** `app/evaluation/manifest.py`
   accepts only canonical chord labels from `CHORD_LABELS` and the splits
   `development`, `test`, `acceptance`. Producing that manifest requires the
   segmentation policy above.

## Known limitations

- **Single performer.** This subset covers player P1 only. It is a
  cross-hardware and cross-corpus holdout relative to GuitarSet, but it does
  not by itself satisfy the cross-performer requirement.
- **Narrow quality range.** Only major and minor are included; augmented,
  diminished, and the seventh-chord families are excluded.
- **One microphone perspective.** Only the amplifier-microphone signal is
  present; direct input, egocentric, and exocentric captures are excluded.
- **Electric guitar through an amplifier.** The recording chain differs from
  the acoustic and direct-input material used in earlier evaluation stages.
