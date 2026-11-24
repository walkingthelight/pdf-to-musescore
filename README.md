# pdf-to-musescore

Convert a PDF lead sheet or melody score into a corrected MuseScore (`.mscz`) file, using Audiveris for optical music
recognition and the MuseScore 4 CLI for rendering.

Each score gets a work folder holding Audiveris's output, an editable text spec and an overrides file, so every correction
is a line of text that survives a rebuild. Checks (bar sums, ties, slurs, and for vector PDFs every pitch against the PDF's
music-font note heads) run on the result. A time budget parks scores that are not converging.

## Use

```
python3 p2m.py probe score.pdf                 # what kind of PDF; which pages hold music
python3 p2m.py init Chandelier score.pdf --pages 2-9
python3 p2m.py build Chandelier
python3 p2m.py check Chandelier                # writes review.html
python3 p2m.py render Chandelier
python3 p2m.py deliver Chandelier --as "Chandelier"
python3 p2m.py init Silver_Bells score.pdf --quartet brass   # TTBB instrument preset: sax (default) | brass | chamber
python3 p2m.py lyrics Chandelier             # proofread captured lyrics (case, punctuation): fixes from the text layer, proof sheet to read
python3 p2m.py partial Chandelier            # what could be read; unclear measures skipped whole, with red notes saying why
```

`python3 p2m.py --help` lists every subcommand; the module docstring in `p2m.py` describes each one.

## Order of work and budget
A score gets 20 minutes (ADR 0008). Do the music first (skip unreadable measures), then repair the skipped measures, then lyrics/chords; at 20 minutes the score is written from what has been read.

## Setup

- Python 3.14: `pip install -r requirements.txt`
- External programs: Audiveris, MuseScore 4, `pdftoppm` (poppler)
- Locations: edit `paths.py` (work folder and the folder `deliver` copies finished scores into), or set `P2M_WORK_DIR` /
  `P2M_MY_SCORES`.

## Tests

```
python3 -m unittest discover tests -v
```

The tests use synthetic pages and specs; they need no PDFs, Audiveris or MuseScore.

## Design

The decision records in `docs/decisions/` (0005 to 0014) explain the pipeline: spec format, triage, review pack, work
budget, structure layer, text stage, fakebook-scan prep, partial output, TTBB quartets and style, lyric proofreading.

Split out of the Personal Archaeology scripts repo with its history preserved.
