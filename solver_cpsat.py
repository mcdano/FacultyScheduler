"""The CP-SAT (OR-Tools) scheduling engine.

Teacher categorization comes entirely from a RosterConfig
(roster_config.py / config.yaml) rather than any hardcoded teacher names:

  - `roster_config.excluded_teachers` -- teachers who never do substitute duty.
  - `roster_config.pooled_substitutes` -- any number of "pooled substitute"
    teachers can be listed, each with its own per-semester cap. A pooled
    substitute is exempt from the standard 2-section requirement (capped
    pool instead), exempt from the free-day section-6 fragmentation
    penalty, exempt from ever receiving an "extra assignment", and has its
    usage maximized up to its cap.

Structural rules (rotation, four-consecutive-day handling, non-contiguous
Period-3 classes, the 2-teacher coverage target, all the objective weights
and their priority ordering) are not config-driven -- see config.yaml's
header comment for why that's out of scope, and Scheduling_Rules.md for the
full human-readable rule set.
"""
import collections
import time

from ortools.sat.python import cp_model

import solver_core as sc

DAYS = sc.DAYS
SECTIONS = sc.SECTIONS
DEFAULT_TIME_LIMIT = 120

# IDs below (P1, P2, ...) match Scheduling_Rules.md, right here in this
# folder -- see that document for the human-readable explanation of each
# and why it's ranked where it is.
W_EXTRA_SUB = 2_000_000       # P1
W_UNDER_TARGET = 1_000_000    # P2
W_OVER_TARGET = 1_000_000     # P2
W_SEC6_SPLIT_GT1 = 3_000      # P3
# R13 -- hard ceiling on Period-3 splits per teacher per cycle; P3 above
# still steers toward 1 as the optimal target either way. Without a
# cafeteria cap (R14 disabled, max_lunch_section_size == -1) there's no
# reason to ever force a second split, so the ceiling stays at 1. With a
# real cap enabled, hitting it can require the extra flexibility of a
# second split, so the hard ceiling relaxes to 2.
MAX_SEC6_SPLIT_PER_CYCLE_NO_CAP = 1
MAX_SEC6_SPLIT_PER_CYCLE_WITH_CAP = 2
W_POOLED_USAGE = 1_000        # P4
W_SEC6_GT1 = 200              # P5
W_P1P2_LUNCH5 = 100           # P6
W_SEC6_COUNT = 50             # P7 (combines with W_SEC6_USE below)
W_SEC6_SPLIT_USE = 40         # P8
W_SEC6_USE = 20               # P7 (combines with W_SEC6_COUNT above)
W_LUNCH_SZ_BALANCE = 12       # P9
W_LUNCH_COUNT_BALANCE = 5     # P10


class InfeasibleWithMaxExtra(Exception):
    def __init__(self, semester, max_extra, status_name):
        super().__init__(f'{semester}: infeasible with max_extra={max_extra} (status={status_name})')
        self.semester = semester
        self.max_extra = max_extra


def cyc_prev(d):
    return sc.cyc_prev(d)


def cyc_next(d):
    return sc.cyc_next(d)


class _ProgressCallback(cp_model.CpSolverSolutionCallback):
    """Fires each time the solver finds an improved solution -- the only
    real signal available during a long, otherwise-silent solve. Throttled
    so it can't flood the console if CP-SAT finds many incumbents quickly
    in the first second or two.
    """
    def __init__(self, progress, min_interval_seconds=2.0):
        super().__init__()
        self._progress = progress
        self._min_interval = min_interval_seconds
        self._start = time.time()
        self._last_reported = -min_interval_seconds
        self._count = 0

    def on_solution_callback(self):
        self._count += 1
        elapsed = time.time() - self._start
        if elapsed - self._last_reported < self._min_interval and self._count > 1:
            return
        self._last_reported = elapsed
        self._progress(f'improved solution found at {elapsed:.0f}s (solution #{self._count})')


