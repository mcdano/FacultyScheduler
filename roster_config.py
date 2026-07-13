"""Loads and validates config.yaml -- the year-to-year roster configuration
(excluded teachers, pooled-substitute roster + caps, workbook column names)
that solver_core.py / solver_cpsat.py read, so a new year's roster changes
never require editing code.
"""
import os

import yaml

DEFAULT_COLUMNS = {
    'teacher_id': 'Tc#',
    'time': 'TIME',
    'qtr': 'QTR',
    'size': 'SZ',
}
# Resolved next to this file, not relative to the caller's working
# directory, so `load_config()` works the same regardless of where the
# script that calls it was invoked from.
DEFAULT_CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.yaml')


class RosterConfig:
    def __init__(self, excluded_teachers, pooled_substitutes, workbook_columns, max_lunch_section_size):
        self.excluded_teachers = excluded_teachers      # set[str]
        self.pooled_substitutes = pooled_substitutes    # dict[str, dict[str, int]]  id -> {semester: cap}
        self.workbook_columns = workbook_columns        # dict[str, str]  logical field -> actual column header
        self.max_lunch_section_size = max_lunch_section_size  # int -- cafeteria seats per lunch section

    def is_excluded(self, teacher):
        return teacher in self.excluded_teachers

    def is_pooled(self, teacher):
        return teacher in self.pooled_substitutes

    def cap_for(self, teacher, semester):
        return self.pooled_substitutes[teacher][semester]

    def has_lunch_cap(self):
        return self.max_lunch_section_size != -1


def load_config(path=DEFAULT_CONFIG_PATH):
    with open(path) as f:
        raw = yaml.safe_load(f) or {}

    excluded = {str(t).strip().upper() for t in raw.get('excluded_teachers', [])}

    pooled = {}
    for entry in raw.get('pooled_substitutes', []):
        teacher_id = str(entry['id']).strip().upper()
        cap = {str(sem): int(n) for sem, n in entry.get('cap', {}).items()}
        if not cap:
            raise ValueError(f"pooled_substitutes entry {teacher_id!r} has no cap values")
        pooled[teacher_id] = cap

    overlap = excluded & set(pooled)
    if overlap:
        raise ValueError(f"teachers cannot be both excluded and pooled-substitute: {overlap}")

    columns = dict(DEFAULT_COLUMNS)
    columns.update(raw.get('workbook_columns', {}))
    missing = set(DEFAULT_COLUMNS) - set(columns)
    if missing:
        raise ValueError(f"workbook_columns missing required field(s): {missing}")

    if 'max_lunch_section_size' not in raw:
        raise ValueError("config is missing required field 'max_lunch_section_size'")
    max_lunch_section_size = int(raw['max_lunch_section_size'])
    if max_lunch_section_size <= 0 and max_lunch_section_size != -1:
        raise ValueError(
            f"max_lunch_section_size must be positive, or -1 to disable the cap, got {max_lunch_section_size}")

    return RosterConfig(excluded, pooled, columns, max_lunch_section_size)
