# 0013: pdf-to-musescore TTBB quartet presets and standard style

Date: 2026-11-20. Status: accepted.

## Decision
- **Quartet presets** (`scorekit/quartets.py`, from the TTBB Instrument Cheat Sheet, concert pitch): `sax` = Smooth Sax Choir (default), `brass` = Velvet Brass Choir, `chamber` = Chamber String & Reed Choir. Chosen at the start with `init NAME PDF --quartet brass` (also on `batch`), changed later with `quartet NAME brass`; nothing given means sax. Instruments are score data, not MuseScore style data, so a preset sets each vocal part's name, abbreviation and General MIDI program (the sound).
- **Mapping and labels (amended 2026-11-20).** Parts are labelled with the generic voice names T1, T2, B1, B2, so the score shows no instrument name and nothing is written transposed (concert pitch, in the PDF's key). Four vocal staves: T1, T2, B1, B2, one instrument each. Two staves (the usual TTBB layout): "T1/T2" with the Tenor 1 sound and "B1/B2" with the Bass sound. Other counts stay "Voice". The sound comes from the part's MusicXML `instrument-name` (an exact name MuseScore recognises, e.g. `Bari Sax`, `Violoncello`; checked on MuseScore 4.7) plus the General MIDI program; generic names alone make MuseScore guess the instrument from the program number and get several wrong (baritone sax became a quena, cello a baryton).
- **Standard style on every conversion** (`render.DEFAULT_STYLE`): empty staves hidden, multi-measure rests from 2 consecutive empty measures, plus the wider lyric spacing of the previous change.

## Consequences
- Partial scores (ADR 0012) now hide all-rest staves too, so a fully skipped score collapses to one multi-measure rest on one staff; the red SKIPPED note and the change log still say what was skipped.
- Sax and brass parts are written at concert pitch (no transposition tag is written; verified on import).
- Flugelhorn has no General MIDI program (trumpet is used); Euphonium uses tuba; Viola Section uses String Ensemble.
