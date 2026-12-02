"""Reference repair: keep original layout and use full cloned models for scenarios."""
import json
from pathlib import Path
import subprocess
import tempfile

import openpyxl
from openpyxl.formula.translate import Translator
from openpyxl.workbook.properties import CalcProperties

from model import calculate

ROOT = Path(__file__).resolve().parent
p = json.loads((ROOT / 'inputs.json').read_text())
wb = openpyxl.load_workbook(ROOT / 'broken.xlsx')
s = wb['DCF']
for row, hrow in [(6,4),(8,5),(10,6),(14,8),(15,9),(16,10)]:
    s[f'B{row}'] = f'=Historical!D{hrow}'
s['B7'] = '=B6/Historical!C4-1'
s['B9'] = '=B8/Historical!C5-1'
s['B11'] = '=B6+B8+B10'
s['B12'] = '=B11/Historical!C7-1'
s['B13'] = '=B14/B11'
s['B18'] = '=B11*B17'
# Literal DATE() values are the frozen exercise dates, not a rounded half-year.
y,m,d = map(int, p['fiscal_end'].split('-'))
vy,vm,vd = map(int, p['valuation_date'].split('-'))
s['B27'] = f'=(DATE({y},{m},{d})-DATE({vy},{vm},{vd}))/365'
for col in 'CDEFGH':
    s[f'{col}20'] = f'={col}14*(1-$B$26)'

def scenario(name, changes, target):
    clone = wb.copy_worksheet(s)
    clone.title = name
    # Unqualified formulas refer to the cloned sheet, Historical stays common.
    for cell, value in changes.items():
        clone[cell] = value
    clone.sheet_state = 'hidden'
    return f"='{name}'!{target}"

for row in range(83,88):
    for col in 'BCDEF':
        s[f'{col}{row}'] = scenario(f's_w{row}_{col}',
            {'B54': s[f'A{row}'].value, 'B37': s[f'{col}82'].value}, 'B67')
for col in 'BCDEF':
    s[f'{col}92'] = scenario(f's_exit_{col}', {'B38': s[f'{col}91'].value}, 'B72')
    s[f'{col}97'] = scenario(f's_growth_{col}', {'B39': s[f'{col}96'].value}, 'B67')
# Change scenarios to live links rather than copying baseline literals.
for sheet in wb:
    if not sheet.title.startswith('s_'):
        continue
    # All common parameters and base historical rows follow the main DCF.
    overridden = {'B54','B37'} if sheet.title.startswith('s_w') else (
        {'B38'} if sheet.title.startswith('s_exit') else {'B39'})
    for row in range(26,48):
        cell = f'B{row}'
        if cell not in overridden:
            sheet[cell] = f"='DCF'!{cell}"
    if 'B54' not in overridden:
        sheet['B54'] = "='DCF'!B54"
wb.calculation = CalcProperties(calcId=0, fullCalcOnLoad=True)
with tempfile.TemporaryDirectory() as tmp:
    temp = Path(tmp)
    raw = temp / 'raw'
    out = temp / 'calc'
    raw.mkdir(); out.mkdir()
    wb.save(raw / 'repaired.xlsx')
    subprocess.run(['libreoffice', f'-env:UserInstallation={temp.as_uri()}/profile',
                    '--headless', '--convert-to', 'xlsx', '--outdir', str(out),
                    str(raw / 'repaired.xlsx')], check=True, timeout=100,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    (ROOT / 'repaired.xlsx').write_bytes((out / 'repaired.xlsx').read_bytes())
cached = openpyxl.load_workbook(ROOT / 'repaired.xlsx', data_only=True)['DCF']
keys = dict(gg_price='B67', exit_price='B72', wacc='B54', stub='B27')
py = calculate(p)
python_values = {key: py[key] for key in keys}
excel = {key: cached[cell].value for key,cell in keys.items()}
audit = dict(python=python_values, excel=excel,
             max_abs_error=max(abs(python_values[k]-excel[k]) for k in keys))
(ROOT / 'audit.json').write_text(json.dumps(audit, indent=2)+'\n')
(ROOT / 'repair_notes.md').write_text(
    'Repaired FY2025 D-column links, consolidated revenue, historical capex and NWC; '
    'separated the tax rate from the date-based stub. Sensitivities rebuild full '
    'forecasts and discount every cash flow. LibreOffice recalculated the actual '
    'saved workbook; audit.json compares its cached outputs with an independent '
    'Python replay. Market assumptions remain frozen exercise inputs.\n')
