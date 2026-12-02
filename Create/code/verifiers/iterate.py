#!/usr/bin/env python3
"""Fresh hy4/GPT rollouts -> three verifiers -> discrimination -> rubric/task refinement.

The real solver comparison is mandatory in every iteration. Synthetic fixtures
only calibrate the judge. A model/API failure is never a fabricated solver score.
"""
from __future__ import annotations

import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import time
import uuid

if __package__ in (None,''):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from verifiers.calibration import create
from verifiers.common import digest, execute, read, write
from verifiers.discrimination import POLICY, assess
from verifiers.optimize_task import optimize
from verifiers.refine_trajectory import compare, refine
from verifiers.solver_rollout import rollout
from verifiers.trajectory import grade, validate_rubric

HERE=Path(__file__).resolve().parent


def evaluate(task,folder,model,image,max_turns,max_seconds,judge_timeout):
    metadata=folder/'evaluation.json'
    if metadata.is_file():
        previous=read(metadata)
        if previous['termination'] not in ('api_error','infrastructure_error','running') and all(
            report.get('status')!='error' for report in previous.get('reports',{}).values()) and previous.get('reports'):
            return previous
        if previous['termination'] in ('api_error','infrastructure_error','running'):
            folder.rename(folder.with_name(folder.name+'.previous-'+uuid.uuid4().hex[:8]))
        else:
            # Keep expensive completed solver execution; retry only failed verifier work.
            verification=folder/'verification'
            if verification.exists():
                verification.rename(folder/('verification.previous-'+uuid.uuid4().hex[:8]))
            metadata.rename(folder/('evaluation.previous-'+uuid.uuid4().hex[:8]+'.json'))
    if (folder/'summary.json').is_file():
        solver=read(folder/'summary.json')
    else:
        solver=rollout(task,folder,model=model,image=image,max_turns=max_turns,max_seconds=max_seconds)
    result=dict(model=model,termination=solver['status'],run_dir=str(folder),
        execution_validated=solver.get('transport_verified',False),
        task_sha256=digest(task/'instruction.md'),
        rubric_sha256=digest(task/'tests/verifiers/trajectory_rubric.json'),reports={})
    if solver['status'] in ('api_error','infrastructure_error'):
        write(metadata,result)
        return result
    verification=folder/'verification'
    if not (verification/'verification.json').is_file():
        command=[sys.executable,str(HERE/'run.py'),'--task',str(task),
            '--workspace',str(folder/'workspace'),'--trajectory',str(folder/'trajectory.txt'),
            '--output-dir',str(verification),'--judge-timeout',str(judge_timeout)]
        if solver['status']=='completed':
            command.append('--complete')
        code,out,err=execute(command,timeout=judge_timeout*4+900)
        (folder/'verification.stdout.log').write_text(out)
        (folder/'verification.stderr.log').write_text(err)
        result['verifier_exit_code']=code
    if (verification/'verification.json').is_file():
        result['reports']=read(verification/'verification.json')['axes']
    write(metadata,result)
    return result


def refresh_manifest(task):
    write(task/'assembly_manifest.json',dict(files=[
        dict(path=str(p.relative_to(task)),sha256=digest(p)) for p in sorted(task.rglob('*'))
        if p.is_file() and p.name!='assembly_manifest.json' and '__pycache__' not in p.parts]))


