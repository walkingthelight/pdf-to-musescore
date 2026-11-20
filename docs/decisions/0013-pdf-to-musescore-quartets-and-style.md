# 0013: pdf-to-musescore TTBB quartet presets and standard style

Date: 2026-11-20. Status: accepted.

## Decision
- **Quartet presets** (`scorekit/quartets.py`, from the TTBB Instrument Cheat Sheet, concert pitch): `sax` = Smooth Sax Choir (default), `brass` = Velvet Brass Choir, `chamber` = Chamber String & Reed Choir. Chosen at the start with `init NAME PDF --quartet brass` (also on `batch`), changed later with `quartet NAME brass`; nothing given means sax. Instruments are score data, not MuseScore style data, so a preset sets each vocal part's name, abbreviation and General MIDI program (the sound).
- **Mapping.** Four vocal staves: one instrument per staff (Tenor 1, Tenor 2, Baritone, Bass). Two staves (the usual TTBB layout): the top staff is named for both tenor instruments and plays the Tenor 1 sound; the bottom staff is named for both low instruments and plays the Bass sound. Other counts stay "Voice".
- **Standard style on every conversion** (`render.DEFAULT_STYLE`): empty staves hidden, multi-measure rests from 2 consecutive empty measures, plus the wider lyric spacing of the previous change.

## Consequences
- Partial scores (ADR 0012) now hide all-rest staves too, so a fully skipped score collapses to one multi-measure rest on one staff; the red SKIPPED note and the change log still say what was skipped.
- Sax and brass parts are written at concert pitch (no transposition), as the cheat sheet does.
- Flugelhorn has no General MIDI program (trumpet is used); Euphonium uses tuba; Viola Section uses String Ensemble.
