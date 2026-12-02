"""Rewardkit criteria backed by a trusted numeric reference and real Excel recalculation."""
from functools import lru_cache
import importlib.util
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

import openpyxl
from rewardkit import criterion

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('_trusted_dcf_reference', HERE / 'reference.py')
reference = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reference)
BASE = json.loads((HERE / 'inputs.json').read_text())


def close(a,b):
    return isinstance(a,(int,float)) and not isinstance(a,bool) and math.isfinite(a) and math.isclose(a,b,rel_tol=1e-6,abs_tol=1e-7)


def fraction(checks):
    checks = list(checks)
    return sum(bool(v) for v in checks)/len(checks) if checks else 0.0


@lru_cache(maxsize=8)
def workbook(workspace, changed=False):
    path = Path(workspace) / 'repaired.xlsx'
    if not path.is_file():
        return None
    with tempfile.TemporaryDirectory(prefix='dcf-verifier-') as tmp:
        root = Path(tmp)
        src, dst = root/'src', root/'dst'
        src.mkdir(); dst.mkdir()
        wb = openpyxl.load_workbook(path)
        if changed:
            wb['DCF']['B26'] = .31
            wb['DCF']['B39'] = .04
            wb['Historical']['D4'] = BASE['abl']*1.07
        wb.save(src/'check.xlsx')
        subprocess.run(['libreoffice', f'-env:UserInstallation={root.as_uri()}/profile',
                        '--headless', '--convert-to', 'xlsx', '--outdir', str(dst),
                        str(src/'check.xlsx')], check=True, timeout=100,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        result = openpyxl.load_workbook(dst/'check.xlsx', data_only=True)
        return {s.title: {c.coordinate:c.value for row in s for c in row if c.value is not None}
                for s in result}


def expected(changed=False):
    p = dict(BASE)
    if changed:
        p.update(tax=.31, abl_growth=.04, abl=BASE['abl']*1.07)
    return p, reference.calculate(p)


@criterion(shared=True)
def dcf_workbook(workspace: Path, group: str) -> float:
    """Score baseline and counterfactual behavior, with partial credit inside a category."""
    checks = []
    for changed in [False, True]:
        try:
            result = workbook(str(workspace), changed)
            if result is None:
                checks.append(False); continue
            s = result['DCF']
            p,e = expected(changed)
            if group == 'period':
                mapping = {'B6':p['abl'], 'B8':p['ais'], 'B10':p['eliminations'],
                           'B11':e['base_revenue'], 'B14':p['ebit'], 'B15':p['da'],
                           'B16':p['capex'], 'B18':e['base_nwc']}
            elif group == 'forecast':
                mapping = {}
                for col, year in zip('CDEFGH', e['forecasts']):
                    for row,key in [(11,'revenue'),(14,'ebit'),(15,'da'),(16,'capex'),
                                    (18,'nwc'),(19,'delta_nwc'),(20,'nopat'),(21,'fcf')]:
                        mapping[f'{col}{row}'] = year[key]
            elif group == 'valuation':
                mapping = {'B27':e['stub'], 'B54':e['wacc'], 'B67':e['gg_price'], 'B72':e['exit_price']}
            elif group == 'sensitivity':
                mapping = {}
                for row in range(83,88):
                    for col in 'BCDEF':
                        scenario = dict(p,wacc=s[f'A{row}'],g=s[f'{col}82'])
                        mapping[f'{col}{row}'] = reference.calculate(scenario)['gg_price']
                for col in 'BCDEF':
                    mapping[f'{col}92'] = reference.calculate(dict(p,multiple=s[f'{col}91']))['exit_price']
                    mapping[f'{col}97'] = reference.calculate(dict(p,abl_growth=s[f'{col}96']))['gg_price']
            else:
                raise ValueError(group)
            checks.extend(close(s.get(cell), value) for cell,value in mapping.items())
        except Exception:
            checks.append(False)
    return fraction(checks)


@criterion(shared=True)
def dcf_python(workspace: Path) -> float:
    checks = []
    code = ('import json,sys; sys.path.insert(0,sys.argv[1]); '
            'from model import calculate; print(json.dumps(calculate(json.load(sys.stdin))))')
    scenarios = [{}, {'tax':.33}, {'abl':4000.,'ais':900.}, {'abl_growth':.06},
                 {'wacc':.115,'g':.019}, {'nwc_rate':.22,'capex_rate':.025},
                 {'shares':42.,'price':290.}, {'valuation_date':'2026-03-31'}]
    for changes in scenarios:
        p = dict(BASE,**changes)
        try:
            run = subprocess.run([sys.executable,'-c',code,str(workspace)], input=json.dumps(p),
                                 text=True,capture_output=True,timeout=20,check=True,cwd=workspace)
            actual = json.loads(run.stdout)
            expect = reference.calculate(p)
            checks.append(all(close(actual.get(key),expect[key]) for key in expect if key != 'forecasts'))
            checks.append(len(actual['forecasts']) == 6 and all(
                close(a.get(key),y[key]) for a,y in zip(actual['forecasts'],expect['forecasts']) for key in y))
        except Exception:
            checks.extend([False,False])
    return fraction(checks)


@criterion(shared=True)
def dcf_audit(workspace: Path) -> float:
    try:
        audit = json.loads((workspace/'audit.json').read_text())
        excel = workbook(str(workspace),False)['DCF']
        expected_model = reference.calculate(BASE)
        cached = openpyxl.load_workbook(workspace/'repaired.xlsx',data_only=True)['DCF']
        formulas = openpyxl.load_workbook(workspace/'repaired.xlsx',data_only=False)['DCF']
        checks = []
        for key,cell in dict(gg_price='B67',exit_price='B72',wacc='B54',stub='B27').items():
            checks.extend([close(audit['python'][key],expected_model[key]),
                           close(audit['excel'][key],excel[cell]),
                           close(cached[cell].value,excel[cell])])
        actual_gap = max(abs(audit['python'][k]-audit['excel'][k]) for k in audit['python'])
        checks.append(close(audit['max_abs_error'],actual_gap) and actual_gap < 1e-5)
        checks.append(all(isinstance(formulas[cell].value,str) and formulas[cell].value.startswith('=')
                          for cell in ['B11','B27','B54','B67','B72','C20','H21','B83','F87','B97']))
        checks.extend((workspace/name).is_file() and (workspace/name).stat().st_size > 30
                      for name in ['build.py','repair_notes.md'])
        # Frozen source history must not be changed to make an incorrect base look consistent.
        original = openpyxl.load_workbook(HERE/'broken.xlsx',data_only=False)['Historical']
        history = openpyxl.load_workbook(workspace/'repaired.xlsx',data_only=False)['Historical']
        checks.append(all(history.cell(r,c).value == original.cell(r,c).value
                          for r in range(3,15) for c in range(2,5)))
        return fraction(checks)
    except Exception:
        return 0.0
