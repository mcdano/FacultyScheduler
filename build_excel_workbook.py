"""Builds the formatted Excel schedule workbook -- the script you actually run.

Produces Summary, Exceptions, Period3 Lunch Balance, per-semester Grids,
Sub Duty Grid, and Full Detail sheets. The Summary sheet's notes describe
whichever pooled substitutes config.yaml actually lists.

Run (from this project's folder):
    python build_excel_workbook.py [workbook.xlsx] [output.xlsx] [--config path/to/config.yaml]
"""
import os
import sys
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

import solver_core as sc
import roster_config as rcmod
from generate_schedule import solve_and_report, _status

_HERE = os.path.dirname(os.path.abspath(__file__))

args = list(sys.argv[1:])
CONFIG_PATH = os.path.join(_HERE, 'config.yaml')
if '--config' in args:
    i = args.index('--config')
    CONFIG_PATH = args[i + 1]
    del args[i:i + 2]
SRC = args[0] if len(args) > 0 else "AI spd tchr sub(1).xlsx"
OUT = args[1] if len(args) > 1 else "Faculty_Substitute_Schedule.xlsx"

FONT = 'Arial'
ROLE_FILL = {
    'TEACH': PatternFill('solid', start_color='D9E1F2', end_color='D9E1F2'),
    'LUNCH': PatternFill('solid', start_color='FFF2CC', end_color='FFF2CC'),
    'PREP': PatternFill('solid', start_color='D5E8D4', end_color='D5E8D4'),
    'SUB': PatternFill('solid', start_color='F8CBAD', end_color='F8CBAD'),
    'EXTRA_SUB': PatternFill('solid', start_color='FF7C7C', end_color='FF7C7C'),
}
ROLE_CODE = {'TEACH': 'T', 'LUNCH': 'L', 'PREP': 'P', 'SUB': 'S', 'EXTRA_SUB': 'X'}
THIN = Side(style='thin', color='BFBFBF')
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

roster = rcmod.load_config(CONFIG_PATH)
long_all, summary_df, exceptions_df = solve_and_report(SRC, CONFIG_PATH)

_status('Schedule solved and validated. Building the Excel workbook...')
wb = Workbook()
wb.remove(wb.active)

# ---------------- Summary sheet ----------------
ws = wb.create_sheet('Summary')
ws['A1'] = 'Faculty Substitute-Duty Schedule -- Summary'
ws['A1'].font = Font(name=FONT, size=14, bold=True)
ws.append([])
headers = list(summary_df.columns)
ws.append(headers)
for c in range(1, len(headers) + 1):
    cell = ws.cell(row=3, column=c)
    cell.font = Font(name=FONT, bold=True, color='FFFFFF')
    cell.fill = PatternFill('solid', start_color='4472C4', end_color='4472C4')
    cell.alignment = Alignment(horizontal='center', wrap_text=True)
for _, row in summary_df.iterrows():
    ws.append(list(row))
for r in range(3, 3 + len(summary_df) + 1):
    for c in range(1, len(headers) + 1):
        ws.cell(row=r, column=c).border = BORDER
        ws.cell(row=r, column=c).font = Font(name=FONT)
for c in range(1, len(headers) + 1):
    ws.column_dimensions[get_column_letter(c)].width = 24
ws.freeze_panes = 'A4'

note_row = 3 + len(summary_df) + 2
pooled_desc = ', '.join(
    f"{tid} (cap {'/'.join(f'{sem} {n}' for sem, n in cap.items())})"
    for tid, cap in roster.pooled_substitutes.items()
) or 'none configured'
notes = [
    "Every one of the 63 (day, section) slots is covered in both semesters (spec section 5, hard requirement).",
    f"Pooled-substitute usage is maximized up to each one's per-semester cap, per spec section 7: {pooled_desc}.",
    f"{sc.TARGET_COVERAGE} teachers per slot is a soft TARGET (redundancy in case one no-shows), not a hard cap -- both",
    f"'below target' (only 1, no backup) and 'above target' ({sc.TARGET_COVERAGE}+) slots are flagged, named deviations,",
    "used only when the structure of a teacher's own schedule makes hitting the target impossible that day.",
    "'Extra assignments' are flagged, non-standard single-section substitute duties (spec section 8.2), used only",
    "after the pooled-substitute capped pool(s) were exhausted.",
]
for i, n in enumerate(notes):
    ws.cell(row=note_row + i, column=1, value=n).font = Font(name=FONT, italic=True, size=9)

