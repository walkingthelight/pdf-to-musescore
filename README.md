# pdf-to-musescore

Turn a PDF lead sheet or melody score into a corrected, editable MuseScore file.

I'm a musician, and I wanted the scores I sing from as files I could edit, transpose and play back. Optical music recognition gets you
most of the way and then leaves you hunting for the errors by eye. This is the layer that makes the hunt short.

It runs [Audiveris](https://github.com/Audiveris/audiveris) for the recognition and the MuseScore 4 command line for the output. Each score
gets its own work folder with Audiveris's results, a plain-text spec of the music, and an overrides file, so every correction is a line
of text that survives a rebuild. Checks run on the result (bar lengths, ties, slurs and, for vector PDFs, every pitch against the PDF's
own note heads), and a time budget parks a score that isn't converging instead of letting it eat the afternoon.

## Quick start

You need Python 3.11 or later (developed on 3.14), plus Audiveris 5.x, MuseScore 4 and `pdftoppm` (poppler) installed.

```bash
git clone https://github.com/walkingthelight/pdf-to-musescore.git
cd pdf-to-musescore
pip install -r requirements.txt

python3 p2m.py probe score.pdf                    # what kind of PDF, and which pages hold music
python3 p2m.py init Chandelier score.pdf --pages 2-9
python3 p2m.py build Chandelier
python3 p2m.py check Chandelier                   # writes review.html: only the flagged measures need your eyes
python3 p2m.py render Chandelier
python3 p2m.py deliver Chandelier --as "Chandelier"
```

`python3 p2m.py --help` lists every subcommand, and the docstring at the top of `p2m.py` describes each one. A few more:

```bash
python3 p2m.py init Silver_Bells score.pdf --quartet brass   # TTBB instrument preset: sax (default), brass or chamber
python3 p2m.py lyrics Chandelier     # proofread captured lyrics against the PDF's text layer
python3 p2m.py partial Chandelier    # write what could be read; unclear measures are skipped whole, with a red note saying why
python3 unroll.py IN.mscz OUT.mscz   # write repeats, endings and D.S./D.C. jumps out as plain bars (stops if unsure)
```

I don't include sample PDFs. Sheet music is under copyright, so the tests use synthetic pages and specs instead.

## How it works

1. **Triage.** `init` runs Audiveris and gives a verdict: convert, risky or skip, with reasons (scan quality, measures that don't add
   up, missed meter changes).
2. **Spec.** The recognised music becomes `spec_auto.txt`. You fix mistakes in `overrides.txt`, one line per voice per measure, and
   `build` merges the two.
3. **Checks.** `check` flags measures whose pitches, rhythm or tuplets disagree with the PDF, and `review.html` shows each one beside
   its crop of the page.
4. **Budget.** A score gets 20 minutes and six build rounds. Do the music first and skip unreadable measures, then repair them, then
   lyrics and chords. At the limit the score is written from what has been read.
5. **Output.** A `.mscz`, plus a `changelog.md` you write about what was corrected. A partial score has its own names
   (`<title>.partial.mscz`, `changelog.partial.md`), and a hand-edited file is copied aside before it is replaced.

Scores are always delivered unrolled, and clef, key and meter changes are read from Audiveris's sheet data.

## Configuration

Each setting comes from an environment variable, then `~/.config/pdf-to-musescore/config.toml`, then a default.

| Setting | Environment variable | Config key | Default |
|---|---|---|---|
| Work folders, one per score | `P2M_WORK_DIR` | `work_dir` | `_local_data/pdf_to_musescore` in the repo (untracked) |
| Where `deliver` copies finished scores | `P2M_MY_SCORES` | `my_scores` | `~/pdf-to-musescore/scores` |
| MuseScore 4 program | `P2M_MUSESCORE` | `musescore` | the macOS app, or `mscore` on the PATH |
| Audiveris app folder | `P2M_AUDIVERIS` | `audiveris` | `/Applications/Audiveris.app` |

## Tests

```bash
python3 -m unittest discover -s tests
```

They need no PDFs, Audiveris or MuseScore.

## Design notes

The decision records in [`docs/decisions/`](docs/decisions/) explain the choices: spec format, triage, the review pack, the work budget,
the structure layer, the text stage, fakebook-scan prep, partial output, TTBB quartets and style, lyric proofreading, and halftone
cleanup.

Split out of a larger scripts repository with its history kept. MIT license; see [LICENSE](LICENSE) and
[CHANGELOG.md](CHANGELOG.md).
