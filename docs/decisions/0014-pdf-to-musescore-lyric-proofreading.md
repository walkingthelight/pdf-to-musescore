# 0014: pdf-to-musescore lyric proofreading (capitalization and punctuation)

Date: 2026-11-23. Status: accepted.

## Context
The text stage (0010) checks lyrics for OCR junk and, on vector PDFs, for the right letters per bar. It ignores case and punctuation, and that is
where Audiveris is weakest: `I'm` comes out as `I‘m`, a comma is dropped, `I` becomes `l` or `i`, a capital is lost or invented. A score can pass every
existing check and still have a lyric line that reads wrong.

## Decision
Lyric proofreading is part of the pipeline (`scorekit/lyrics.py`, `p2m.py lyrics NAME`; `init` runs it, `check` repeats the cheap parts).
1. **Text layer first (vector PDFs).** Each system's printed lyric lines (words under the vocal staves, music-font glyphs removed, split into verses by height)
   are matched to the score's lyric sequences by their letters. Where the letters are the same, every syllable's exact case and punctuation is taken
   from the PDF and written to `lyric_fixes_auto.txt` (regenerated on each run, applied by `build`). Where the letters differ (an OCR error), the two
   lines are printed side by side in `lyrics_proof.md` for a person to fix.
2. **Rule checks (every PDF).** Per word: lower case after `. ! ?`, a lone `i`/`l`/`1`/`|` for the pronoun, a capital inside a word, an opening
   quote mark inside a word (an apostrophe read wrongly), punctuation or doubled punctuation inside a word, digits and characters a lyric never has.
   Flags are labelled `lyrics:` so they appear in `review.html` and, like other text flags, never skip a measure in a partial score (0012).
   Capitalised words that do not follow a sentence end, and a verse ending without punctuation, are listed as information only (line starts are capitalised
   in most lyric sheets, so they are not errors by themselves).
3. **Proof sheet (every PDF; mandatory for scans).** `lyrics_proof.html` shows the PDF crop of each system above the captured lines per staff and
   verse, with the flags and the text-layer differences. On a scan nothing else checks case and punctuation, so the sheet is read against the crop
   before delivery and corrections go in `lyric_fixes.txt`.
- **Corrections** are text lines that survive every rebuild: `m12 L1 n2: Bells,` (one syllable), `m12 L1: Sil- ver Bells,` (a whole measure),
  `m12 T1 L1 n2: Bells,` (name the staff when more than one sings). Hyphen and extension marks of the old syllable are kept unless the new text writes its own.
  Applied order: `lyric_fixes_auto.txt`, then `lyric_fixes.txt`. Fixes that no longer fit (wrong measure, index or staff) are printed by `build`.

## Consequences
- White Christmas (vector, scratch copy): the text layer found `I‘m` twice and a lost apostrophe in `ev'ry`, and listed five printed lines whose letters differ from the score
  (`days he` for `days be`, a missing `Christmases`). Lady in Red: two curly-quote apostrophes, plus eight lines of real OCR letter errors.
- Hyphens inside words cannot be told from syllable hyphens in the text layer, so a genuinely hyphenated word loses its hyphen in the comparison only (the score keeps its own).
- The text layer is only as good as the band geometry (34 points under each vocal staff). Lyric lines further than that from the staff are not seen.
- Not done: proposing fixes for lines whose letters differ, and a vision (API) pass for scans. The proof sheet plus the person or Claude reading it covers scans for now.
