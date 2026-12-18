# Changelog
Code-only. Newest first.

## 2026-12-17 (repository cleanup)
### Added
- MIT `LICENSE`; README rewritten (what it's for, quick start, how it works, configuration); this changelog.
- `paths.py` reads each setting from an environment variable, then `~/.config/pdf-to-musescore/config.toml`, then a default. New settings for the MuseScore program (`P2M_MUSESCORE`) and the Audiveris app folder (`P2M_AUDIVERIS`); `deliver` now defaults to `~/pdf-to-musescore/scores`.
### Changed
- The MuseScore and Audiveris locations are no longer hard-coded in `render.py`, `omr.py` and `unroll.py`.
- Docstring footers (Project / Status / Needs) and the `sys.path` edit in `p2m.py` removed; personal names removed from comments.
