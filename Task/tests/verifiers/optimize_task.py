#!/usr/bin/env python3
"""Improve task framing using real traces, preserving the exact deliverable/financial contract."""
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
from verifiers.common import read, write

MARKER='Deliver `/app/repaired.xlsx`'


async def optimize(task,evidence_packets,output,*,model='gpt-6.1-sol',timeout=300):
    from rewardkit.models import AgentJudge
    from verifiers.reader_backend import EvidenceReader
    output.mkdir(parents=True,exist_ok=False)
    context=output/'context'
    context.mkdir()
    current=(task/'instruction.md').read_text()
    if MARKER not in current:
        raise ValueError('Missing immutable deliverable contract marker')
    _,contract=current.split(MARKER,1)
    (context/'instruction.md').write_text(current)
    for number,packet in enumerate(evidence_packets,1):
        shutil.copytree(packet,context/f'evidence-{number:02d}')
    prompt='''Improve only the introductory framing of this financial repair task
using the provided visible execution evidence. Identify general ambiguities,
unhelpful framing and opportunities for clear diagnostic requirements. Do not
target a model identity, leak oracle numbers or formulas, add chart requirements,
add dependencies, or make unsupported assumptions about reasoning. Return a new
intro and a concise change log. The entire deliverable specification starting
with `Deliver /app/repaired.xlsx` and financial acceptance contract are immutable
and will be appended unchanged. The intro must identify broken.xlsx,
original_build.py and inputs.json, describe the frozen offline packet and retain
the Historical/DCF layout. Do not access parent directories or change files.
'''
    schema=dict(type='object',additionalProperties=False,
        properties={'intro':{'type':'string'},'changes':{'type':'array','items':{'type':'string'}}},
        required=['intro','changes'])
    previous=os.environ.get('REWARDKIT_LOG_DIR')
    os.environ['REWARDKIT_LOG_DIR']=str((output/'logs').resolve())
    try:
        judge=AgentJudge(agent='flywheel-reader',model=model,timeout=timeout,cwd=str(context.resolve()))
        async with EvidenceReader(judge,str(context.resolve())) as backend:
            attempt=await backend.run(prompt,schema,'task-refine')
        if attempt.error or attempt.timed_out:
            raise RuntimeError(str(attempt.error or 'Task refiner timed out'))
        proposal=json.loads(attempt.output)
        intro=proposal['intro']
        if not isinstance(intro,str) or not 50<len(intro)<14000:
            raise ValueError('Invalid task framing length')
        if any(name not in intro for name in ('broken.xlsx','original_build.py','inputs.json','Historical','DCF')):
            raise ValueError('Task refiner dropped a required input/layout description')
        if any(name in intro.lower() for name in ('hy4','gpt-6','gpt wins','make the score')):
            raise ValueError('Model-targeted task framing is forbidden')
        if MARKER in intro:
            raise ValueError('Task refiner attempted to replace the protected contract')
        final=intro.strip()+'\n\n'+MARKER+contract
        (output/'instruction.md').write_text(final)
        write(output/'proposal.json',proposal)
        return output/'instruction.md'
    finally:
        if previous is None:
            os.environ.pop('REWARDKIT_LOG_DIR',None)
        else:
            os.environ['REWARDKIT_LOG_DIR']=previous


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task',type=Path,required=True)
    parser.add_argument('--evidence',type=Path,action='append',required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    print(asyncio.run(optimize(args.task.resolve(),args.evidence,args.output_dir.resolve())))


if __name__=='__main__':
    main()
