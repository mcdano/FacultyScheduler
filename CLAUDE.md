# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A config-driven CP-SAT (Google OR-Tools) solver that builds a faculty
substitute-duty schedule from a teacher course-load spreadsheet, for two
semesters at once. It's a small, self-contained pipeline — no package
manager, no test suite, no build step. Every rule it enforces is documented
in plain language in `Scheduling_Rules.md`; that document and the code are
meant to never drift apart — if you change a rule, update both in the same
change.

Three docs exist for different audiences and should not repeat each other:
- `Administrator_Guide.md` — for the non-programmer who runs this each semester.
- `Scheduling_Rules.md` — the authoritative rulebook (hard rules `R#`, soft priorities `P#`, in priority order). Read this before touching any constraint or objective-weight code.
- `README.md` — technical file-by-file overview and the "fixed assumptions" that are NOT config-driven.

## Commands

No package manifest exists; dependencies (`pandas`, `ortools`, `openpyxl`, `pyyaml`) are assumed pre-installed.

Run the full pipeline (what a user actually runs each semester):
```
python build_excel_workbook.py "path/to/workbook.xlsx" "output.xlsx" [--config path/to/config.yaml]
```

Run the solver without the Excel formatting step (produces `schedule_long.csv` / `summary.csv` / `exceptions.csv`, prints a summary table):
```
python generate_schedule.py [path-to-workbook.xlsx] [--config path-to-config.yaml]
```

There is no test suite or linter configured in this repo. Correctness is instead enforced by `validate.py`, which `generate_schedule.py` calls automatically after every solve — it independently re-derives every hard rule from raw teacher data and raises `RuntimeError` if the solver's output disagrees. Treat a validation failure as seriously as a test failure.

## Architecture

**Pipeline**: `roster_config.py` (load `config.yaml`) → `solver_core.py` (`read_workbook`/`build_teacher_data`) → `solver_cpsat.py` (`solve_semester`, once per semester) → `validate.py` (`validate_long`, independent re-check) → `generate_schedule.py` (`solve_and_report`, orchestrates the above) → `build_excel_workbook.py` (formats results into the final multi-tab workbook).

**Config vs. code split (important, and easy to get backwards):**
- `config.yaml` is the *only* thing that should change year-to-year: excluded-teacher list, the pooled-substitute roster with independent per-semester caps, the cafeteria lunch-section capacity (`max_lunch_section_size`, R14 — `-1` disables it), and the workbook's column-name mapping. `roster_config.py` loads and validates it into a `RosterConfig`, rejecting invalid configs early (e.g. a teacher both excluded and pooled).
- The school's actual bell-schedule *shape* — 7-day rotation cycle, 4 periods/day, 9 sections/day, Period 3 specifically having 3 sections where every other period has 2 — is hardcoded in `solver_core.py` (`ROTATION`, `DAYS`, `SECTIONS`, `TARGET_COVERAGE`) and woven into constraint logic in both `solver_core.py` and `solver_cpsat.py` (20+ places with literal section-number tuples). This is a deliberate scope decision, not an oversight — see `config.yaml`'s header comment and README's "Fixed assumptions" section before ever being tempted to make this data-driven. A real bell-schedule change (different period/section counts, a different period having Period-3-style lunch flexibility) is a code change, not a config edit.
- Every rule in `solver_cpsat.py` that depends on categorizing a teacher (excluded / pooled-substitute / standard) asks the loaded `RosterConfig` rather than hardcoding a teacher name or ID, so the engine works unchanged for any roster.

**The solver (`solver_cpsat.py`)** builds one global CP-SAT model per semester covering every teacher's full week at once (not a greedy day-by-day fill), so it can see the whole picture before placing the hardest-to-place teachers. Key structure:
- Hard rules (R1–R14 in `Scheduling_Rules.md`) are encoded as `model.Add(...)` constraints — mathematically impossible to violate, not just discouraged. Two of these are config-driven rather than fixed: R13 (max Period-3 splits per teacher per cycle) is 1 normally but relaxes to 2 whenever R14's cafeteria cap is enabled, and R14 itself (`max_lunch_section_size`) can be disabled outright via `-1`. See the `MAX_SEC6_SPLIT_PER_CYCLE_NO_CAP`/`_WITH_CAP` constants and `RosterConfig.has_lunch_cap()`.
- Soft priorities (P1–P10) are weighted terms summed into a single `model.Minimize(...)` objective. The `W_*` constants near the top of the file are named and ordered to match the `P#` numbering in `Scheduling_Rules.md` exactly — when editing a weight or adding a priority, update both files together.
- The gaps between the top few priorities (P1–P4) are enormous by design so they behave as an absolute ranking rather than a soft tradeoff; this is checked at solve time by `assert` statements near the bottom of `solve_semester` that recompute the actual worst-case penalty for the current dataset and fail loudly if a weight change ever accidentally narrows those gaps. Don't remove or weaken these asserts when tuning weights.
- Per-teacher/day valid (teach, lunch, prep) layouts are enumerated combinatorially in `solver_core.py`'s `enumerate_day_configs`/`build_teacher_plan` (used conceptually — `solver_cpsat.py` builds equivalent variables/constraints directly rather than iterating `Config` objects at solve time).

**Special teacher categories** (config-driven via `RosterConfig`, referenced throughout `solver_cpsat.py`):
- *Excluded* — never does substitute duty (R12).
- *Pooled-substitute* — no fixed 2-section requirement (R8); instead a per-semester cap the solver maximizes usage of (P4), exempt from the free-day section-6 lunch fragmentation penalty (P5/P7) since their prep is scheduled independently, but still subject to the split-Period-3-class penalty (P8), and never receives an "extra assignment" (P1/R10).
- *Standard* — everyone else; exactly 2 substitute-duty sections per 7-day cycle (R8), normally one contiguous pair, split into two solo sections on modified days adjacent to a four-consecutive-teaching day (R7).

**Data flow for one teacher's day**: the workbook's per-course rows (teacher, period letter A–G, semester, class size) are reduced by `build_teacher_data` into per-teacher/semester sets of taught letters and sizes. `ROTATION[day]` maps a day to which of the 4 period-letters apply, which combined with a teacher's taught letters produces `(has_p1, has_p2, has_p3, has_p4)` flags — these flags drive everything: four-consecutive-day detection (R6), modified-day solo-prep handling (R7), and which Period-3 teach/lunch combination (R11) is even possible that day.

**Output shape**: the solver returns `long_rows` (one row per teacher/day/section/role: TEACH, LUNCH, PREP, SUB, or EXTRA_SUB) plus a `report` dict (pooled usage, extra assignments, over/under-coverage exceptions). `generate_schedule.py` turns that into the long/summary/exceptions CSVs; `build_excel_workbook.py` additionally formats it into the Summary, Exceptions, Period3 Lunch Balance, per-semester Grid, Sub Duty Grid, and Full Detail sheets described in `Administrator_Guide.md`.
