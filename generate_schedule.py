"""Orchestrates the faculty scheduling pipeline.

Reads config.yaml (excluded teachers, pooled-substitute roster + caps,
workbook column names) via roster_config.py, then runs the CP-SAT engine
(solver_cpsat.py) and an independent validator (validate.py) that
re-derives every rule from scratch rather than trusting the solver's own
bookkeeping. See Scheduling_Rules.md for the full rule set.

For a new year: update config.yaml rather than editing code (teacher
names, pooled-substitute caps, and workbook column names if that year's
spreadsheet renamed a column).

Note: there is no pure-Python fallback engine here -- this pipeline only
drives the CP-SAT engine, so `ortools` must be installed.

Run (from this project's folder):
    python generate_schedule.py [path-to-workbook.xlsx] [--config path-to-config.yaml]
"""
import os
import time

import pandas as pd

import roster_config as rcmod
import solver_core as sc
import solver_cpsat as scp
import validate as v

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG_PATH = os.path.join(_HERE, 'config.yaml')


def _status(msg):
    print(f'[{time.strftime("%H:%M:%S")}] {msg}', flush=True)


def solve_and_report(workbook_path, config_path=DEFAULT_CONFIG_PATH):
    _status(f'Loading roster configuration from {config_path} ...')
    roster = rcmod.load_config(config_path)
    _status(f'Reading workbook: {workbook_path} ...')
    df_in = sc.read_workbook(workbook_path, roster)
    teachers, letters, letter_sz = sc.build_teacher_data(df_in, roster)
    _status(f'Loaded {len(teachers)} teachers.')

    all_long = []
    summaries = []
    exceptions = []
    for semester in ['S1', 'S2']:
        _status(f'Solving {semester} -- this can take several minutes, especially the first time. '
                 f'Progress updates will print below as the solver improves its answer; a long gap '
                 f'without one does not mean it has stopped.')
        t0 = time.time()
        rows, report = scp.solve_semester(semester, teachers, letters, letter_sz, roster,
                                           progress=lambda msg, sem=semester: _status(f'  [{sem}] {msg}'))
        _status(f'{semester} solve finished in {time.time() - t0:.0f}s (status={report["status"]}).')
        long_df = pd.DataFrame(rows, columns=['Teacher', 'Semester', 'Day', 'Section', 'Role', 'Detail'])

        _status(f'Validating {semester} ...')
        problems, info = v.validate_long(semester, long_df, letters, letter_sz, roster)
        if problems:
            raise RuntimeError(f"{semester} failed validation: {problems}")
        _status(f'{semester} validated OK -- all rules independently confirmed.')

        all_long.append(long_df)

        covered = {(row.Day, row.Section) for row in long_df.itertuples(index=False) if row.Role in ('SUB', 'EXTRA_SUB')}
        summary_row = {
            'Semester': semester,
            'Engine': 'cpsat',
            'Slots covered (of 63)': len(covered),
            'Extra assignments (8.2 closer)': len(report['extras']),
            'Slots below 2-teacher target (only 1, by name)': len(report['under_target_slots']),
            'Slots above 2-teacher target (unavoidable, by name)': len(report['cap_exceptions']),
        }
        for teacher, usage in report['pooled_usage'].items():
            summary_row[f'{teacher} substitute sections used'] = usage['used']
            summary_row[f'{teacher} cap'] = usage['cap']
        summaries.append(summary_row)

        for e in report['extras']:
            exceptions.append({'Semester': semester, 'Type': 'EXTRA_SUB (section 8.2)',
                                'Teacher': e['teacher'], 'Day': e['day'], 'Section': e['section'],
                                'Note': e.get('note', '')})
        for c in report['cap_exceptions']:
            exceptions.append({'Semester': semester, 'Type': '>2 TEACHERS/SLOT (above target)',
                                'Teacher': ', '.join(c['teachers']), 'Day': c['slot'][0],
                                'Section': c['slot'][1], 'Note': f"count={c['count']}"})
        for u in report['under_target_slots']:
            exceptions.append({'Semester': semester, 'Type': 'SINGLE COVERAGE (below target, no backup)',
                                'Teacher': ', '.join(u['teachers']), 'Day': u['slot'][0],
                                'Section': u['slot'][1], 'Note': 'count=1'})

    long_all = pd.concat(all_long, ignore_index=True)
    summary_df = pd.DataFrame(summaries)
    exceptions_df = pd.DataFrame(exceptions)
    return long_all, summary_df, exceptions_df


if __name__ == '__main__':
    import sys
    args = list(sys.argv[1:])
    config_path = DEFAULT_CONFIG_PATH
    if '--config' in args:
        i = args.index('--config')
        config_path = args[i + 1]
        del args[i:i + 2]
    workbook_path = args[0] if args else "AI spd tchr sub(1).xlsx"

    long_all, summary_df, exceptions_df = solve_and_report(workbook_path, config_path)
    long_all.to_csv('schedule_long.csv', index=False)
    summary_df.to_csv('summary.csv', index=False)
    exceptions_df.to_csv('exceptions.csv', index=False)
    print(summary_df.to_string(index=False))
    print()
    print(exceptions_df.to_string(index=False))
    print()
    print("rows:", len(long_all))
