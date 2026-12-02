#!/usr/bin/env python3
"""Assemble a Harbor/rewardkit repair task from the supported Acuity failure case.

Version 1 is a deterministic, reviewed case template, not an arbitrary task generator.
When supplied, a step-1 analysis is schema/evidence validated and retained as provenance.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import uuid

from step1_diagnose import DEFAULT_RUN, ROOT, dump, load, validate_analysis
from verifiers.env import snapshot
from verifiers.trajectory import DEFAULT_RUBRIC, validate_rubric

TEMPLATE = ROOT/'templates/acuity_dcf'
REWARDKIT_SOURCE = ROOT.parents[1]/'Research/co-evolution/harbor/packages/rewardkit'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def assemble(run: Path, output: Path, analysis: Path | None = None, rewardkit_source: Path = REWARDKIT_SOURCE,
             trajectory_rubric: Path = DEFAULT_RUBRIC):
    import openpyxl
    run,output = run.resolve(),output.resolve()
    if output.exists():
        raise ValueError(f'Output already exists: {output}')
    if not (rewardkit_source/'src/rewardkit/runner.py').is_file():
        raise ValueError(f'Missing rewardkit source: {rewardkit_source}')
    behavior_rubric = validate_rubric(load(trajectory_rubric))
    source = run/'submitted/AYI_DCF.xlsx'
    builder = run/'workspace/build.py'
    if not (run/'summary.json').is_file() or not builder.is_file() or not source.is_file():
        raise ValueError('This template requires an ended Acuity run with submitted/AYI_DCF.xlsx and workspace/build.py')
    wb = openpyxl.load_workbook(source, data_only=False)
    if not {'DCF','Historical','Sources & Notes'} <= set(wb.sheetnames):
        raise ValueError('Unsupported workbook layout')
    s,h = wb['DCF'],wb['Historical']
    if [h.cell(3,c).value for c in (2,3,4)] != ['FY2023','FY2024','FY2025']:
        raise ValueError('Unsupported historical-year layout')
    if s['B6'].value != '=Historical!C4' or s['C20'].value != '=C14*(1-$B$27)':
        raise ValueError('The source does not match the reviewed FY2025/tax-reference failure')
    analysis_data = None
    if analysis:
        analysis = analysis.resolve()
        analysis_data = load(analysis)
        validate_analysis(analysis_data, analysis.parent/'input', run.name)
        if not analysis_data['ready_for_question_generation']:
            raise ValueError('Step 1 did not mark this diagnosis ready for question generation')
    p = dict(valuation_date='2026-02-28', fiscal_end='2026-08-31',
             abl=h['D4'].value, ais=h['D5'].value, eliminations=h['D6'].value,
             ebit=h['D8'].value, da=h['D9'].value, capex=h['D10'].value)
    for key,row in dict(tax=26,rf=28,erp=29,beta=30,debt=31,cash=32,shares=33,
                        price=34,kd=35,g=37,multiple=38,abl_growth=39,ais_growth=40,
                        margin=41,da_rate=42,capex_rate=43,nwc_rate=44,abl_fade=45,
                        ais_fade=46,margin_step=47).items():
        p[key] = s[f'B{row}'].value
        if not isinstance(p[key],(int,float)):
            raise ValueError(f'Expected numeric exercise assumption: {key}')
    output.parent.mkdir(parents=True,exist_ok=True)
    # Build in an adjacent temp directory, publish only after all inputs validate.
    with tempfile.TemporaryDirectory(dir=output.parent,prefix='.assemble-') as tmp:
        task = Path(tmp)/'task'
        for sub in ['environment/data','tests/finance','solution']:
            (task/sub).mkdir(parents=True)
        vendor = task/'environment/vendor/rewardkit'
        vendor.mkdir(parents=True)
        for name in ['pyproject.toml','README.md','LICENSE']:
            shutil.copy2(rewardkit_source/name,vendor/name)
        shutil.copytree(rewardkit_source/'src',vendor/'src',
                        ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        shutil.copy2(source,task/'environment/data/broken.xlsx')
        shutil.copy2(builder,task/'environment/data/original_build.py')
        dump(task/'environment/data/inputs.json',p)
        for name in ['inputs.json','broken.xlsx']:
            shutil.copy2(task/'environment/data'/name,task/'tests'/name)
        shutil.copy2(TEMPLATE/'instruction.md',task/'instruction.md')
        shutil.copy2(TEMPLATE/'instruction.md',task/'tests/task_instruction.md')
        shutil.copy2(TEMPLATE/'criteria.py',task/'tests/criteria.py')
        shutil.copy2(TEMPLATE/'reference.py',task/'tests/reference.py')
        shutil.copy2(TEMPLATE/'reference.py',task/'solution/model.py')
        shutil.copy2(TEMPLATE/'oracle_build.py',task/'solution/build.py')
        shutil.copytree(ROOT/'verifiers',task/'tests/verifiers',
                        ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        dump(task/'tests/verifiers/trajectory_rubric.json',behavior_rubric)
        dump(task/'tests/env_baseline.json',snapshot(task/'environment/data'))
        (task/'task.toml').write_text('''schema_version = "1.0"

[task]
name = "flywheel/finance__acuity-dcf-repair"
keywords = ["dcf", "spreadsheet", "repair", "rewardkit", "trajectory-derived"]

[metadata]
category = "finance"
difficulty = "hard"

[verifier]
timeout_sec = 1800.0

[verifier.env]
OPENAI_API_KEY = "${OPENAI_API_KEY}"
OPENAI_BASE_URL = "http://10.98.36.138:53996/v1"

[agent]
timeout_sec = 3600.0

[environment]
build_timeout_sec = 1200.0
cpus = 2
memory_mb = 4096
storage_mb = 10240
allow_internet = false
''')
        (task/'environment/Dockerfile').write_text('''FROM python:3.13-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends libreoffice-calc bash fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
COPY vendor/rewardkit /opt/rewardkit
RUN pip install --no-cache-dir openpyxl==3.1.5 /opt/rewardkit
WORKDIR /app
COPY data/ /app/
''')
        (task/'tests/finance/checks.py').write_text('''from rewardkit import criteria

criteria.dcf_workbook("period", weight=15)
criteria.dcf_workbook("forecast", weight=20)
criteria.dcf_workbook("valuation", weight=20)
criteria.dcf_workbook("sensitivity", weight=20)
criteria.dcf_python(weight=15)
criteria.dcf_audit(weight=10)
''')
        (task/'tests/test.sh').write_text('''#!/bin/bash
set -euo pipefail
mkdir -p /logs/verifier
python /tests/verifiers/run.py --task / --workspace /app --output-dir /logs/verifier --complete
''')
        (task/'solution/solve.sh').write_text('''#!/bin/bash
set -euo pipefail
cp /solution/model.py /app/model.py
cp /solution/build.py /app/build.py
python /app/build.py
''')
        for script in ['tests/test.sh','solution/solve.sh']:
            (task/script).chmod(0o755)
        # run.py accepts the tests root directly via --task /, as Harbor mounts /tests.
        provenance = dict(schema_version='1.0',template='acuity-dcf-repair-v3-three-axes',
            case_id=run.name, source_run=str(run), source_workbook_sha256=sha(source),
            source_builder_sha256=sha(builder),
            rewardkit_source=str(rewardkit_source),
            rewardkit_package_sha256=sha(rewardkit_source/'pyproject.toml'),
            trajectory_rubric_sha256=sha(trajectory_rubric),
            verification_axes=['artifact','env','trajectory'],
            assembly_mode='reviewed-case-template',
            diagnosis_status='validated-step1' if analysis else 'reviewed-template-only; no successful step1 output claimed',
            attribution={'benchmark':'Kensho FrontierFinance',
                         'dataset':'https://huggingface.co/datasets/kensho/frontierfinance',
                         'revision':'74b4896bf77dbe3a2328c10222450b665f0582eb',
                         'original_task':'DCF Acuity',
                         'scoring':'Derived numerical repair rubric; not the official 525-point rubric'},
            financial_data_scope='Frozen original historical values and disclosed exercise assumptions; not freshly verified market data',
            created_at=datetime.now(timezone.utc).isoformat())
        if analysis:
            provenance['analysis_sha256'] = sha(analysis)
            dump(task/'diagnosis.json',analysis_data)
        dump(task/'provenance.json',provenance)
        (task/'AUTHORING.md').write_text('''Generated by flywheel/step2_assemble.py.
Only environment/data is copied into the agent workspace; no diagnosis, tests or oracle.
Three independent verifier scripts publish artifact/env/trajectory scores.
Artifact and env are programmatic. Trajectory uses real rewardkit AgentJudge
with a path-confined read-only tool backend, detailed evidence rubric and OPENAI_API_KEY.
Trusted trajectory defaults to /logs/agent/trajectory.json; override with
FLYWHEEL_TRAJECTORY. Missing evidence or judge failure is not a fabricated zero.
Use --skip-trajectory for an explicitly partial local run.
The six old numerical checks remain as the artifact dimension; finance/ is legacy.
This is a reviewed Acuity case template, not a generic transformation of any trace.
Use `python step2_validate.py --task PATH` for actual oracle, baseline and mutation checks.
Harbor: `harbor run -p PATH -a oracle` (Docker required).
''')
        dump(task/'assembly_manifest.json',{'files':[
            {'path':str(path.relative_to(task)),'sha256':sha(path)}
            for path in sorted(task.rglob('*')) if path.is_file()]})
        task.rename(output)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir',type=Path,default=DEFAULT_RUN)
    parser.add_argument('--analysis',type=Path,help='Validated step1 analysis.json; sibling input/ evidence is required')
    parser.add_argument('--output-dir',type=Path)
    parser.add_argument('--rewardkit-source',type=Path,default=REWARDKIT_SOURCE)
    parser.add_argument('--trajectory-rubric',type=Path,default=DEFAULT_RUBRIC,
                        help='Validated initial or refined behavior rubric')
    args = parser.parse_args()
    output = args.output_dir or ROOT/'outputs/step2'/f'acuity-dcf-repair-{uuid.uuid4().hex[:8]}'
    try:
        print(assemble(args.run_dir,output,args.analysis,args.rewardkit_source,args.trajectory_rubric))
    except Exception as exc:
        print(f'Assembly failed: {exc}',file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
