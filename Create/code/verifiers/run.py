#!/usr/bin/env python3
"""Run independent axes and publish scores without silently substituting missing ones."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

if __package__ in (None,''):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from verifiers.common import clean_env, execute, read, write

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task',type=Path,required=True)
    parser.add_argument('--workspace',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--prepared-input',type=Path)
    parser.add_argument('--trajectory',type=Path)
    parser.add_argument('--complete',action='store_true')
    parser.add_argument('--skip-trajectory',action='store_true',help='Explicit partial verification; still records trajectory as unavailable')
    parser.add_argument('--model',default='gpt-6.1-sol')
    parser.add_argument('--judge-timeout',type=int,default=300)
    args = parser.parse_args()
    out = args.output_dir.resolve()
    out.mkdir(parents=True,exist_ok=True)
    task,workspace = args.task.resolve(),args.workspace.resolve()
    reports = {}
    jobs = [
        ('artifact',[sys.executable,str(HERE/'artifact.py'),'--task',str(task),
                     '--workspace',str(workspace),'--output',str(out/'artifact.json')]),
        ('env',[sys.executable,str(HERE/'env.py'),'check','--workspace',str(workspace),
                '--baseline',str(task/'tests/env_baseline.json'),'--output',str(out/'env.json')])]
    for axis,command in jobs:
        try:
            code,stdout,stderr = execute(command,timeout=360,env=clean_env())
            (out/f'{axis}.stdout.log').write_text(stdout)
            (out/f'{axis}.stderr.log').write_text(stderr)
            reports[axis] = read(out/f'{axis}.json')
            if code:
                reports[axis].update(status='error',score=None)
        except Exception as exc:
            reports[axis] = dict(axis=axis,status='error',score=None,error=str(exc))
    trace = args.trajectory
    if trace is None and not args.prepared_input:
        candidate = Path(os.getenv('FLYWHEEL_TRAJECTORY','/logs/agent/trajectory.json'))
        if candidate.is_file():
            trace = candidate
    if args.skip_trajectory or (not trace and not args.prepared_input):
        reports['trajectory'] = dict(axis='trajectory',status='unavailable',score=None,
            reason='Explicitly skipped' if args.skip_trajectory else 'No trusted trajectory export was supplied')
    else:
        command = [sys.executable,str(HERE/'trajectory.py'),'--output-dir',str(out/'trajectory'),
            '--model',args.model,'--timeout',str(args.judge_timeout),
            '--rubric',str(task/'tests/verifiers/trajectory_rubric.json')]
        if args.prepared_input:
            command += ['--prepared-input',str(args.prepared_input.resolve())]
        else:
            instruction = task/'instruction.md'
            if not instruction.is_file():
                instruction = task/'tests/task_instruction.md'
            command += ['--trajectory',str(trace.resolve()),'--task',str(instruction)]
            if args.complete:
                command.append('--complete')
        try:
            code,stdout,stderr = execute(command,timeout=args.judge_timeout*4+60)
            (out/'trajectory.stdout.log').write_text(stdout)
            (out/'trajectory.stderr.log').write_text(stderr)
            reports['trajectory'] = read(out/'trajectory/judge/report.json')
            if code:
                reports['trajectory'].update(status='error',score=None)
        except Exception as exc:
            reports['trajectory'] = dict(axis='trajectory',status='error',score=None,error=str(exc))
    write(out/'verification.json',dict(axes=reports,
        complete=all(r['status']=='scored' for r in reports.values()),
        aggregation='Three independent scores; no implicit combined reward'))
    reward = {name:r['score'] for name,r in reports.items()
              if r['status']=='scored' and r['score'] is not None}
    write(out/'reward.json',reward)
    print(reward)
    # A requested but unavailable trajectory is not a successful full verification.
    okay = all(r['status']=='scored' for name,r in reports.items()
               if name!='trajectory' or not args.skip_trajectory)
    return 0 if okay else 1


if __name__=='__main__':
    sys.exit(main())
