#!/usr/bin/env python3
"""Locally exercise a generated task with the real rewardkit (no Docker image build).

Run with the Python interpreter holding rewardkit/openpyxl; requires libreoffice.
Executes only the generated, reviewed oracle. Does not run arbitrary agent code.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path)
    args = parser.parse_args()
    task = args.task.resolve()
    out = (args.output_dir or task.parent/(task.name+'-validation')).resolve()
    out.mkdir(parents=True,exist_ok=False)
    scores = {}

    def grade(label,workspace):
        log = out/label
        log.mkdir()
        split_verifier = task/'tests/verifiers/artifact.py'
        command = ([sys.executable,str(split_verifier),'--task',str(task),
                    '--workspace',str(workspace),'--output',str(log/'artifact.json')]
                   if split_verifier.exists() else
                   [sys.executable,'-m','rewardkit',str(task/'tests'),
                    '--workspace',str(workspace),'--output',str(log/'reward.json'),
                    '--max-concurrent-programmatic','1'])
        result = subprocess.run(command,text=True,capture_output=True,timeout=300)
        (log/'stdout.log').write_text(result.stdout)
        (log/'stderr.log').write_text(result.stderr)
        result.check_returncode()
        score = (json.loads((log/'artifact.json').read_text())['score'] if split_verifier.exists()
                 else json.loads((log/'reward.json').read_text())['finance'])
        scores[label] = score
        print(f'{label}: {score}',flush=True)
        return score

    with tempfile.TemporaryDirectory(prefix='flywheel-check-') as temp:
        root = Path(temp)
        baseline = root/'baseline'
        shutil.copytree(task/'environment/data',baseline)
        # Grade the original failed artifact at the requested final filename.
        shutil.copy2(baseline/'broken.xlsx',baseline/'repaired.xlsx')
        original_score = grade('original_failure',baseline)
        oracle = root/'oracle'
        shutil.copytree(task/'environment/data',oracle)
        for name in ['model.py','build.py']:
            shutil.copy2(task/'solution'/name,oracle/name)
        completed = subprocess.run([sys.executable,str(oracle/'build.py')],cwd=oracle,
                                   text=True,capture_output=True,timeout=180)
        (out/'oracle-build.log').write_text(completed.stdout+'\n'+completed.stderr)
        completed.check_returncode()
        oracle_score = grade('oracle',oracle)
        shutil.copy2(oracle/'audit.json',out/'oracle-audit.json')

        import openpyxl
        mutants = {
            'wrong_tax_reference': lambda w: w['DCF'].__setitem__('C20','=C14*(1-$B$27)'),
            'wrong_history_year': lambda w: w['DCF'].__setitem__('B6','=Historical!C4'),
            'frozen_sensitivity': lambda w: w['DCF'].__setitem__('B97','=$B$67*(1+(B96-$B$39)*0.6)'),
        }
        for name, mutate in mutants.items():
            work = root/name
            shutil.copytree(oracle,work)
            wb = openpyxl.load_workbook(work/'repaired.xlsx')
            mutate(wb)
            wb.save(work/'repaired.xlsx')
            grade(name,work)
        audit_work = root/'fabricated_audit'
        shutil.copytree(oracle,audit_work)
        audit = json.loads((audit_work/'audit.json').read_text())
        audit['excel']['gg_price'] += 100
        (audit_work/'audit.json').write_text(json.dumps(audit))
        grade('fabricated_audit',audit_work)
    passed = oracle_score == 1.0 and original_score < .6 and all(
        value < oracle_score for name,value in scores.items() if name not in ['oracle','original_failure'])
    report = dict(passed=passed,scores=scores,
                  scope='Programmatic artifact checks and host LibreOffice; trajectory judge and Docker/Harbor trial not exercised')
    (out/'validation.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
    return 0 if passed else 1


if __name__ == '__main__':
    sys.exit(main())