def solve_semester(semester, teachers, letters, letter_sz, roster_config,
                    time_limit=DEFAULT_TIME_LIMIT, workers=8, max_extra=None, random_seed=None,
                    progress=None):
    teachers = sorted(teachers)
    pooled_teachers = [t for t in teachers if roster_config.is_pooled(t)]
    letters_sem = letters[semester]
    sz_sem = letter_sz[semester]
    days = DAYS
    sections = SECTIONS
    model = cp_model.CpModel()

    teach, lunch, prep, solo_prep, prep_pair = {}, {}, {}, {}, {}
    normal_sub, extra_sub, sub = {}, {}, {}
    full_day_sub = {}
    pooled_sub_count_terms = collections.defaultdict(list)
    is_four_consec, is_modified, p1p2, sz3 = {}, {}, {}, {}
    teacher_day_flags = {}

    for teacher in teachers:
        tletters = letters_sem.get(teacher, set())
        for day in days:
            has_p1 = sc.ROTATION[day][0] in tletters
            has_p2 = sc.ROTATION[day][1] in tletters
            has_p3 = sc.ROTATION[day][2] in tletters
            has_p4 = sc.ROTATION[day][3] in tletters
            teacher_day_flags[(teacher, day)] = (has_p1, has_p2, has_p3, has_p4)
            is_four_consec[(teacher, day)] = has_p1 and has_p2 and has_p3 and has_p4
            p1p2[(teacher, day)] = has_p1 and has_p2
            sz3[(teacher, day)] = 0
            if has_p3:
                letter = sc.ROTATION[day][2]
                sz3[(teacher, day)] = sz_sem.get((teacher, letter), 0)

    max_daily_sz = max((sum(sz3[(t, d)] for t in teachers) for d in days), default=0)

    for teacher in teachers:
        for day in days:
            is_modified[(teacher, day)] = (
                is_four_consec[(teacher, cyc_prev(day))] or is_four_consec[(teacher, cyc_next(day))]
            )

    teacher_has_four_consec = {
        teacher: any(is_four_consec[(teacher, d)] for d in days) for teacher in teachers
    }

    for teacher in teachers:
        t_is_excluded = roster_config.is_excluded(teacher)
        t_is_pooled = roster_config.is_pooled(teacher)
        for day in days:
            has_p1, has_p2, has_p3, has_p4 = teacher_day_flags[(teacher, day)]

            for s in (5, 6, 7):
                lunch[(teacher, day, s)] = model.NewBoolVar(f'lunch_{teacher}_{semester}_{day}_{s}')
            model.Add(sum(lunch[(teacher, day, s)] for s in (5, 6, 7)) == 1)

            for s in sections:
                if s in (1, 2) and has_p1:
                    v = model.NewConstant(1)
                elif s in (1, 2):
                    v = model.NewConstant(0)
                elif s in (3, 4) and has_p2:
                    v = model.NewConstant(1)
                elif s in (3, 4):
                    v = model.NewConstant(0)
                elif s in (8, 9) and has_p4:
                    v = model.NewConstant(1)
                elif s in (8, 9):
                    v = model.NewConstant(0)
                elif s in (5, 6, 7) and has_p3:
                    v = model.NewBoolVar(f'teach_{teacher}_{semester}_{day}_{s}')
                else:
                    v = model.NewConstant(0)
                teach[(teacher, day, s)] = v
            if has_p3:
                model.Add(sum(teach[(teacher, day, s)] for s in (5, 6, 7)) == 2)
                # Period-3 classes may be non-contiguous: {5,6} or {6,7} (a
                # normal 68-min block) or {5,7} with lunch at 6 in the middle.
            else:
                for s in (5, 6, 7):
                    model.Add(teach[(teacher, day, s)] == 0)

            for s in sections:
                prep[(teacher, day, s)] = model.NewBoolVar(f'prep_{teacher}_{semester}_{day}_{s}')
                solo_prep[(teacher, day, s)] = model.NewBoolVar(f'solo_prep_{teacher}_{semester}_{day}_{s}')
            for p in range(1, 9):
                prep_pair[(teacher, day, p)] = model.NewBoolVar(f'prep_pair_{teacher}_{semester}_{day}_{p}')
            if is_four_consec[(teacher, day)]:
                model.Add(sum(prep_pair[(teacher, day, p)] for p in range(1, 9)) == 0)
                model.Add(sum(solo_prep[(teacher, day, s)] for s in sections) == 0)
                model.Add(sum(prep[(teacher, day, s)] for s in sections) == 0)
            else:
                model.Add(sum(prep_pair[(teacher, day, p)] for p in range(1, 9)) == 1)
                model.Add(sum(solo_prep[(teacher, day, s)] for s in sections) == (1 if is_modified[(teacher, day)] else 0))
                model.Add(sum(prep[(teacher, day, s)] for s in sections) == (3 if is_modified[(teacher, day)] else 2))
            for s in sections:
                pair_cover = [prep_pair[(teacher, day, p)] for p in range(1, 9) if s in (p, p + 1)]
                if pair_cover:
                    model.Add(prep[(teacher, day, s)] == sum(pair_cover) + solo_prep[(teacher, day, s)])
                else:
                    model.Add(prep[(teacher, day, s)] == solo_prep[(teacher, day, s)])

            for s in sections:
                normal_sub[(teacher, day, s)] = model.NewBoolVar(f'normal_sub_{teacher}_{semester}_{day}_{s}')
                extra_sub[(teacher, day, s)] = model.NewBoolVar(f'extra_sub_{teacher}_{semester}_{day}_{s}')
                sub[(teacher, day, s)] = model.NewBoolVar(f'sub_{teacher}_{semester}_{day}_{s}')
                model.Add(sub[(teacher, day, s)] == normal_sub[(teacher, day, s)] + extra_sub[(teacher, day, s)])
                model.Add(normal_sub[(teacher, day, s)] + extra_sub[(teacher, day, s)] <= 1)

            if t_is_excluded:
                model.Add(sum(sub[(teacher, day, s)] for s in sections) == 0)
            elif t_is_pooled:
                # A pooled substitute has no "extra assignment" concept (spec
                # section 8.2 is scoped to teachers with the standard
                # requirement) -- its whole pool is governed by its own cap
                # (below) via normal_sub only.
                model.Add(sum(extra_sub[(teacher, day, s)] for s in sections) == 0)
                pooled_sub_count_terms[teacher].append(
                    sum(normal_sub[(teacher, day, s)] for s in sections)
                )
            else:
                if is_four_consec[(teacher, day)]:
                    model.Add(sum(normal_sub[(teacher, day, s)] for s in sections) == 0)
                elif is_modified[(teacher, day)]:
                    model.Add(sum(normal_sub[(teacher, day, s)] for s in sections) <= 1)
                else:
                    full_day_sub[(teacher, day)] = model.NewBoolVar(f'full_day_sub_{teacher}_{semester}_{day}')
                    if teacher_has_four_consec[teacher]:
                        model.Add(full_day_sub[(teacher, day)] == 0)
                    model.Add(sum(normal_sub[(teacher, day, s)] for s in sections) == 2 * full_day_sub[(teacher, day)])
                    pair_vars = [model.NewBoolVar(f'sub_pair_{teacher}_{semester}_{day}_{p}') for p in range(1, 9)]
                    model.Add(sum(pair_vars) == full_day_sub[(teacher, day)])
                    for s in sections:
                        pair_cover = [pv for p, pv in zip(range(1, 9), pair_vars) if s in (p, p + 1)]
                        if pair_cover:
                            model.Add(sum(pair_cover) == normal_sub[(teacher, day, s)])
                        else:
                            model.Add(normal_sub[(teacher, day, s)] == 0)

            if is_modified[(teacher, day)]:
                for s in sections:
                    neighbors = [n for n in (s - 1, s + 1) if 1 <= n <= 9]
                    model.Add(normal_sub[(teacher, day, s)] <= sum(solo_prep[(teacher, day, n)] for n in neighbors))

            for s in (5, 6, 7):
                model.Add(lunch[(teacher, day, s)] <= 1 - teach[(teacher, day, s)])

    for teacher in teachers:
        for day in days:
            for s in sections:
                if 5 <= s <= 7:
                    model.Add(teach[(teacher, day, s)] + lunch[(teacher, day, s)] + prep[(teacher, day, s)] + sub[(teacher, day, s)] <= 1)
                else:
                    model.Add(teach[(teacher, day, s)] + prep[(teacher, day, s)] + sub[(teacher, day, s)] <= 1)

    for teacher in teachers:
        if roster_config.is_excluded(teacher):
            continue
        if roster_config.is_pooled(teacher):
            total_pooled = sum(pooled_sub_count_terms[teacher])
            model.Add(total_pooled <= roster_config.cap_for(teacher, semester))
        else:
            model.Add(sum(normal_sub[(teacher, day, s)] for day in days for s in sections) == 2)

    if max_extra is not None:
        model.Add(sum(extra_sub[(teacher, day, s)]
                       for teacher in teachers if not roster_config.is_excluded(teacher)
                       for day in days for s in sections) <= max_extra)

    under_target = {}
    over_target = {}
    for day in days:
        for s in sections:
            total = sum(sub[(teacher, day, s)] for teacher in teachers)
            model.Add(total >= 1)  # hard minimum (spec section 5)
            under_target[(day, s)] = model.NewIntVar(0, 1, f'under_target_{semester}_{day}_{s}')
            model.Add(under_target[(day, s)] >= 2 - total)
            over_target[(day, s)] = model.NewIntVar(0, len(teachers), f'over_target_{semester}_{day}_{s}')
            model.Add(over_target[(day, s)] >= total - 2)

    objective_terms = []
    for teacher in teachers:
        if roster_config.is_excluded(teacher):
            continue
        for day in days:
            for s in sections:
                objective_terms.append(W_EXTRA_SUB * extra_sub[(teacher, day, s)])
        if roster_config.is_pooled(teacher):
            for day in days:
                for s in sections:
                    objective_terms.append(-W_POOLED_USAGE * normal_sub[(teacher, day, s)])

    for day in days:
        cnt, sz_load = {}, {}
        for s in (5, 6, 7):
            cnt[s] = model.NewIntVar(0, len(teachers), f'count_lunch_{semester}_{day}_{s}')
            model.Add(cnt[s] == sum(lunch[(teacher, day, s)] for teacher in teachers))
            sz_load[s] = model.NewIntVar(0, max_daily_sz, f'sz_load_{semester}_{day}_{s}')
            model.Add(sz_load[s] == sum(sz3[(teacher, day)] * lunch[(teacher, day, s)] for teacher in teachers))
            if roster_config.has_lunch_cap():
                model.Add(sz_load[s] <= roster_config.max_lunch_section_size)  # R14 -- cafeteria capacity
            if s == 6:
                for teacher in teachers:
                    has_p3_today = teacher_day_flags[(teacher, day)][2]
                    if has_p3_today:
                        # Splitting an actual ongoing Period-3 class is a real
                        # disruption -- applies to every teacher, including
                        # pooled substitutes, since it's about the class
                        # itself, not prep.
                        objective_terms.append(W_SEC6_SPLIT_USE * lunch[(teacher, day, 6)])
                    else:
                        if roster_config.is_pooled(teacher):
                            # The free-day fragmentation penalty exists to
                            # protect a teacher's own PREP contiguity -- a
                            # pooled substitute's prep is scheduled
                            # independently and never adjacent to its
                            # Period-3 lunch choice on a day it has no
                            # Period-3 class, so it doesn't apply here.
                            continue
                        objective_terms.append(W_SEC6_USE * lunch[(teacher, day, 6)])
        diffs = [(5, 6), (6, 7), (5, 7)]
        for a, b in diffs:
            d_ab = model.NewIntVar(-len(teachers), len(teachers), f'diff{a}{b}_{semester}_{day}')
            model.Add(d_ab == cnt[a] - cnt[b])
            abs_ab = model.NewIntVar(0, len(teachers), f'abs{a}{b}_{semester}_{day}')
            model.AddAbsEquality(abs_ab, d_ab)
            objective_terms.append(W_LUNCH_COUNT_BALANCE * abs_ab)

            d_sz = model.NewIntVar(-max_daily_sz, max_daily_sz, f'diffsz{a}{b}_{semester}_{day}')
            model.Add(d_sz == sz_load[a] - sz_load[b])
            abs_sz = model.NewIntVar(0, max_daily_sz, f'abssz{a}{b}_{semester}_{day}')
            model.AddAbsEquality(abs_sz, d_sz)
            objective_terms.append(W_LUNCH_SZ_BALANCE * abs_sz)

        for teacher in teachers:
            if p1p2[(teacher, day)]:
                objective_terms.append(-W_P1P2_LUNCH5 * lunch[(teacher, day, 5)])

    for day in days:
        for s in sections:
            objective_terms.append(W_UNDER_TARGET * under_target[(day, s)])
            objective_terms.append(W_OVER_TARGET * over_target[(day, s)])

    def add_excess_over_one_penalty(count_var, count_ub, weight, name):
        excess = model.NewIntVar(0, max(count_ub - 1, 0), name)
        model.Add(excess >= count_var - 1)
        objective_terms.append(weight * excess)

    sec6_count = {}
    for teacher in teachers:
        free_days = [d for d in days if not teacher_day_flags[(teacher, d)][2]]
        if roster_config.is_pooled(teacher) or not free_days:
            pass  # free-day section-6 soft cap is a prep-fragmentation guard; doesn't apply to pooled substitutes
        else:
            sec6_count[teacher] = model.NewIntVar(0, len(free_days), f'sec6_count_{semester}_{teacher}')
            model.Add(sec6_count[teacher] == sum(lunch[(teacher, day, 6)] for day in free_days))
            objective_terms.append(W_SEC6_COUNT * sec6_count[teacher])
            add_excess_over_one_penalty(sec6_count[teacher], len(free_days), W_SEC6_GT1,
                                         f'sec6_excess_{semester}_{teacher}')

    max_sec6_split_per_cycle = (
        MAX_SEC6_SPLIT_PER_CYCLE_WITH_CAP if roster_config.has_lunch_cap() else MAX_SEC6_SPLIT_PER_CYCLE_NO_CAP
    )
    sec6_split_count = {}
    for teacher in teachers:
        p3_days = [d for d in days if teacher_day_flags[(teacher, d)][2]]
        if not p3_days:
            continue
        sec6_split_count[teacher] = model.NewIntVar(0, len(p3_days), f'sec6_split_count_{semester}_{teacher}')
        model.Add(sec6_split_count[teacher] == sum(lunch[(teacher, day, 6)] for day in p3_days))
        model.Add(sec6_split_count[teacher] <= max_sec6_split_per_cycle)
        add_excess_over_one_penalty(sec6_split_count[teacher], len(p3_days), W_SEC6_SPLIT_GT1,
                                     f'sec6_split_excess_{semester}_{teacher}')

    # Defensive checks: recompute the true worst case for *this* dataset (not
    # a guess) so a broken priority ordering fails loudly instead of silently
    # mis-prioritizing if weights or dataset size change later.
    assert W_EXTRA_SUB > W_UNDER_TARGET and W_EXTRA_SUB > W_OVER_TARGET, (
        f'{semester}: W_EXTRA_SUB={W_EXTRA_SUB} must outrank W_UNDER_TARGET={W_UNDER_TARGET} '
        f'and W_OVER_TARGET={W_OVER_TARGET} -- one extra assignment must never be preferred '
        f'away by letting a slot sit further from the 2-teacher target')

    def worst_case_per_teacher():
        best = 0
        for f in range(len(days) + 1):
            p = len(days) - f
            free_part = f * (W_SEC6_USE + W_SEC6_COUNT) + max(0, f - 1) * W_SEC6_GT1
            split_part = p * W_SEC6_SPLIT_USE + max(0, p - 1) * W_SEC6_SPLIT_GT1
            best = max(best, free_part + split_part)
        return best
    max_sec6_penalty = len(teachers) * worst_case_per_teacher()
    assert min(W_UNDER_TARGET, W_OVER_TARGET) > max_sec6_penalty, (
        f'{semester}: W_UNDER_TARGET/W_OVER_TARGET do not dominate the worst-case '
        f'combined section-6 penalty {max_sec6_penalty} for {len(teachers)} '
        f'teachers x {len(days)} days')

    for teacher in pooled_teachers:
        pooled_sum = [normal_sub[(teacher, day, s)] for day in days for s in sections]
        pooled_total = model.NewIntVar(0, roster_config.cap_for(teacher, semester), f'pooled_total_{semester}_{teacher}')
        model.Add(pooled_total == sum(pooled_sum))
        objective_terms.append(-500 * pooled_total)

    model.Minimize(sum(objective_terms))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_search_workers = workers
    solver.parameters.log_search_progress = False
    if random_seed is not None:
        solver.parameters.random_seed = random_seed
    if progress is not None:
        progress(f'starting search (time budget {time_limit}s, {workers} parallel workers)...')
        status = solver.Solve(model, _ProgressCallback(progress))
    else:
        status = solver.Solve(model)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        if max_extra is not None:
            raise InfeasibleWithMaxExtra(semester, max_extra, solver.StatusName(status))
        raise RuntimeError(f'CP-SAT found no feasible solution for {semester}: status={solver.StatusName(status)}')

    long_rows = []
    coverage = collections.defaultdict(int)
    covered_by = collections.defaultdict(list)
    for teacher in teachers:
        for day in days:
            for s in sections:
                if solver.Value(sub[(teacher, day, s)]) == 1:
                    kind = 'extra' if solver.Value(extra_sub[(teacher, day, s)]) == 1 else (
                        'pooled' if roster_config.is_pooled(teacher) else (
                            'split' if is_modified[(teacher, day)] else 'full'))
                    coverage[(day, s)] += 1
                    covered_by[(day, s)].append((teacher, kind))

    for teacher in teachers:
        for day in days:
            for s in sections:
                if solver.Value(teach[(teacher, day, s)]) == 1:
                    long_rows.append((teacher, semester, day, s, 'TEACH', ''))
                elif 5 <= s <= 7 and solver.Value(lunch[(teacher, day, s)]) == 1:
                    long_rows.append((teacher, semester, day, s, 'LUNCH', ''))
                elif solver.Value(prep[(teacher, day, s)]) == 1:
                    detail = 'solo (paired with sub)' if solver.Value(solo_prep[(teacher, day, s)]) == 1 else ''
                    long_rows.append((teacher, semester, day, s, 'PREP', detail))
                elif solver.Value(extra_sub[(teacher, day, s)]) == 1:
                    long_rows.append((teacher, semester, day, s, 'EXTRA_SUB', 'extra'))
                elif solver.Value(normal_sub[(teacher, day, s)]) == 1:
                    kind = 'pooled' if roster_config.is_pooled(teacher) else ('split' if is_modified[(teacher, day)] else 'full')
                    long_rows.append((teacher, semester, day, s, 'SUB', kind))

    extras = [{'teacher': t, 'day': d, 'section': s, 'note': ''}
              for (d, s), lst in covered_by.items() for (t, kind) in lst if kind == 'extra']
    cap_exceptions = [{'slot': slot, 'count': cov, 'teachers': [t for t, _ in covered_by[slot]]}
                       for slot, cov in coverage.items() if cov > 2]
    under_target_slots = [{'slot': slot, 'count': cov, 'teachers': [t for t, _ in covered_by[slot]]}
                           for slot, cov in coverage.items() if cov == 1]

    pooled_usage = {}
    for teacher in pooled_teachers:
        used = sum(1 for (d, s), lst in covered_by.items() for (t, kind) in lst if t == teacher)
        pooled_usage[teacher] = {'used': used, 'cap': roster_config.cap_for(teacher, semester)}

    report = {
        'pooled_usage': pooled_usage,
        'extras': extras,
        'cap_exceptions': cap_exceptions,
        'under_target_slots': under_target_slots,
        'status': solver.StatusName(status),
        'objective': solver.ObjectiveValue(),
    }
    return long_rows, report
