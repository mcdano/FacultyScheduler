# Faculty Substitute-Duty Schedule — Generic (Config-Driven) Pipeline

This project is the **config-driven** version of the faculty
substitute-duty scheduling engine — built so a new year's roster changes
(which teachers are excused from duty, who covers the pooled-substitute
role, and their caps) don't require editing code, only `config.yaml`. It's
fully standalone and self-contained: everything it needs, including
`solver_core.py`, is in this one folder.

## Files in this project

| File | Role |
|---|---|
| `config.yaml` | The roster config: excluded teachers, pooled-substitute roster with independent per-semester caps, the cafeteria lunch-section capacity (`max_lunch_section_size`), and the workbook's column-name mapping. **This is the file you edit for a new year.** |
| `roster_config.py` | Loads and validates `config.yaml` into a `RosterConfig` object; rejects invalid configs early (e.g. a teacher listed as both excluded and pooled, or a pooled entry missing a cap) with a clear error rather than a confusing failure later. |
| `solver_core.py` | Two things: (1) the shared structural code — the day/period rotation table, section counts, and the lunch/prep enumeration logic. Not config-driven (see `config.yaml`'s header comment and "Fixed assumptions" below) — this is the one file in this project that a bell-schedule change (not a roster change) would require editing. (2) Reads the workbook and builds each teacher's per-semester teaching-letter data, using `config.yaml`'s column-name mapping. |
| `solver_cpsat.py` | The CP-SAT (OR-Tools) optimizer itself — see "How the schedule is built" below. Every rule that depends on teacher categorization asks the loaded `RosterConfig` rather than hardcoding a specific teacher name, so it works unchanged for any roster. |
| `validate.py` | An independent validator that re-derives every rule from the raw teacher data and checks the solver's output against it from scratch — it does not trust the solver's own bookkeeping. Also config-driven for the same reason as above. |
| `generate_schedule.py` | Orchestrates the files above: loads the config, runs the solver for both semesters, validates the result, and writes `schedule_long.csv` / `summary.csv` / `exceptions.csv`. |
| `build_excel_workbook.py` | Runs the full pipeline and formats the result into the final Excel workbook (Summary, Exceptions, Period3 Lunch Balance, per-semester Grids, Sub Duty Grid, Full Detail). **This is the script you actually run.** |

## How to use it for a new year

1. Open `config.yaml` in this folder (plain text — Notepad is fine) and
   update it: the excluded-teacher list, the pooled-substitute roster and
   their caps for each semester, and the workbook column names if that
   year's spreadsheet renamed any columns.
2. From this project's folder, run:

   ```
   python build_excel_workbook.py "path/to/workbook.xlsx" "output.xlsx"
   ```

   Add `--config path/to/other-config.yaml` if you want to point at a
   config file somewhere other than the `config.yaml` in this folder
   (useful for keeping more than one year's config side by side for
   reference).
3. No code changes are needed for a roster change. The only thing that
   *would* require a code change is if the school's actual bell-schedule
   structure changes — a different number of periods in the day, or a
   different weekly rotation pattern — since that's intentionally still
   code (`solver_core.py`), not config. See `config.yaml`'s header comment.

## How the schedule is built

**For the full plain-language rulebook — every hard rule and every
optimization priority, in the exact order the engine applies them — see
`Scheduling_Rules.md`**, right here in this project. That document is
written to be read and vetted by a human, and is the canonical description
of the rule set — this README won't repeat it, to avoid the two documents
drifting apart. In short: the engine builds a single global model per
semester (via Google OR-Tools CP-SAT) that assigns every teacher's full
week at once — not a greedy day-by-day fill — so it can see the whole
picture before deciding where the hardest-to-place teachers go.

Every rule in `Scheduling_Rules.md` is checked twice: once by construction
(the solver literally cannot produce a schedule that violates a hard rule),
and again independently by `validate.py`, which re-derives everything from
the raw teacher data rather than trusting the solver's internal state.

## What's not covered here

There is no pure-Python fallback engine in this project — it only drives
the CP-SAT engine, so `ortools` must be installed and importable.

## Fixed assumptions (not config-driven) — where to look if they ever change

The school's actual bell-schedule *shape* — a 7-day rotation cycle, 4
periods per day, 9 sections per day, and the specific mapping of periods to
sections (Period 1 = sections 1–2, Period 2 = 3–4, Period 3 = 5–6–7, Period
4 = 8–9) — is not config-driven. This isn't an oversight: unlike the
roster, this structure is woven into the solver's actual constraint logic,
not just referenced as data. As of this writing there are over 20 places
across `solver_core.py` and `solver_cpsat.py` with literal section-number
tuples tied to specific period meaning, and several features are written
assuming this exact shape specifically:

- The **non-contiguous Period-3 split** (teach `{5,7}`, lunch at 6) only
  makes sense because Period 3 specifically has 3 sections where every
  other period has 2 — that's hardcoded, not derived from a general "N
  sections per period" rule.
- The **four-consecutive-teaching-day rule** assumes exactly 4 periods.
- The **lunch/prep enumeration** (`enumerate_day_configs` in
  `solver_core.py`) is written against 9 sections specifically.

If the school's bell schedule ever actually changes (different period
count, different section counts, a different period being the one with
extra lunch-flexibility), that's a genuine code change, not a config edit —
budget for it as a small rewrite of the constraint-building logic in those
two files, not a data swap. The one piece that *is* just data — which
letter is taught in which period on which day — is `solver_core.py`'s
`ROTATION` table, and would be the easy part to parameterize if this is
ever revisited; the day/period/section *counts* and the Period-3-specific
behavior are the parts that would actually need engineering work.
