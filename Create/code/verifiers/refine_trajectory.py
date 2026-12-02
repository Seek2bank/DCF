#!/usr/bin/env python3
"""Roll out agentic judges, diagnose rubric confusions and iteratively refine anchors.

Gold calibration labels stay fixed; holdout labels are not supplied to the refiner.
This improves evaluator wording, not the financial reference or the agent's solution.
This is a calibration helper; iterate.py is the full loop with mandatory fresh hy4/GPT runs.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import shutil
import sys

if __package__ in (None,''):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from verifiers.calibration import create
from verifiers.common import digest, read, write
from verifiers.trajectory import DEFAULT_RUBRIC, grade, validate_rubric


def compare(report,case):
    actual = {c['id']:c['status'] for c in report.get('criteria',[])}
    reasons = {c['id']:c.get('explanation','') for c in report.get('criteria',[])}
    entries = [dict(id=key,expected=allowed,actual=actual.get(key),
                    rationale=reasons.get(key,''),matched=actual.get(key) in allowed)
               for key,allowed in case['expected'].items()]
    return dict(case_id=case['id'],judge_status=report['status'],
                matched=sum(e['matched'] for e in entries),total=len(entries),comparisons=entries)


def rubric_schema():
    string = {'type':'string'}
    fields = {k:string for k in ['id','dimension','objective','applicability','pass','partial','fail','evidence_to_seek','boundary']}
    fields['weight'] = {'type':'number'}
    rubric = dict(type='object',additionalProperties=False,properties={
        'schema_version':string,'version':{'type':'integer'},'scope':string,
        'dimensions':{'type':'array','items':dict(type='object',additionalProperties=False,
            properties={'id':string,'name':string,'weight':{'type':'number'}},required=['id','name','weight'])},
        'policy':{'type':'array','items':string},'criteria':{'type':'array','items':dict(
            type='object',properties=fields,required=list(fields),additionalProperties=False)}})
    rubric['required'] = list(rubric['properties'])
    return dict(type='object',additionalProperties=False,properties={
        'rubric':rubric,'changes':{'type':'array','items':string}},required=['rubric','changes'])


async def refine(rubric,feedback,cases,out,model,timeout):
    from rewardkit.models import AgentJudge
    from verifiers.reader_backend import EvidenceReader
    out.mkdir(parents=True,exist_ok=False)
    context = out/'context'
    context.mkdir()
    write(context/'rubric.json',rubric)
    write(context/'feedback.json',feedback)
    # Include calibration evidence only. Holdout text, IDs, labels and results stay hidden.
    for case in cases:
        shutil.copytree(case['evidence'],context/case['id'])
    prompt = '''Refine the behavioral rubric using the fixed calibration feedback.
Read rubric.json, feedback.json and the calibration evidence directories. These
are synthetic fixtures, not a generalization proof. Improve observable pass,
partial, fail anchors, applicability and boundary conditions to resolve real
ambiguities. Do not add fixture-specific strings, expected prices, filenames,
case IDs, turn numbers or shortcuts that recognize examples. Do not change IDs,
weights, objectives, scope or the evidence policy; increment version by one.
Do not change or reinterpret the fixed labels. If feedback is already correct,
make only a justified general clarification. Return rubric and change log per
schema. Use read-only tools. Do not access parent directories or holdout data.
'''
    previous = os.environ.get('REWARDKIT_LOG_DIR')
    os.environ['REWARDKIT_LOG_DIR'] = str((out/'logs').resolve())
    try:
        judge = AgentJudge(agent='flywheel-reader',model=model,timeout=timeout,cwd=str(context.resolve()))
        async with EvidenceReader(judge,str(context.resolve())) as backend:
            attempt = await backend.run(prompt,rubric_schema(),'refine')
        if attempt.error or attempt.timed_out:
            raise RuntimeError(str(attempt.error or 'Rubric refiner timed out'))
        result = json.loads(attempt.output)
        candidate = validate_rubric(result['rubric'],rubric)
        # General anchors may change, but literal fixture identities must never appear.
        content = json.dumps(candidate)
        if any(case['id'] in content for case in cases):
            raise ValueError('Refiner overfit to a fixture identity')
        write(out/'proposal.json',result)
        return candidate
    finally:
        if previous is None:
            os.environ.pop('REWARDKIT_LOG_DIR',None)
        else:
            os.environ['REWARDKIT_LOG_DIR'] = previous


def run(output,*,rubric_path=DEFAULT_RUBRIC,manifest=None,rounds=3,model='gpt-6.1-sol',
        timeout=300,repeats=1,prepare_only=False):
    output.mkdir(parents=True,exist_ok=False)
    rubric = validate_rubric(read(rubric_path))
    cases = read(manifest)['cases'] if manifest else create(output/'fixtures')
    calibration = [c for c in cases if c['split']=='calibration']
    holdout = [c for c in cases if c['split']=='holdout']
    if not calibration or not holdout:
        raise ValueError('Separate calibration and held-out cases are required')
    # Freeze labels and retain their hash before any model is called.
    write(output/'frozen_cases.json',cases)
    state = dict(status='prepared' if prepare_only else 'running',rounds_requested=rounds,
        model=model,repeats=repeats,cases_sha256=digest(output/'frozen_cases.json'),rounds=[])
    write(output/'status.json',state)
    if prepare_only:
        write(output/'initial_rubric.json',rubric)
        return state
    best = None
    try:
        if not os.getenv('OPENAI_API_KEY'):
            raise ValueError('Set OPENAI_API_KEY; prepare-only can run offline')
        for number in range(1,rounds+1):
            folder = output/f'round-{number:02d}'
            folder.mkdir()
            write(folder/'rubric.json',rubric)
            feedback = []
            valid_reports = []
            for case in calibration:
                for rep in range(1,repeats+1):
                    report = grade(rubric,Path(case['evidence']),folder/f'{case["id"]}-r{rep}',
                                   model=model,timeout=timeout)
                    feedback.append(compare(report,case))
                    valid_reports.append(report['status'] in ('scored','insufficient_evidence'))
            total = sum(f['total'] for f in feedback)
            agreement = sum(f['matched'] for f in feedback)/total
            metric = dict(round=number,label_agreement=agreement,
                          valid_judge_rollouts=sum(valid_reports),total_rollouts=len(valid_reports))
            write(folder/'feedback.json',dict(metric=metric,cases=feedback))
            state['rounds'].append(metric)
            write(output/'status.json',state)
            print(json.dumps(metric),flush=True)
            if not all(valid_reports):
                raise RuntimeError('Invalid/timed-out judge rollout; do not refine on infrastructure failures')
            if best is None or agreement>best[0]:
                best = (agreement,number,rubric)
            if number<rounds:
                rubric = asyncio.run(refine(rubric,feedback,calibration,folder/'refinement',model,timeout))
        chosen = best[2]
        write(output/'selected_rubric.json',chosen)
        heldout_feedback = []
        for case in holdout:
            for rep in range(1,repeats+1):
                report = grade(chosen,Path(case['evidence']),output/f'holdout-{case["id"]}-r{rep}',
                               model=model,timeout=timeout)
                heldout_feedback.append(compare(report,case))
                if report['status'] not in ('scored','insufficient_evidence'):
                    raise RuntimeError('Invalid held-out judge rollout')
        total = sum(f['total'] for f in heldout_feedback)
        state.update(status='completed',selected_round=best[1],
            calibration_label_agreement=best[0],
            holdout_label_agreement=sum(f['matched'] for f in heldout_feedback)/total,
            interpretation='Agreement with fixed synthetic labels only; human review and real held-out trajectories still required')
        write(output/'holdout-feedback.json',heldout_feedback)
    except Exception as exc:
        state.update(status='failed',error=str(exc))
    write(output/'status.json',state)
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rubric',type=Path,default=DEFAULT_RUBRIC)
    parser.add_argument('--cases',type=Path,help='JSON manifest with calibration/holdout cases and fixed labels')
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--rounds',type=int,default=3)
    parser.add_argument('--repeats',type=int,default=1)
    parser.add_argument('--model',default='gpt-6.1-sol')
    parser.add_argument('--timeout',type=int,default=300)
    parser.add_argument('--prepare-only',action='store_true')
    args = parser.parse_args()
    if args.rounds<1 or args.rounds>10 or args.repeats<1 or args.timeout<1:
        parser.error('rounds must be 1..10; repeats/timeout must be positive')
    result = run(args.output_dir.resolve(),rubric_path=args.rubric,manifest=args.cases,
        rounds=args.rounds,model=args.model,timeout=args.timeout,repeats=args.repeats,prepare_only=args.prepare_only)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 1 if result['status']=='failed' else 0


if __name__=='__main__':
    sys.exit(main())