def run(args):
    output=args.output_dir.resolve()
    policy=deepcopy(POLICY)
    policy['minimum_gap']=args.minimum_gap
    policy['min_rollouts_per_model']=args.rollouts_per_model
    config=dict(task=str(args.task.resolve()),image=args.image,policy=policy,
        max_turns=args.max_turns,max_seconds=args.max_seconds,concurrency=args.concurrency,
        judge_timeout=args.judge_timeout,judge_model='gpt-6.1-sol')
    if args.resume:
        if read(output/'config.json')!=config:
            raise ValueError('Resume configuration differs from the frozen policy')
        cases=read(output/'calibration/cases.json')['cases']
        state=read(output/'status.json')
        if state['status'].startswith('invalidated'):
            raise ValueError('Cannot resume an invalidated harness run; start a fresh evaluation directory')
        if state['status']=='criterion_met':
            return state
        number=state.get('active_iteration',1)
    else:
        output.mkdir(parents=True,exist_ok=False)
        write(output/'config.json',config)
        cases=create(output/'calibration')
        initial=output/'iteration-001/task'
        shutil.copytree(args.task.resolve(),initial,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        number=1
        state=dict(status='prepared' if args.prepare_only else 'running',active_iteration=1,
            iterations=[],stop_rule=policy,real_rollout_models=['hy4','gpt-6.1-sol'])
    write(output/'status.json',state)
    if args.prepare_only:
        write(output/'rollout_plan.json',dict(models=['hy4','gpt-6.1-sol'],
            fresh_rollouts_per_model_per_iteration=args.rollouts_per_model,
            concurrency=args.concurrency,synthetic_cases_are_not_real_rollouts=True))
        return state
    try:
        while True:
            iteration=output/f'iteration-{number:03d}'
            task=iteration/'task'
            rubric=validate_rubric(read(task/'tests/verifiers/trajectory_rubric.json'))
            state.update(status='running',active_iteration=number)
            write(output/'status.json',state)
            jobs=[(model,rep) for rep in range(1,args.rollouts_per_model+1)
                  for model in ('hy4','gpt-6.1-sol')]
            results=[]
            with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
                pending={pool.submit(evaluate,task,iteration/f'{model}-r{rep}',model,
                    args.image,args.max_turns,args.max_seconds,args.judge_timeout):(model,rep)
                    for model,rep in jobs}
                for future in as_completed(pending):
                    model,rep=pending[future]
                    result=future.result()
                    results.append(result)
                    write(iteration/'rollouts.json',results)
                    print(json.dumps(dict(iteration=number,model=model,repetition=rep,
                        termination=result['termination'],artifact=result.get('reports',{}).get('artifact',{}).get('score'))),flush=True)
            comparison=assess(results,policy)
            write(iteration/'comparison.json',comparison)
            state['iterations']=[s for s in state['iterations'] if s['iteration']!=number]
            state['iterations'].append(dict(iteration=number,comparison=comparison))
            write(output/'status.json',state)
            # A stop claim is made only from fresh real rollouts under this version.
            if comparison['stop']:
                heldout=[]
                for case in [c for c in cases if c['split']=='holdout']:
                    folder=iteration/('holdout-'+case['id'])
                    report=read(folder/'report.json') if (folder/'report.json').exists() else grade(
                        rubric,Path(case['evidence']),folder,timeout=args.judge_timeout)
                    heldout.append(compare(report,case))
                write(iteration/'holdout-feedback.json',heldout)
                state.update(status='criterion_met',selected_task=str(task),
                    selected_rubric=str(task/'tests/verifiers/trajectory_rubric.json'),
                    heldout_judge_checks=heldout,
                    interpretation='Observed separation on this selected task/version. Adaptive task selection is not a general model ranking; synthetic judge labels are not expert-certified gold.')
                write(output/'status.json',state)
                return state
            if any(r['termination'] in ('api_error','infrastructure_error') or any(
                report.get('status')=='error' for report in r.get('reports',{}).values()) or not r.get('reports')
                   for r in results):
                raise RuntimeError('Real rollout infrastructure failed; stopping condition has not been met')
            if args.max_iterations and number>=args.max_iterations:
                state.update(status='budget_exhausted',stop_rule_met=False)
                write(output/'status.json',state)
                return state
            # Judge calibration labels stay fixed; real solver evidence remains unlabelled.
            feedback=[]
            refinement_cases=[]
            for case in [c for c in cases if c['split']=='calibration']:
                folder=iteration/('calibration-'+case['id'])
                report=read(folder/'report.json') if (folder/'report.json').exists() else grade(
                    rubric,Path(case['evidence']),folder,timeout=args.judge_timeout)
                if report['status'] not in ('scored','insufficient_evidence'):
                    raise RuntimeError('Calibration judge failed; do not refine around API failures')
                feedback.append(compare(report,case))
                refinement_cases.append(case)
            for index,result in enumerate(results,1):
                packet=Path(result['run_dir'])/'verification/trajectory/evidence'
                if packet.is_dir():
                    # Model names are removed from refiner-visible folder names and feedback.
                    blind=f'observation-{index:02d}'
                    refinement_cases.append(dict(id=blind,evidence=str(packet)))
                    feedback.append(dict(case_id=blind,label_status='unlabelled_real_execution',
                        judgment=result['reports'].get('trajectory',{}).get('criteria',[]),
                        instruction='These are judge hypotheses, not gold labels. Independently inspect the actions.'))
            refined_folder=iteration/'rubric-refinement'
            if (refined_folder/'proposal.json').is_file():
                candidate=validate_rubric(read(refined_folder/'proposal.json')['rubric'],rubric)
            else:
                candidate=asyncio.run(refine(rubric,feedback,refinement_cases,refined_folder,
                                             'gpt-6.1-sol',args.judge_timeout))
            packets=[Path(c['evidence']) for c in refinement_cases if c['id'].startswith('observation-')]
            packets += [p.resolve() for p in args.prior_evidence]
            framing=iteration/'task-refinement'
            if (framing/'instruction.md').is_file():
                instruction=framing/'instruction.md'
            else:
                instruction=asyncio.run(optimize(task,packets,framing,timeout=args.judge_timeout))
            next_task=output/f'iteration-{number+1:03d}/task'
            if not next_task.exists():
                shutil.copytree(task,next_task,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
                shutil.copy2(instruction,next_task/'instruction.md')
                shutil.copy2(instruction,next_task/'tests/task_instruction.md')
                write(next_task/'tests/verifiers/trajectory_rubric.json',candidate)
                refresh_manifest(next_task)
            number+=1
    except KeyboardInterrupt:
        state.update(status='interrupted',stop_rule_met=False)
    except Exception as exc:
        state.update(status='needs_resume',stop_rule_met=False,error=str(exc))
    write(output/'status.json',state)
    return state


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--image',default='flywheel-acuity-verifier:20261202')
    parser.add_argument('--rollouts-per-model',type=int,default=3)
    parser.add_argument('--concurrency',type=int,default=5)
    parser.add_argument('--max-turns',type=int,default=400)
    parser.add_argument('--max-seconds',type=int,default=1800)
    parser.add_argument('--judge-timeout',type=int,default=300)
    parser.add_argument('--minimum-gap',type=float,default=.20)
    parser.add_argument('--max-iterations',type=int,default=0,help='0=until criterion; a finite cap reports budget_exhausted, not success')
    parser.add_argument('--prior-evidence',type=Path,action='append',default=[])
    parser.add_argument('--resume',action='store_true')
    parser.add_argument('--prepare-only',action='store_true')
    args=parser.parse_args()
    if args.rollouts_per_model<3 or min(args.concurrency,args.max_turns,args.max_seconds,args.judge_timeout)<1:
        parser.error('At least 3 rollouts/model and positive execution limits are required')
    if not 0<args.minimum_gap<=1 or args.max_iterations<0:
        parser.error('minimum-gap must be in (0,1]; max-iterations cannot be negative')
    result=run(args)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result['status'] in ('criterion_met','prepared') else 1


if __name__=='__main__':
    sys.exit(main())
