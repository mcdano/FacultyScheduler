"""
Core faculty schedule solver support: the school's fixed bell-schedule
structure, workbook loading, and per-teacher/day enumeration of every valid
(lunch, prep, leftover-free) configuration.

  1. ROTATION/DAYS/SECTIONS/TARGET_COVERAGE below define the school's actual
     bell-schedule shape (7-day cycle, 4 periods/day, 9 sections/day, Period
     3 = 3 sections where every other period is 2) and are NOT config-driven
     -- that was a deliberate scope decision, not an oversight. Unlike the
     roster (see config.yaml / roster_config.py), this structure is woven
     into the constraint logic in this file and solver_cpsat.py, not just
     referenced as data -- e.g. the non-contiguous Period-3 split and the
     four-consecutive-day rule are both written assuming this exact shape.
     If the bell schedule ever actually changes, see README.md's "Fixed
     assumptions" section for exactly what would need to change and where.
  2. read_workbook()/build_teacher_data() load the roster workbook using
     whatever column names config.yaml specifies (roster_config.py) --
     this is the one piece of this file that IS config-driven.
  3. enumerate_day_configs()/build_teacher_plan() enumerate every valid
     per-day (teach, lunch, prep) layout, used by the CP-SAT model in
     solver_cpsat.py.
"""
import collections
import pandas as pd

ROTATION = {
    1: ['A', 'B', 'C', 'D'],
    2: ['E', 'F', 'G', 'A'],
    3: ['B', 'C', 'D', 'E'],
    4: ['F', 'G', 'A', 'B'],
    5: ['C', 'D', 'E', 'F'],
    6: ['G', 'A', 'B', 'C'],
    7: ['D', 'E', 'F', 'G'],
}
TEACHING_LETTERS = set('ABCDEFG')
DAYS = list(range(1, 8))
SECTIONS = list(range(1, 10))
# Per-slot coverage: >=1 teacher is the only hard requirement (spec section 5).
# 2 teachers per (day, section) sub-duty slot is a soft TARGET (redundancy in
# case one no-shows), not a cap -- both 1 (no backup) and 3+ (more than
# needed) are flagged, named deviations from it, per user request.
TARGET_COVERAGE = 2


def cyc_prev(d):
    return 7 if d == 1 else d - 1


def cyc_next(d):
    return 1 if d == 7 else d + 1


def read_workbook(path, roster_config):
    cols = roster_config.workbook_columns
    df = pd.read_excel(path, sheet_name=0, dtype=str)
    df.columns = [c.strip() for c in df.columns]
    for field in ('teacher_id', 'time', 'qtr'):
        df[cols[field]] = df[cols[field]].astype(str).str.strip().str.upper()
    df[cols['size']] = pd.to_numeric(df[cols['size']], errors='coerce').fillna(0).astype(int)
    return df


def build_teacher_data(df, roster_config):
    cols = roster_config.workbook_columns
    teacher_col, time_col, qtr_col, size_col = cols['teacher_id'], cols['time'], cols['qtr'], cols['size']

    teachers = sorted(df[teacher_col].dropna().astype(str).str.strip().str.upper().unique())
    semesters = ['S1', 'S2']
    letters = {sem: collections.defaultdict(set) for sem in semesters}
    letter_sz = {sem: collections.defaultdict(int) for sem in semesters}
    for _, row in df.iterrows():
        t = row[teacher_col]
        time = row[time_col]
        qtr = row[qtr_col]
        sz = int(row[size_col])
        if time not in TEACHING_LETTERS:
            continue
        for sem in semesters:
            if qtr == 'ALL' or qtr == sem:
                letters[sem][t].add(time)
                letter_sz[sem][(t, time)] += sz
    return teachers, letters, letter_sz


def contiguous_pairs(free_set):
    return [(s, s + 1) for s in range(1, 9) if s in free_set and (s + 1) in free_set]


class Config:
    __slots__ = ('teach', 'lunch', 'prep', 'solo', 'leftover',
                 'sub_pair_candidates', 'sub_single_candidates')

    def __init__(self, teach, lunch, prep, solo, leftover):
        self.teach = teach
        self.lunch = lunch
        self.prep = prep
        self.solo = solo
        self.leftover = leftover
        self.sub_pair_candidates = contiguous_pairs(leftover)
        if solo is not None:
            self.sub_single_candidates = sorted(
                n for n in (solo - 1, solo + 1) if n in leftover)
        else:
            self.sub_single_candidates = []


def day_structure(letters_set, day):
    letts = ROTATION[day]
    return tuple(letts[i] in letters_set for i in range(4))


def enumerate_day_configs(has_p1, has_p2, has_p3, has_p4, prep_required):
    base_teach = set()
    if has_p1:
        base_teach |= {1, 2}
    if has_p2:
        base_teach |= {3, 4}
    if has_p4:
        base_teach |= {8, 9}

    # Period-3 classes may be non-contiguous: {5,6}/{6,7} (a normal 68-min
    # block) or {5,7} with lunch at 6 in the middle -- all three 2-of-3
    # combinations are valid; whichever section isn't taught is that
    # teacher's lunch.
    p3_options = [({5, 6}, 7), ({6, 7}, 5), ({5, 7}, 6)] if has_p3 else [(set(), None)]

    configs = []
    for p3_teach, p3_free in p3_options:
        teach = frozenset(base_teach | p3_teach)
        free_all = frozenset(SECTIONS) - teach
        lunch_candidates = sorted(free_all & {5, 6, 7}) if p3_free is None else [p3_free]
        for lunch in lunch_candidates:
            R = free_all - {lunch}
            if prep_required == 0:
                configs.append(Config(teach, lunch, frozenset(), None, R))
                continue
            if prep_required == 2:
                for pair in contiguous_pairs(R):
                    prep = frozenset(pair)
                    leftover = R - prep
                    configs.append(Config(teach, lunch, prep, None, leftover))
                continue
            for pair in contiguous_pairs(R):
                R2 = R - set(pair)
                for solo in sorted(R2):
                    leftover = R2 - {solo}
                    prep = frozenset(pair) | {solo}
                    configs.append(Config(teach, lunch, prep, solo, leftover))
    return configs


def build_teacher_plan(teacher, letters_set):
    flags = {}
    for day in DAYS:
        has_p1, has_p2, has_p3, has_p4 = day_structure(letters_set, day)
        four_consec = has_p1 and has_p2 and has_p3 and has_p4
        flags[day] = dict(has_p=(has_p1, has_p2, has_p3, has_p4), four_consec=four_consec)
    for day in DAYS:
        flags[day]['modified'] = (not flags[day]['four_consec']) and (
            flags[cyc_prev(day)]['four_consec'] or flags[cyc_next(day)]['four_consec'])

    plan = {}
    for day in DAYS:
        f = flags[day]
        has_p1, has_p2, has_p3, has_p4 = f['has_p']
        if f['four_consec']:
            prep_required = 0
        elif f['modified']:
            prep_required = 3
        else:
            prep_required = 2
        configs = enumerate_day_configs(has_p1, has_p2, has_p3, has_p4, prep_required)
        plan[day] = dict(f, prep_required=prep_required, configs=configs, p1p2=has_p1 and has_p2)
    return plan
