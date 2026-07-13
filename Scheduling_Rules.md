# Scheduling Rules — The Complete Rulebook

This is the authoritative, plain-language list of every rule the scheduling
engine follows: everything it is never allowed to violate ("Hard Rules"),
and everything it tries to optimize when a choice remains ("Priorities"),
in the exact order it tries to satisfy them.

**This document is meant to be read and checked by a human, not just a
developer.** Each rule has a short ID (`R#` for hard rules, `P#` for
priorities) so it can be referenced precisely in conversation — e.g. "R6 is
wrong, four-consecutive days shouldn't skip prep" or "add a new priority
between P3 and P4." If you want to add, remove, or change a rule: describe
the change (referencing the rule ID if it's an edit to an existing one) to
whoever/whatever maintains this tool, and expect *both* this document and
the underlying code to be updated together — this file is a description of
the code's actual behavior, not a wishlist, so the two should never drift
apart. If you're not sure whether something is already covered, search this
document for the relevant keyword first.

---

## Definitions

- **Semester** — the schedule is built independently for two semesters
  (S1, S2); a teacher's course load can differ between them.
- **Day** — a 7-day rotation cycle (not calendar days) that repeats.
- **Period** — 4 teaching periods per day.
- **Section** — a period is made of two or three 34-minute sections; there
  are 9 sections per day total. Periods 1, 2, and 4 are always exactly 2
  sections; Period 3 spans 3 sections (see R11).
- **Standard teacher** — any teacher not on the excluded list and not a
  pooled substitute (see below).
- **Excluded teacher** — a teacher who never performs substitute duty at
  all (currently: ZZ, U, X — see `./config.yaml`).
- **Pooled-substitute teacher** — a teacher (currently: SC) whose
  substitute duty works differently from everyone else's: instead of a
  fixed requirement, they have a capped pool of hours the schedule draws on
  as needed (see R9–R10).
- **Four-consecutive-teaching day** — a day where a teacher teaches all 4
  periods with no free time at all.
- **Modified day** — a day immediately before or after one of that
  teacher's four-consecutive-teaching days (see R7).

---

## A. Hard Rules (never violated, no exceptions)

| ID | Rule |
|---|---|
| **R1** | Every one of the 63 (day, section) slots must have **at least one** substitute-duty teacher assigned, in both semesters. This is the single non-negotiable requirement — everything else can flex before this does. |
| **R2** | A teacher can only be doing one thing at a time: teaching, lunch, prep, or substitute duty never overlap for the same teacher in the same section. |
| **R3** | A teacher's actual teaching schedule is fixed by their course load — it is data, never a scheduling choice. |
| **R4** | Every teacher gets exactly one lunch section per day, always one of sections 5, 6, or 7 (the three sections that make up Period 3), never overlapping their own teaching. |
| **R5** | Every teacher gets prep time each day: 2 contiguous sections on a normal day, 0 on a four-consecutive-teaching day (R6), or a 3-section split on a modified day (R7). |
| **R6** | On a four-consecutive-teaching day, a teacher has no prep and no substitute duty at all that day — lunch is still guaranteed (R4). |
| **R7** | On each of the two days directly adjacent to a four-consecutive-teaching day (circularly — day 7's "next" is day 1), that teacher's prep becomes 3 sections: one normal contiguous 2-section block, plus one additional single "solo" section. If that teacher has substitute duty on that day, it must be a single section placed immediately next to the solo prep section — the two together form their own adjacent pair. |
| **R8** | Every standard teacher (see Definitions) must be assigned **exactly 2 sections** of substitute duty per 7-day cycle — no more, no less. Normally this is one contiguous 2-section block on a single day. If the teacher has one or more four-consecutive-teaching days, it's instead split into two single sections, one on each of two modified days (R7), still totaling 2. |
| **R9** | A pooled-substitute teacher is *not* subject to R8. Instead, their total substitute-duty sections across the whole semester must not exceed their configured cap — there is no minimum, only a ceiling. |
| **R10** | A pooled-substitute teacher never receives an "extra assignment" (P1) — that mechanism exists only for standard teachers who've already fulfilled R8. |
| **R11** | A Period-3 class may be taught two different ways: the normal contiguous 68-minute block (sections {5,6} or {6,7}), **or** a non-contiguous split (sections {5,7}, with lunch falling at section 6 in between). Whichever two of the three sections aren't taught becomes that teacher's lunch that day. |
| **R12** | Excluded teachers (see Definitions) never appear in a substitute-duty role, under any circumstance. |
| **R13** | A teacher may use the non-contiguous Period-3 split (R11) at most **1** time per 7-day cycle — or **2** times if R14 is enabled (see R14; the extra split is the flexibility R14 needs to hit its cap). Either way, P3 below still optimizes toward 1 as the preferred target. |
| **R14** | No lunch section (5, 6, or 7) may have more than `max_lunch_section_size` total students land in it on any one day, in either semester — a configurable cafeteria-capacity limit (see `config.yaml`). Set to `-1` in `config.yaml` to disable this rule entirely, which also drops R13's ceiling back to 1. |

---

## B. Priorities (optimized in order, highest first, when a hard-rule-legal choice remains)

The gaps between the first three priorities below are enormous by design —
each one is worth far more than every lower priority combined, so in
practice they behave as an absolute ranking, not just a preference (this is
checked automatically every time the schedule is built — the program
refuses to run if a code change ever accidentally narrows these gaps).
Priorities P5 onward are much closer in weight to each other and genuinely
trade off against one another rather than strictly overriding — a schedule
might sacrifice a little of P6 to gain more of P7, for instance.

| ID | Priority | Why it's ranked here |
|---|---|---|
| **P1** | **Minimize "extra assignments"** — a standard teacher covering substitute duty beyond their required 2 sections (R8), used only as an absolute last resort when no other rule allows a slot to be covered. | The single most undesirable outcome short of leaving a slot uncovered — it means asking someone to do more than their fair share. Ranked above P2 by explicit decision: an extra assignment is worse than a slot being imperfectly staffed. |
| **P2** | **Two teachers per slot is the target, not just "at least one."** A slot with only 1 teacher (no backup if they're out) and a slot with 3 or more (more people than needed) are both penalized, equally, in proportion to how far off they are from 2. | Reflects a real staffing goal — redundancy in case someone is absent — without making it a hard requirement, since the roster doesn't always have enough total substitute hours to hit 2 everywhere (see `Schedule_Report.md` for how this plays out with actual numbers). |
| **P3** | **Optimize toward at most one non-contiguous Period-3 split (R11) per cycle** as the preferred target, even on the days R13 allows a second one. | Splitting a class disrupts that specific class; doing it to the same teacher's class repeatedly is a materially bigger disruption than doing it once. |
| **P4** | **Maximize how much of a pooled substitute's capped pool gets used**, up to their cap (R9). | The pooled-substitute role exists specifically to be flexible backup capacity — leaving it unused when it could have closed a gap is a missed opportunity, not a neutral outcome. |
| **P5** | **Limit a teacher to at most one "free day" section-6 lunch per cycle** (a day where they have no Period-3 class at all, so choosing section 6 for lunch splits an otherwise-contiguous free block that could have supported cleaner prep). Pooled-substitute teachers are exempt from this one specifically, since their prep is scheduled independently and unaffected by this choice. This is the "at most one" cap; P7 below is the smaller, per-occurrence nudge that applies even before that cap is hit. | Protects prep-time quality for teachers who'd otherwise have a clean, uninterrupted block. |
| **P6** | **When a teacher teaches both Period 1 and Period 2 on the same day, prefer giving them section 5 for lunch** (the earliest of the three Period-3 sections) over 6 or 7. | A soft convenience preference for teachers already carrying a long unbroken morning. |
| **P7** | **A smaller, per-occurrence nudge away from a "free day" section-6 lunch choice** — this is what actually discourages the *first* use, before P5's steeper "more than one" cap would even apply. | Section 6 is the one lunch section that can fragment an otherwise-clean prep block, so it carries a built-in cost even for a single use, not just repeats. |
| **P8** | **A smaller, per-occurrence nudge away from a non-contiguous Period-3 split (R11) choice specifically** — distinct from, and weighted differently than, P7, since splitting an actual class is a different kind of disruption than a free-day lunch choice. | Same idea as P7, applied to the split-class case, which is a real (if usually worthwhile) disruption in its own right. |
| **P9** | **Balance the *total class size* (not just headcount) landing on each of sections 5, 6, and 7 for lunch, per day** — a handful of large classes' worth of students shouldn't all cluster into one lunch wave while another wave is nearly empty. | Reflects real cafeteria-capacity concerns that a simple teacher-count balance (P10) can miss — ranked above it because raw headcount alone can hide a genuine crowding problem. |
| **P10** | **Balance how many teachers land on each of sections 5, 6, and 7 for lunch, per day** — avoid everyone defaulting to the same section. | Spreads out lunchroom traffic; the lowest-priority tiebreak once every other preference above has been satisfied as well as possible. |

---

## Where these rules actually live in the code

Every rule above is enforced two independent ways: once by construction
(the solver's decision variables and constraints are built so it's
mathematically impossible to produce a schedule breaking a Hard Rule), and
again by a completely separate check afterward (`validate.py` /
`validate_generic.py`) that re-derives everything from the raw teacher data
and confirms the result independently — it does not trust the solver's own
bookkeeping. The priorities (P1–P10) are implemented as weighted terms in
`solver_cpsat.py` (`solver_cpsat_generic.py` for the config-driven
version) — see the named `W_*` constants near the top of that file, which
are ordered and commented to match the same P1–P10 numbering used here.

## Proposing a change

Say what you want changed in plain language, referencing the rule ID where
it applies (e.g. "P2's target should be 3 teachers, not 2" or "add a new
hard rule: teachers with fewer than 3 course preps should never get an
extra assignment"). Whoever/whatever implements it should update this
document *and* the corresponding code in the same change — if you ever see
this document and the actual schedule behavior disagree, that's a bug in
one of the two, not a matter of interpretation.
