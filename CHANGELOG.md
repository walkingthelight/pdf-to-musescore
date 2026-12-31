# Changelog
Code-only. Newest first.

## 2026-12-31
### Fixed
- `unroll.py` wrote some playing orders wrong: a third ending was lost, both endings were played after a D.C., and a second repeat with no start sign ran long.
### Changed
- `unroll.py` now stops, names the bar and writes nothing when the order is not certain (for example two D.C./D.S., a jump inside a repeated section, gaps in the ending numbers, a jump written only as text, or a second end repeat with no start sign).

## 2026-12-30
### Fixed
- A crash while saving could leave `project.json` (which holds hand corrections) or `written.json` cut short. Both are now written beside the old file and swapped in.

## 2026-12-29 (safety fixes)
- `text` rewrites chords only while they are exactly what it wrote. Hand-edited chords are left alone, the page's version goes to `chords_from_page.json` and the differences are listed; `--chords replace` takes the page's.
- After a `skip_stacks` change to edited chords, `deliver` refuses until `text --chords confirm` or `replace`.
- `build` and `deliver` name every chord the score leaves out.
- `text` says to check every bar's chords against the page.
- `render` warns, and `deliver` refuses, when corrections were saved but never built. A score built before this change needs one more `build` and `render`; edits made in the `.mscz` itself are kept as a copy, not carried over.
- Refusals about a partial score now say to run `partial`.
### Fixed
- `deliver` refuses a score that was not rendered from the latest build, and no longer replaces a change log already in My Scores. Scores rendered before this change need one more `render`.
- A partial score (`park`, `partial`, a spent budget) is now `<title>.partial.mscz` with `changelog.partial.md`; it no longer replaces the finished score, the full build or your `changelog.md`.
- `render` and `partial` copy a hand-edited score, style file or partial log to `NAME.kept-N.ext` before replacing it.
- `deliver` asks for `changelog.md` rather than swapping in the partial for a current finished score; `--partial` picks the partial.
- A failed or half-finished MuseScore run is reported and exits with an error, instead of passing off the old score or page images as new. `render`, `partial` and `unroll.py` make the new file beside the old one, check it, then swap it in; `unroll.py` also keeps a copy of the output it replaces.

## 2026-12-17 (repository cleanup)
### Added
- MIT `LICENSE`; README rewritten (what it's for, quick start, how it works, configuration); this changelog.
- `paths.py` reads each setting from an environment variable, then `~/.config/pdf-to-musescore/config.toml`, then a default. New settings for the MuseScore program (`P2M_MUSESCORE`) and the Audiveris app folder (`P2M_AUDIVERIS`); `deliver` now defaults to `~/pdf-to-musescore/scores`.
### Changed
- The MuseScore and Audiveris locations are no longer hard-coded in `render.py`, `omr.py` and `unroll.py`.
- Docstring footers (Project / Status / Needs) and the `sys.path` edit in `p2m.py` removed; personal names removed from comments.
