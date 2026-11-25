# 0015: pdf-to-musescore halftone cleanup for dithered scans

Date: 2026-11-23. Status: accepted.

## Context
Some book scans (Dover "A First Book of Christmas Songs", 300 dpi 1-bit CCITT) are halftone-dithered: beams and note heads are made of dots, not solid black. Audiveris dropped beamed eighths and whole bars from them. Song 1 (We Wish You a Merry Christmas, one page) triaged **skip** (7 of 17 bars do not add up, 3 of 6 in the first two systems).

## Decision
`scorekit/prep.py`, run by `p2m.py init` on scans before the fakebook prep (`--clean auto`, default; `--clean off` to disable):
- Detect dither as tiny enclosed white holes (12 px or less) per 1000 ink pixels. Threshold 3.3 (first 2.0; raised 2026-11-25 after "Be My Love", a normal 400 dpi print scoring 2.67 on page 1, was cleaned and got much worse: 100% of bars wrong vs 44% uncleaned). Measured: the Christmas book 4 to 42; ordinary scans and vector pages 1 or less (14 other library files: 0.01 to 0.9); one other dithered book (Dolly Parton) 60. Applied when at least half the inked pages are dithered.
- Fill the dots with a 3x3 closing, then drop ink blobs under 12 px. Staff lines, stems and bar lines keep their thickness.
- The cleaned pages become `in.pdf`; the scan is kept as `in_scan.pdf`. Page count and numbering are unchanged, so `--pages` still works.

## Consequences
- Song 1: verdict skip -> risky; bars that do not add up 7 -> 5 of 17; first two systems 3 -> 1 of 6.
- Not done: lyric capture on piano scores (Audiveris tags the text between the staves as Direction, not Lyric); out of scope here, lyrics are switched off for this project.
- Tests: tests/test_halftone.py (synthetic pages). The detector threshold is verified against real pages only by the measurements above.

## Amendment 2026-11-25
- Threshold raised from 2.0 to 3.3 (see above). The cleanup is not always a win even on dithered pages: on the four carol PDFs of the Christmas book, cleaning helped one (Away in a Manger 87% -> 37% of bars wrong), hurt one (Joy to the World 38% -> 86%) and made no difference to two. `--clean off` is the fallback; try both when triage says skip.