# ---------------- Exceptions sheet ----------------
ws = wb.create_sheet('Exceptions')
ws['A1'] = 'Flagged Exceptions (spec sections 5 & 8)'
ws['A1'].font = Font(name=FONT, size=14, bold=True)
ws.append([])
headers = list(exceptions_df.columns)
ws.append(headers)
for c in range(1, len(headers) + 1):
    cell = ws.cell(row=3, column=c)
    cell.font = Font(name=FONT, bold=True, color='FFFFFF')
    cell.fill = PatternFill('solid', start_color='C00000', end_color='C00000')
    cell.alignment = Alignment(horizontal='center')
for _, row in exceptions_df.iterrows():
    ws.append(list(row))
for r in range(3, 3 + len(exceptions_df) + 1):
    for c in range(1, len(headers) + 1):
        ws.cell(row=r, column=c).border = BORDER
        ws.cell(row=r, column=c).font = Font(name=FONT)
widths = [12, 32, 12, 10, 10, 40]
for c, w in enumerate(widths, start=1):
    ws.column_dimensions[get_column_letter(c)].width = w
ws.freeze_panes = 'A4'

# ---------------- Period-3 Lunch Balance sheet ----------------
df_src = sc.read_workbook(SRC, roster)
teachers_src, letters_src, letter_sz_src = sc.build_teacher_data(df_src, roster)

ws = wb.create_sheet('Period3 Lunch Balance')
ws['A1'] = 'Period-3 Lunch Section Balance (SZ-weighted headcount) -- by Day'
ws['A1'].font = Font(name=FONT, size=14, bold=True)
ws.append([])
ws.append(['Each teacher\'s Period-3 course size is attributed to whichever of sections 5/6/7 they are'])
ws.append(['assigned lunch that day. Section 6 lunch requires a non-contiguous Period-3 class ({5,7} taught).'])
for r in (3, 4):
    ws.cell(row=r, column=1).font = Font(name=FONT, italic=True, size=9)
