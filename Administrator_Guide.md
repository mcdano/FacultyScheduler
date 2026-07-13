# Faculty Substitute-Duty Schedule — Administrator Guide

This guide is for the person who owns the substitute-duty schedule, not for
a programmer. It explains what this tool is, what it produces, and how to
run it. (There's a technical `README.md` alongside this file for whoever
maintains the code — you shouldn't need it for normal use.)

**If you want to check or question the actual rules the schedule
follows** — what counts as a hard requirement versus a preference, and in
what priority order — see `Scheduling_Rules.md`, right here in this
folder. It's written in plain language specifically so you can read it
yourself and flag anything that looks wrong, without needing to read code.

---

## What This Is

Every teacher at the school is required to cover one substitute-duty period
per week (with a few named exceptions), on top of their normal teaching,
lunch, and prep periods. Building that schedule by hand is genuinely hard:
every teacher's class schedule is different, some teachers' schedules leave
them very little free time, and every one of the school's class periods per
week needs to end up covered by *someone* — without anyone being
double-booked or asked to cover during a period they're already teaching.

This tool reads the same spreadsheet you already use to track each
teacher's course load, and automatically builds a complete, conflict-free
substitute-duty schedule from it — for both semesters — following the
school's rules (who's excused from duty, how the pooled-substitute
teacher's hours are used, lunch and prep balancing, and so on).

It replaces a schedule that would otherwise have to be built and
double-checked by hand.

## What's in This Folder

You don't need to open most of these files, but here's what everything is,
grouped by what it's for:

**The file you actually run**
- `build_excel_workbook.py` — the driver. This is the one command you run
  each semester (see "How to Run It" below); it runs everything else in
  order and produces the finished Excel workbook.

**The file you edit**
- `config.yaml` — a plain-text settings file: who's excused from
  substitute duty, who covers the pooled-substitute role and their hour
  caps, and which spreadsheet columns hold what. This is the only file you
  should ever need to change (see "Updating for a New Year" below).

**Documentation (written for you, not just for a programmer)**
- `Administrator_Guide.md` — this file.
- `Scheduling_Rules.md` — the full plain-language rulebook: every rule the
  schedule follows, in priority order, so you can check or question any
  decision it made.
- `README.md` — a more technical reference for whoever maintains the code;
  you shouldn't need it for normal use.

**The engine (Python code — you shouldn't need to open these)**
- `roster_config.py`, `solver_core.py`, `solver_cpsat.py`, `validate.py`,
  `generate_schedule.py` — the pieces `build_excel_workbook.py` calls
  behind the scenes to read the roster, build the schedule, and
  double-check it. Listed here only so you recognize them if you ever see
  them mentioned in an error message.

**Data files**
- Your input spreadsheet (the teacher-schedule workbook you point the
  command at — not fixed to one name or location).
- The output workbook the tool produces (e.g.
  `Faculty_Substitute_Schedule.xlsx`) — the finished schedule, described
  under "What It Produces" below.

**Other**
- A `__pycache__` folder may appear after running the tool — that's Python's
  own internal cache, safe to ignore (and safe to delete if you ever want
  to tidy up; it will just be recreated).

## What It Produces

Running the tool creates one Excel workbook with several tabs:

- **Summary** — a one-page overview: is every period covered, how much of
  the pooled-substitute teacher's capacity was used, and how many
  exceptions came up.
- **Exceptions** — every case that needed special handling, listed by
  teacher name (see "Understanding the Exceptions Sheet" below — these are
  expected and reviewed, not something is broken).
- **Period3 Lunch Balance** — how evenly lunchtime is spread across the
  three possible lunch periods each day.
- **S1 Grid / S2 Grid** — the full week-by-week schedule for every teacher,
  one tab per semester: what each teacher is doing in every single period
  (teaching, lunch, prep, or substitute duty).
- **Sub Duty Grid** — the flip side of the above: for every period of the
  week, who is on substitute duty then. This is the page you'd hand to the
  front office to answer "who's free to cover a class right now?"
- **Full Detail** — every single assignment in one long list, useful if you
  ever need to search or filter in Excel directly.

## How to Run It

You'll need whoever supports the office computers to make sure Python is
installed once — after that, running it each semester is a single command.

1. Put this semester's teacher-schedule spreadsheet somewhere convenient
   (the same format as always: one row per class, with columns for the
   teacher, the class period letter, the semester, and the class size).
2. Open a command prompt **in this folder** (the one this guide is in) and
   run:

   ```
   python build_excel_workbook.py "your workbook file name.xlsx" "Faculty_Substitute_Schedule.xlsx"
   ```

   Replace `"your workbook file name.xlsx"` with the actual spreadsheet
   file name (include the folder path if it's not in the same place). The
   second name is what the finished schedule will be saved as — you can
   name it whatever you like.
3. Wait for it to finish. This does a lot of behind-the-scenes checking and
   comparison to find the best possible schedule, so it can take several
   minutes — that's normal, not a freeze.
4. When it's done, it prints `saved Faculty_Substitute_Schedule.xlsx` (or
   whatever name you chose) and a short summary table. Open that file in
   Excel to review it.

**If Excel says the file is locked or won't save:** close the previous
version of the schedule in Excel first, then run the command again.

## Understanding the Exceptions Sheet

The schedule-building process follows a strict priority order, and a
handful of situations can't be perfectly avoided no matter how the schedule
is arranged — these are flagged by name so you can see exactly who's
affected, rather than being hidden:

- **SINGLE COVERAGE** — this period only has one substitute-duty teacher
  assigned instead of the usual two. This happens when there simply aren't
  enough total substitute-duty hours across the whole staff to give every
  single period a backup — it's a real staffing-capacity limit, not
  something the tool failed to optimize. It does **not** mean the period is
  uncovered; it means there's no second person as backup if that one
  teacher is out.
- **>2 TEACHERS/SLOT** — the opposite: a period ended up with three or more
  teachers on duty, because several teachers' schedules were so full that
  this was the *only* period any of them had free all week.
- **EXTRA_SUB** — a teacher was given one substitute-duty period beyond
  their normal weekly requirement, as a last resort to make sure every
  single period has at least one person covering it. This is intentionally
  used as rarely as possible.

None of these require action from you — they're the tool's honest report of
where the schedule was structurally tight, not errors to fix.

## Updating for a New Year

Two things commonly change year to year, and neither requires touching any
code:

1. **The teacher roster spreadsheet itself** — just point the command in
   step 2 above at the new file.
2. **Which teachers are excused from substitute duty, or who covers the
   pooled substitute role** — these live in `config.yaml`, right here in
   this folder. It's a plain text file — open it in Notepad and you'll see,
   in plain English, the list of excused teachers and the
   pooled-substitute teacher(s) with their hour caps for each semester. If,
   say, a different teacher takes over that role next year, or their cap
   changes, that's a one-line edit there. This same file also lists which
   spreadsheet column holds each piece of information, in case a future
   year's spreadsheet renames a column, and the cafeteria's seating
   capacity (`max_lunch_section_size`) — if the cafeteria's real capacity
   changes, update that number here too. Set it to `-1` if you want the
   tool to ignore cafeteria capacity entirely.

   One side effect worth knowing about: when a real cafeteria capacity is
   set, the tool is occasionally allowed to split a teacher's Period-3
   class into two separate sittings twice in a cycle instead of the usual
   once, if that's what it takes to keep every lunch wave under capacity.
   It still tries to keep it to once per teacher whenever it can — the
   second split is only ever used when it's genuinely needed to stay under
   the cafeteria cap you set.

If the school's actual daily class-period structure changes (a different
number of periods in the day, a different weekly rotation), that's a bigger
change that does need a developer — ask whoever maintains this tool.

## Getting Help

If the tool reports an error instead of finishing normally, or the
Exceptions sheet looks unusually large compared to previous semesters, save
the error message (or a screenshot) and pass it along to whoever maintains
this tool rather than trying to interpret it yourself.
