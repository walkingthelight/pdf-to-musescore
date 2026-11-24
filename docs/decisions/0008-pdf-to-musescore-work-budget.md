# 0008: pdf-to-musescore per-score work budget

Date: 2026-10-26. Status: accepted.

## Context
Triage (ADR 0006) only gates a file before work starts. Once a file is "risky" nothing stopped the fix loop from running for hours on one score.

## Decision
Each work folder has `status.json` (`scorekit/budget.py`). A score is parked, with its work kept, when any of these holds at the start of `build` / `render` / `deliver`:
- more than 20 minutes (was 45; changed 2026-11-24) of wall-clock time since `init`;
- 6 build rounds used;
- overrides on more than 25% of measures (that is hand transcription, not conversion).
Parking writes `PARKED.md` (reason, budget used, measures still flagged by the last check). Parked or skipped scores make those commands exit without changing anything unless `--force`. `resume NAME --minutes 30 --rounds 3` adds budget; `park NAME` sets a file aside by hand; `queue` lists every score with state, time, rounds and open measures; `batch PDF..` runs init + build + check for many files with no eye-reading. `deliver` marks the score done. Folders created before this change start their clock at first use.

## Consequences
- The stop lands at command boundaries (every fix goes through `build`), so a read-and-fix pass can overrun by one round.
- The limits are defaults in `budget.DEFAULTS`; wall-clock time counts waiting time too (Audiveris runs, breaks), which errs toward parking.
- Not covered: choosing which parked file to resume first; that is the user's call from `queue`.

## Amendment 2026-11-24: 20 minutes, "pencils down", and the order of work
- The time limit is 20 minutes. When it (or any limit) is hit, that is "pencils down": the score is written from whatever has been read (the partial output of ADR 0012), not abandoned.
- Because the stop can land anywhere, work in priority order so that only low-priority work is ever cut off:
  1. **Music first.** Get notes and rhythm for every measure into the score; a measure that cannot be read at once is skipped (left as a measure rest with a red note), not worked on yet.
  2. **Then repair the skipped measures**, one at a time, as time allows.
  3. **Lyrics last** (and only when the project wants them; chords the same way: default on, after the notes).
- **Clock fixed 2026-11-24:** the clock counts work time, not wall-clock time since `init` (a batch-initialised score worked on a day later started out over budget: 1,076 minutes used on song 3 of the Christmas book). Each gated command (`build` / `render` / `deliver`) adds the time since the previous one, up to 10 minutes per gap (`budget.IDLE_CAP`), to `work_s` in `status.json`. A status written before this change has no `work_s` and restarts from zero at its first use. Tests: `BudgetTests.test_work_clock_ignores_idle_hours`, `test_old_status_restarts_clock_at_first_touch`.
- **Delivery of pencils-down scores (2026-11-24):** `deliver` no longer refuses a score the budget parked, as long as its `.mscz` and `changelog.md` exist (`p2m.pencils_down_deliverable`). Triage-skipped and still-active scores keep the normal gate; `--force` is unchanged.
