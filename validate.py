"""Independent validator -- re-derives every hard rule from the raw teacher
data and checks the solver's output against it from scratch, rather than
trusting the solver's own bookkeeping. Teacher categorization (excluded /
pooled-substitute) comes from a RosterConfig, and loops over every pooled
substitute rather than assuming a single specific teacher.
"""
import collections
import solver_core as sc
import solver_cpsat as scp


def validate_long(semester, long_df, letters, letter_sz, roster_config):
    problems = []
    info = []
    letters_sem = letters[semester]

    by_td = collections.defaultdict(lambda: collections.defaultdict(list))
    for row in long_df.itertuples(index=False):
        by_td[row.Teacher][row.Day].append((row.Section, row.Role))

    eligible = [t for t in by_td if not roster_config.is_excluded(t) and not roster_config.is_pooled(t)]

    for t, days_map in by_td.items():
        tletters = letters_sem.get(t, set())
        four_consec_days = set()
        for day in sc.DAYS:
            has_p1 = sc.ROTATION[day][0] in tletters
            has_p2 = sc.ROTATION[day][1] in tletters
            has_p3 = sc.ROTATION[day][2] in tletters
            has_p4 = sc.ROTATION[day][3] in tletters
            if has_p1 and has_p2 and has_p3 and has_p4:
                four_consec_days.add(day)
        modified_days = {
            day for day in sc.DAYS
            if day not in four_consec_days
            and (sc.cyc_prev(day) in four_consec_days or sc.cyc_next(day) in four_consec_days)
        }

        for day in sc.DAYS:
            rows = days_map.get(day, [])
            sections_seen = [s for s, role in rows]
            if len(sections_seen) != len(set(sections_seen)):
                problems.append(f"{t} day{day}: a section has more than one role assigned ({rows})")

            teach_secs = {s for s, role in rows if role == 'TEACH'}
            lunch_secs = [s for s, role in rows if role == 'LUNCH']
            prep_secs = {s for s, role in rows if role == 'PREP'}
            sub_secs = [s for s, role in rows if role == 'SUB']

            has_p1 = sc.ROTATION[day][0] in tletters
            has_p2 = sc.ROTATION[day][1] in tletters
            has_p3 = sc.ROTATION[day][2] in tletters
            has_p4 = sc.ROTATION[day][3] in tletters
            expected_base = set()
            if has_p1:
                expected_base |= {1, 2}
            if has_p2:
                expected_base |= {3, 4}
            if has_p4:
                expected_base |= {8, 9}
            if not expected_base <= teach_secs:
                problems.append(f"{t} day{day}: missing expected TEACH sections {expected_base - teach_secs}")
            non_p3_extra = (teach_secs - {5, 6, 7}) - expected_base
            if non_p3_extra:
                problems.append(f"{t} day{day}: unexpected TEACH sections {non_p3_extra}")
            p3_teach = teach_secs & {5, 6, 7}
            if has_p3:
                if p3_teach not in ({5, 6}, {6, 7}, {5, 7}):
                    problems.append(f"{t} day{day}: period-3 TEACH sections {p3_teach} not a valid 2-of-3 combination")
            elif p3_teach:
                problems.append(f"{t} day{day}: teaching in {p3_teach} with no period-3 class")

            if len(lunch_secs) != 1:
                problems.append(f"{t} day{day}: lunch sections = {lunch_secs}, expected exactly 1")
            elif lunch_secs[0] not in (5, 6, 7):
                problems.append(f"{t} day{day}: lunch section {lunch_secs[0]} not in 5/6/7")
            elif lunch_secs[0] in teach_secs:
                problems.append(f"{t} day{day}: lunch overlaps own teaching")

            if teach_secs & prep_secs:
                problems.append(f"{t} day{day}: teach overlaps prep")
            if set(sub_secs) & teach_secs:
                problems.append(f"{t} day{day} sub overlaps own teaching")
            if lunch_secs and set(sub_secs) & set(lunch_secs):
                problems.append(f"{t} day{day} sub overlaps own lunch")
            if set(sub_secs) & prep_secs:
                problems.append(f"{t} day{day} sub overlaps own prep")

            if day in four_consec_days:
                if prep_secs:
                    problems.append(f"{t} day{day}: four-consec day has nonzero prep {prep_secs}")
                if sub_secs:
                    problems.append(f"{t} day{day}: four-consec day has required sub duty {sub_secs}")
            elif day in modified_days:
                if len(prep_secs) != 3:
                    problems.append(f"{t} day{day}: modified day has {len(prep_secs)} prep sections, expected 3")
                if len(sub_secs) > 1:
                    problems.append(f"{t} day{day}: modified day has {len(sub_secs)} required sub sections, expected <=1")
                elif len(sub_secs) == 1:
                    sub_sec = sub_secs[0]
                    valid_pairing = False
                    for solo in prep_secs:
                        pair = prep_secs - {solo}
                        if len(pair) == 2 and max(pair) - min(pair) == 1 and abs(solo - sub_sec) == 1:
                            valid_pairing = True
                            break
                    if not valid_pairing:
                        problems.append(f"{t} day{day}: sub@{sub_sec} not adjacent to a valid solo-prep/pair decomposition of {prep_secs}")
            else:
                if len(prep_secs) != 2 or max(prep_secs) - min(prep_secs) != 1:
                    problems.append(f"{t} day{day}: normal day prep {prep_secs} is not a contiguous 2-section block")

    for t in eligible:
        days_map = by_td.get(t, {})
        total_required = sum(1 for day, rows in days_map.items() for (s, role) in rows if role == 'SUB')
        if total_required != 2:
            problems.append(f"{t}: required sub total = {total_required}, expected 2")

    for t in roster_config.excluded_teachers:
        if t in by_td:
            bad = [(day, s, role) for day, rows in by_td[t].items() for (s, role) in rows if role in ('SUB', 'EXTRA_SUB')]
            if bad:
                problems.append(f"{t} (excluded) has sub assignments: {bad}")

    for t in roster_config.pooled_substitutes:
        if t not in by_td:
            continue
        total = sum(1 for day, rows in by_td[t].items() for (s, role) in rows if role in ('SUB', 'EXTRA_SUB'))
        cap = roster_config.cap_for(t, semester)
        if total > cap:
            problems.append(f"{t} total subs {total} exceeds cap {cap}")
        else:
            info.append(f"{t} used {total}/{cap}")
        pooled_extra = [(day, s) for day, rows in by_td[t].items() for (s, role) in rows if role == 'EXTRA_SUB']
        if pooled_extra:
            problems.append(f"{t} has EXTRA_SUB assignments (spec 8.2 excludes pooled substitutes): {pooled_extra}")

    recomputed = collections.defaultdict(int)
    recomputed_by = collections.defaultdict(list)
    for t, days_map in by_td.items():
        for day, rows in days_map.items():
            for s, role in rows:
                if role in ('SUB', 'EXTRA_SUB'):
                    recomputed[(day, s)] += 1
                    recomputed_by[(day, s)].append(t)
    all_slots = [(d, s) for d in sc.DAYS for s in sc.SECTIONS]
    zero = [slot for slot in all_slots if recomputed[slot] == 0]
    if zero:
        problems.append(f"UNCOVERED slots (recomputed independently): {zero}")
    else:
        info.append("All 63 (day,section) slots covered (independently recomputed).")

    over = [(slot, recomputed[slot], recomputed_by[slot]) for slot in all_slots if recomputed[slot] > sc.TARGET_COVERAGE]
    for slot, cnt, tlist in over:
        info.append(f"OVER TARGET (>{sc.TARGET_COVERAGE}, by necessity) {slot}: {cnt} teachers {tlist}")
    under = [(slot, recomputed[slot], recomputed_by[slot]) for slot in all_slots if recomputed[slot] == 1]
    for slot, cnt, tlist in under:
        info.append(f"UNDER TARGET (only 1, no backup) {slot}: {tlist}")

    # R14 -- no lunch section (5/6/7) may exceed the configured cafeteria
    # capacity on any day, recomputed independently from each teacher's
    # actual Period-3 class size rather than trusting the solver's sz_load.
    # A configured cap of -1 means the rule is disabled -- skip the check.
    if roster_config.has_lunch_cap():
        sz_load = collections.defaultdict(int)
        for t, days_map in by_td.items():
            tletters = letters_sem.get(t, set())
            for day, rows in days_map.items():
                letter = sc.ROTATION[day][2]
                if letter not in tletters:
                    continue
                lunch_secs = [s for s, role in rows if role == 'LUNCH']
                if len(lunch_secs) == 1:
                    sz_load[(day, lunch_secs[0])] += letter_sz[semester].get((t, letter), 0)
        over_cap = [(slot, load) for slot, load in sz_load.items() if load > roster_config.max_lunch_section_size]
        if over_cap:
            problems.append(f"lunch sections over the {roster_config.max_lunch_section_size}-seat cap "
                             f"(recomputed independently): {sorted(over_cap)}")

    # R13 -- a teacher may use the non-contiguous Period-3 split (lunch
    # landing at section 6 on a day that teacher has a Period-3 class) at
    # most once per cycle normally, or twice if the R14 cafeteria cap is
    # enabled (the extra split is the flexibility R14 needs to hit its cap).
    max_split = (scp.MAX_SEC6_SPLIT_PER_CYCLE_WITH_CAP if roster_config.has_lunch_cap()
                 else scp.MAX_SEC6_SPLIT_PER_CYCLE_NO_CAP)
    for t, days_map in by_td.items():
        tletters = letters_sem.get(t, set())
        split_count = 0
        for day, rows in days_map.items():
            if sc.ROTATION[day][2] not in tletters:
                continue
            lunch_secs = [s for s, role in rows if role == 'LUNCH']
            if lunch_secs == [6]:
                split_count += 1
        if split_count > max_split:
            problems.append(f"{t}: {split_count} Period-3 splits (lunch@6) exceeds "
                             f"cap of {max_split} (recomputed independently)")

    return problems, info
