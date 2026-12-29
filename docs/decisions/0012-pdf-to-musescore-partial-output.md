# 0012: pdf-to-musescore partial output instead of failing

Date: 2026-11-20. Status: accepted.

## Context
Until now a score that was too hard (triage "skip", Audiveris exporting nothing) or that spent its budget (ADR 0008) produced nothing: `init` exited with SKIP, `build` / `render` refused, and the work sat in `PARKED.md`. A half-right score the user can finish is more useful than none. Silver Bells TTBB showed it: Audiveris failed, and a score built from what could be read was what the user wanted.

## Decision
`scorekit/partial.py` and `p2m.py partial NAME` write **what could be read and blank the rest**:
- **Whole measures only.** If any note, rest, tie or tuplet in a measure is unclear, every staff of that measure becomes a measure rest, and its lyrics, chords and marks are dropped. No half-filled measures.
- **Which measures.** The measures the checks flag as `structure`, `pitch`, `rhythm` or `tuplets` (`--kinds` narrows this). Lyrics/chords-only flags keep the measure and are listed in the report as unverified. `--skip 1-21=WHY` adds hand-picked ranges.
- **Notation.** A skipped run (adjacent skipped measures) gets one bold red text above the top staff at its first measure: `SKIPPED mm. 1-21: <reason>` (or `m. 22`). Empty staves stay visible (`hideEmptyStaves` 0 for partial scores) so the page keeps the PDF's layout.
- **Report.** `changelog.md` in the work folder says how many measures were kept and lists each skipped run with its reason. `deliver` copies it as before.
- **Automatic.** It runs by itself when a score is over budget (the `gate` that used to just exit), when it is parked by hand, in `batch` for triage "skip", and when Audiveris exports nothing. In that last case, on a vector PDF, `pdf_skeleton` reads just the layout (measures from printed measure numbers and barlines, staves per system, clefs, meter, title) and every measure is skipped with the reason; the user still gets the right shape. A scan with no OMR output still exits with SKIP (no layout to read).
- `resume NAME` clears the skips so the next build is a full one. Skip data lives in `project.json` (`skipped`, `skeleton`).

## Consequences
- The partial score can be mostly blank when the checks flag almost everything (rhythm columns are noisy on scores with multi-measure rests); the report says so. `--kinds structure,pitch` is the loosest sensible setting.
- Measure numbers are the converter's bar count, not the printed numbers (a multi-measure rest is one bar).
- The skeleton assumes C major, and 4/4 when no meter glyph is found; both are noted in the report.

## Amendment 2026-11-20: minimum 40% kept
A partial score is only written when at least 40% of its measures were read (`partial.MIN_KEPT`). Below that nothing is written: `changelog.md` says how little was readable and what to try (cleaner PDF, `--kinds structure,pitch`, overrides, hand transcription) and the work folder is kept. This also ends the all-skipped skeleton as an output: a skeleton has 0% kept, so it is now a report only.

## Amendment 2026-12-29: separate names
A partial score replaced a finished one, and its generated report replaced a hand-written change log. Partial output is now `<title>.partial.mscz`,
`changelog.partial.md`, `out.partial.musicxml` and `spec_final.partial.txt`; this supersedes the `changelog.md` wording above. `deliver` takes the
finished score when it matches the latest build and has a `changelog.md`, else the partial pair. `written.json` records what the tool wrote, so a
file edited since is copied to `NAME.kept-N.ext` before it is overwritten.
