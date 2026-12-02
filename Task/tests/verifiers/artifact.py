#!/usr/bin/env python3
"""Inspect final DCF deliverables against the frozen numerical reference.

The existing six programmatic checks remain numerical/structural quality checks.
They do not infer the agent's behavior from the final output.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
from pathlib import Path
import shutil
import sys
import tempfile

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verifiers.common import clean_env, execute, read, write


def verify(task: Path, workspace: Path):
    if not shutil.which('libreoffice'):
        raise RuntimeError('LibreOffice unavailable; no artifact score can be established')
    code,_,err = execute(['libreoffice','--headless','--version'], timeout=20)
    if code:
        raise RuntimeError('LibreOffice cannot start: '+err[-500:])
    spec = importlib.util.spec_from_file_location('_dcf_artifact_checks', task/'tests/criteria.py')
    engine = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(engine)
    engine.workbook.cache_clear()
    # Check infrastructure before the legacy per-cell functions catch candidate errors.
    if (workspace/'repaired.xlsx').exists():
        import openpyxl
        try:
            openpyxl.load_workbook(workspace/'repaired.xlsx').close()
        except Exception as exc:
            return dict(axis='artifact',status='scored',score=0.0,
                        checks=[],error='Invalid final workbook: '+str(exc))
        engine.workbook(str(workspace),False)
    # Use rewardkit's public registration/runner API. Decorated names are handles,
    # not directly callable Python functions in current rewardkit.
    from rewardkit.runner import run
    with tempfile.TemporaryDirectory(prefix='dcf-artifact-reward-') as tmp:
        result = run(task/'tests/finance',workspace=workspace,output=Path(tmp)/'reward.json',
                     max_concurrent_programmatic=1)
        details = read(Path(tmp)/'reward-details.json')
        if len(details)!=1:
            raise ValueError('Expected one numerical artifact reward group')
        detail = next(iter(details.values()))
    checks = [dict(id=c['name'],weight=c['weight'],score=c['value']) for c in detail['criteria']]
    return dict(axis='artifact',status='scored',
        score=next(iter(result.values())),checks=checks,
        standard='Task-specific numerical reference, not the official FrontierFinance rubric',
        quality_scope='Numerical correctness, formula responsiveness, saved caches, audit consistency and required documentation; no subjective presentation judge')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task',type=Path,required=True)
    parser.add_argument('--workspace',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    # Artifact checking may execute candidate model.py; it gets no judge credentials.
    safe = clean_env()
    for name in list(os.environ):
        if name not in safe:
            del os.environ[name]
    try:
        result = verify(args.task.resolve(),args.workspace.resolve())
    except Exception as exc:
        result = dict(axis='artifact',status='error',score=None,error=str(exc))
    write(args.output,result)
    return 0 if result['status'] == 'scored' else 1


if __name__ == '__main__':
    sys.exit(main())