row = 6
for semester in ['S1', 'S2']:
    letters_sem = letters_src[semester]
    sz_sem = letter_sz_src[semester]
    sem_df = long_all[long_all['Semester'] == semester]
    lunch_rows = sem_df[sem_df['Role'] == 'LUNCH']
    daily = {d: {5: 0, 6: 0, 7: 0} for d in sc.DAYS}
    for r_ in lunch_rows.itertuples(index=False):
        t, day, s = r_.Teacher, r_.Day, r_.Section
        tletters = letters_sem.get(t, set())
        letter = sc.ROTATION[day][2]
        if letter in tletters:
            daily[day][s] += sz_sem.get((t, letter), 0)

    ws.cell(row=row, column=1, value=semester).font = Font(name=FONT, size=12, bold=True)
    row += 1
    headers = ['Day', 'Section 5', 'Section 6', 'Section 7', 'Daily Total', 'Spread (max-min)']
    for c, h in enumerate(headers, start=1):
        cell = ws.cell(row=row, column=c, value=h)
        cell.font = Font(name=FONT, bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', start_color='4472C4', end_color='4472C4')
        cell.alignment = Alignment(horizontal='center')
        cell.border = BORDER
    row += 1
    totals = {5: 0, 6: 0, 7: 0}
    for day in sc.DAYS:
        v5, v6, v7 = daily[day][5], daily[day][6], daily[day][7]
        tot = v5 + v6 + v7
        spread = max(v5, v6, v7) - min(v5, v6, v7)
        totals[5] += v5
        totals[6] += v6
        totals[7] += v7
        for c, v in enumerate([day, v5, v6, v7, tot, spread], start=1):
            cell = ws.cell(row=row, column=c, value=v)
            cell.alignment = Alignment(horizontal='center')
            cell.font = Font(name=FONT)
            cell.border = BORDER
        row += 1
    ws.cell(row=row, column=1, value='Total').font = Font(name=FONT, bold=True)
    ws.cell(row=row, column=1).border = BORDER
    for c, s in zip((2, 3, 4), (5, 6, 7)):
        cell = ws.cell(row=row, column=c, value=totals[s])
        cell.font = Font(name=FONT, bold=True)
        cell.alignment = Alignment(horizontal='center')
        cell.border = BORDER
    row += 3
for c in range(1, 7):
    ws.column_dimensions[get_column_letter(c)].width = 14
ws.freeze_panes = 'A6'

# ---------------- Teacher Lunch Sizes sheet ----------------
_status('Writing teacher lunch block sizes...')
LUNCH_SECTIONS = [5, 6, 7]
ws = wb.create_sheet('Teacher Lunch Sizes')
ws['A1'] = "Teacher Lunch Block Sizes -- students in each teacher's Period-3 class, by lunch section"
ws['A1'].font = Font(name=FONT, size=14, bold=True)
ws.append([])
ws.append(["Each teacher has lunch at exactly one of sections 5/6/7 per day (R4). '-' = not that teacher's"])
ws.append(["lunch section that day. A number = that teacher's lunch section, sized by their Period-3 class"])
ws.append(["(0 = it is their lunch section but they have no Period-3 class that day). Use this to manually"])
ws.append(["reassign individual teachers between lunch sections to rebalance Period3 Lunch Balance totals."])
for r in (3, 4, 5, 6):
    ws.cell(row=r, column=1).font = Font(name=FONT, italic=True, size=9)
row = 8
for semester in ['S1', 'S2']:
    letters_sem = letters_src[semester]
    sz_sem = letter_sz_src[semester]
    sem_df = long_all[long_all['Semester'] == semester]
    lunch_rows = sem_df[sem_df['Role'] == 'LUNCH']
    teachers = sorted(sem_df['Teacher'].unique())
    lunch_section = {(r_.Teacher, r_.Day): r_.Section for r_ in lunch_rows.itertuples(index=False)}

    ws.cell(row=row, column=1, value=semester).font = Font(name=FONT, size=12, bold=True)
    row += 1
    header_row1, header_row2 = row, row + 1
    ws.cell(row=header_row1, column=1, value='Teacher').font = Font(name=FONT, bold=True)
    ws.merge_cells(start_row=header_row1, start_column=1, end_row=header_row2, end_column=1)
    col = 2
    for day in sc.DAYS:
        ws.merge_cells(start_row=header_row1, start_column=col, end_row=header_row1, end_column=col + 2)
        c1 = ws.cell(row=header_row1, column=col, value=f'Day {day}')
        c1.font = Font(name=FONT, bold=True, color='FFFFFF')
        c1.fill = PatternFill('solid', start_color='4472C4', end_color='4472C4')
        c1.alignment = Alignment(horizontal='center')
        for i, section in enumerate(LUNCH_SECTIONS):
            sc_cell = ws.cell(row=header_row2, column=col + i, value=f'Sec {section}')
            sc_cell.font = Font(name=FONT, bold=True, size=8, color='FFFFFF')
            sc_cell.fill = PatternFill('solid', start_color='4472C4', end_color='4472C4')
            sc_cell.alignment = Alignment(horizontal='center')
        col += 3
    row = header_row2 + 1
    for t in teachers:
        tc = ws.cell(row=row, column=1, value=t)
        tc.font = Font(name=FONT, bold=True)
        tc.border = BORDER
        tletters = letters_sem.get(t, set())
        col = 2
        for day in sc.DAYS:
            section = lunch_section.get((t, day))
            letter = sc.ROTATION[day][2]
            size = sz_sem.get((t, letter), 0) if letter in tletters else 0
            for i, sec in enumerate(LUNCH_SECTIONS):
                cell = ws.cell(row=row, column=col + i)
                cell.alignment = Alignment(horizontal='center')
                cell.font = Font(name=FONT, size=9)
                cell.border = BORDER
                if sec == section:
                    cell.value = size
                    cell.fill = ROLE_FILL['LUNCH']
                else:
                    cell.value = '-'
            col += 3
        row += 1

    first_data_row, last_data_row = header_row2 + 1, row - 1
    tc = ws.cell(row=row, column=1, value='Total')
    tc.font = Font(name=FONT, bold=True)
    tc.fill = PatternFill('solid', start_color='D9D9D9', end_color='D9D9D9')
    tc.border = BORDER
    for c in range(2, 2 + 3 * len(sc.DAYS)):
        col_letter = get_column_letter(c)
        cell = ws.cell(row=row, column=c,
                        value=f'=SUM({col_letter}{first_data_row}:{col_letter}{last_data_row})')
        cell.font = Font(name=FONT, bold=True, size=9)
        cell.fill = PatternFill('solid', start_color='D9D9D9', end_color='D9D9D9')
        cell.alignment = Alignment(horizontal='center')
        cell.border = BORDER
    row += 3

ws.column_dimensions['A'].width = 22
for c in range(2, 2 + 21):
    ws.column_dimensions[get_column_letter(c)].width = 7
ws.freeze_panes = 'B11'

# ---------------- Grid sheets (one per semester) ----------------
_status('Writing per-teacher weekly grids...')
for semester in ['S1', 'S2']:
    sem_df = long_all[long_all['Semester'] == semester]
    teachers = sorted(sem_df['Teacher'].unique())
    role_lookup = {}
    for _, r in sem_df.iterrows():
        key = (r['Teacher'], r['Day'], r['Section'])
        cur = role_lookup.get(key)
        if cur is None or r['Role'] in ('SUB', 'EXTRA_SUB'):
            role_lookup[key] = r['Role']

    ws = wb.create_sheet(f'{semester} Grid')
    ws['A1'] = f'{semester} -- Full Weekly Schedule (T=Teach, L=Lunch, P=Prep, S=Sub, X=Extra Sub)'
    ws['A1'].font = Font(name=FONT, size=13, bold=True)

    header_row1, header_row2, header_row3 = 3, 4, 5
    ws.cell(row=header_row1, column=1, value='Teacher').font = Font(name=FONT, bold=True)
    ws.merge_cells(start_row=header_row1, start_column=1, end_row=header_row3, end_column=1)
    col = 2
    for day in sc.DAYS:
        ws.merge_cells(start_row=header_row1, start_column=col, end_row=header_row1, end_column=col + 8)
        c1 = ws.cell(row=header_row1, column=col, value=f'Day {day}')
        c1.font = Font(name=FONT, bold=True, color='FFFFFF')
        c1.fill = PatternFill('solid', start_color='4472C4', end_color='4472C4')
        c1.alignment = Alignment(horizontal='center')
        for i, period_label in enumerate(['P1', 'P1', 'P2', 'P2', 'P3', 'P3', 'P3', 'P4', 'P4']):
            pc = ws.cell(row=header_row2, column=col + i, value=period_label)
            pc.font = Font(name=FONT, bold=True, size=8)
            pc.alignment = Alignment(horizontal='center')
            sc_cell = ws.cell(row=header_row3, column=col + i, value=str(i + 1))
            sc_cell.font = Font(name=FONT, bold=True, size=8)
            sc_cell.alignment = Alignment(horizontal='center')
        col += 9

    r = header_row3 + 1
    for t in teachers:
        ws.cell(row=r, column=1, value=t).font = Font(name=FONT, bold=True)
        col = 2
        for day in sc.DAYS:
            for section in sc.SECTIONS:
                role = role_lookup.get((t, day, section))
                cell = ws.cell(row=r, column=col)
                if role:
                    cell.value = ROLE_CODE[role]
                    cell.fill = ROLE_FILL[role]
                cell.alignment = Alignment(horizontal='center')
                cell.border = BORDER
                cell.font = Font(name=FONT, size=9)
                col += 1
        r += 1

    ws.column_dimensions['A'].width = 10
    for c in range(2, 2 + 63):
        ws.column_dimensions[get_column_letter(c)].width = 3.2
    ws.freeze_panes = ws.cell(row=header_row3 + 1, column=2).coordinate

# ---------------- Sub Duty Grid sheet ----------------
_status('Writing the substitute duty roster grid...')
ABOVE_TARGET_FILL = PatternFill('solid', start_color='FFD966', end_color='FFD966')
BELOW_TARGET_FILL = PatternFill('solid', start_color='BDD7EE', end_color='BDD7EE')

ws = wb.create_sheet('Sub Duty Grid')
ws['A1'] = 'Substitute Duty Roster -- who is on duty, by Section and Day'
ws['A1'].font = Font(name=FONT, size=14, bold=True)
ws.append([])
ws.append([f'Peach = normal SUB (at the {sc.TARGET_COVERAGE}-teacher target). Red = flagged EXTRA_SUB (section 8.2). '
           f'Amber = above target ({sc.TARGET_COVERAGE}+, named on Exceptions). Blue = below target (only 1, no backup, named on Exceptions).'])
ws.cell(row=3, column=1).font = Font(name=FONT, italic=True, size=9)

row = 5
for semester in ['S1', 'S2']:
    sem_df = long_all[long_all['Semester'] == semester]
    sub_df = sem_df[sem_df['Role'].isin(['SUB', 'EXTRA_SUB'])]
    slot_teachers = {}
    for r_ in sub_df.itertuples(index=False):
        slot_teachers.setdefault((r_.Day, r_.Section), []).append((r_.Teacher, r_.Role))

    ws.cell(row=row, column=1, value=semester).font = Font(name=FONT, size=12, bold=True)
    row += 1
    header_row = row
    hc = ws.cell(row=header_row, column=1, value='Section')
    hc.font = Font(name=FONT, bold=True, color='FFFFFF')
    hc.fill = PatternFill('solid', start_color='4472C4', end_color='4472C4')
    hc.border = BORDER
    hc.alignment = Alignment(horizontal='center')
    for i, day in enumerate(sc.DAYS):
        c = 2 + i
        cell = ws.cell(row=header_row, column=c, value=f'Day {day}')
        cell.font = Font(name=FONT, bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', start_color='4472C4', end_color='4472C4')
        cell.alignment = Alignment(horizontal='center')
        cell.border = BORDER
    row += 1
    for section in sc.SECTIONS:
        sc_cell = ws.cell(row=row, column=1, value=section)
        sc_cell.font = Font(name=FONT, bold=True)
        sc_cell.alignment = Alignment(horizontal='center')
        sc_cell.border = BORDER
        for i, day in enumerate(sc.DAYS):
            c = 2 + i
            entries = slot_teachers.get((day, section), [])
            names = ', '.join(t for t, role in entries)
            cell = ws.cell(row=row, column=c, value=names)
            cell.alignment = Alignment(horizontal='center', wrap_text=True)
            cell.font = Font(name=FONT, size=9)
            cell.border = BORDER
            if any(role == 'EXTRA_SUB' for t, role in entries):
                cell.fill = ROLE_FILL['EXTRA_SUB']
            elif len(entries) > sc.TARGET_COVERAGE:
                cell.fill = ABOVE_TARGET_FILL
            elif len(entries) == 1:
                cell.fill = BELOW_TARGET_FILL
            elif entries:
                cell.fill = ROLE_FILL['SUB']
        row += 1
    row += 2

ws.column_dimensions['A'].width = 10
for c in range(2, 9):
    ws.column_dimensions[get_column_letter(c)].width = 18
ws.freeze_panes = 'B6'

# ---------------- Full detail (long format) ----------------
_status(f'Writing the full detail sheet ({len(long_all)} rows)...')
ws = wb.create_sheet('Full Detail')
headers = list(long_all.columns)
ws.append(headers)
for c in range(1, len(headers) + 1):
    cell = ws.cell(row=1, column=c)
    cell.font = Font(name=FONT, bold=True, color='FFFFFF')
    cell.fill = PatternFill('solid', start_color='4472C4', end_color='4472C4')
for row in long_all.itertuples(index=False):
    ws.append(list(row))
for c, w in zip(range(1, 7), [10, 10, 8, 10, 12, 28]):
    ws.column_dimensions[get_column_letter(c)].width = w
ws.freeze_panes = 'A2'

_status(f'Saving {OUT} ...')
wb.save(OUT)
_status(f'Done. Saved {OUT} -- open it in Excel to review.')
print()
print(summary_df.to_string(index=False))
