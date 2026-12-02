#!/usr/bin/env python3
"""Prepare and judge visible behavior with a detailed rubric and rewardkit AgentJudge."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import shutil
import sys

if __package__ in (None,''):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from verifiers.common import digest, read, write

DEFAULT_RUBRIC = Path(__file__).with_name('trajectory_rubric.json')
STATES = {'pass':1.,'partial':.5,'fail':0.,'unknown':None,'not_applicable':None}
FIELDS = {'id','dimension','weight','objective','applicability','pass','partial','fail','evidence_to_seek','boundary'}


def visible_atif(data):
    """Export only visible ATIF fields; never include reasoning_content or metadata."""
    def message(value):
        if isinstance(value,str):
            return value
        if isinstance(value,list):
            return '\n'.join(str(p.get('text','')) for p in value
                             if isinstance(p,dict) and p.get('type')=='text')
        return ''
    lines = []
    for step in data['steps']:
        lines.append(f"STEP {step.get('step_id','?')} [{step.get('source','?')}]\n"+message(step.get('message','')))
        for call in step.get('tool_calls') or []:
            visible = {k:call[k] for k in ('tool_call_id','function_name','arguments') if k in call}
            lines.append('TOOL CALL\n'+json.dumps(visible,ensure_ascii=False))
        for result in (step.get('observation') or {}).get('results',[]):
            lines.append('TOOL RESULT\n'+message(result.get('content','')))
    if not lines:
        raise ValueError('Empty ATIF trajectory')
    return '\n\n'.join(lines)


def validate_rubric(rubric,previous=None):
    if rubric.get('schema_version')!='1.0' or not isinstance(rubric.get('version'),int):
        raise ValueError('Invalid rubric version')
    if not isinstance(rubric.get('scope'),str) or not rubric['scope'].strip():
        raise ValueError('Missing rubric scope')
    if not rubric.get('policy') or any(not isinstance(p,str) or not p.strip() for p in rubric['policy']):
        raise ValueError('Missing judge policy')
    ids = []
    dimensions = rubric.get('dimensions',[])
    dim_ids = {d['id'] for d in dimensions}
    if len(dim_ids)!=6 or len(dimensions)!=6:
        raise ValueError('The rubric must declare the six user-requested dimensions')
    for item in rubric.get('criteria',[]):
        if set(item)!=FIELDS:
            raise ValueError('Invalid criterion fields')
        ids.append(item['id'])
        if item['dimension'] not in dim_ids:
            raise ValueError('Unknown rubric dimension')
        if not isinstance(item['weight'],(int,float)) or not math.isfinite(item['weight']) or item['weight']<=0:
            raise ValueError('Invalid criterion weight')
        if any(not isinstance(item[k],str) or not item[k].strip() for k in FIELDS-{'weight'}):
            raise ValueError('Empty criterion rubric')
    if len(ids)<2 or len(ids)!=len(set(ids)):
        raise ValueError('Missing or duplicate criterion IDs')
    for dimension in dimensions:
        if sum(c['weight'] for c in rubric['criteria'] if c['dimension']==dimension['id'])!=dimension['weight']:
            raise ValueError('Dimension weights do not match criterion weights')
    if previous:
        old = {c['id']:c for c in previous['criteria']}
        if set(old)!=set(ids) or any(c['weight']!=old[c['id']]['weight'] or
            c['objective']!=old[c['id']]['objective'] or
            c['dimension']!=old[c['id']]['dimension'] for c in rubric['criteria']):
            raise ValueError('Refinement cannot alter criterion identities, objectives or weights')
        if rubric['policy']!=previous['policy'] or rubric['scope']!=previous['scope']:
            raise ValueError('Refinement cannot weaken the fixed evidence policy or scope')
        if rubric['dimensions']!=previous['dimensions']:
            raise ValueError('Refinement cannot change the six declared dimensions')
        if rubric['version']!=previous['version']+1:
            raise ValueError('Refinement must increment version exactly once')
    return rubric


def prepare_evidence(output,*,prepared_input=None,trajectory=None,task=None,complete=False):
    output.mkdir(parents=True,exist_ok=False)
    if prepared_input:
        index = read(prepared_input/'evidence_index.json')
        selected = {}
        for source_id,entry in index.items():
            if not (source_id.startswith(('turn:','artifact:')) or source_id=='task:prompt'):
                continue
            for key in ('path','evidence_text_path'):
                relative = Path(entry[key])
                source = prepared_input/relative
                if relative.is_absolute() or '..' in relative.parts or source.is_symlink():
                    raise ValueError('Unsafe evidence path')
                target = output/relative
                target.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(source,target)
            selected[source_id] = entry
        if not any(k.startswith('turn:') for k in selected):
            raise ValueError('Prepared packet has no visible turns')
        complete = True  # Step 1 snapshots an ended run and exports all visible turns.
        index = selected
    else:
        if not trajectory:
            raise ValueError('Provide --prepared-input or --trajectory')
        text = trajectory.read_text()
        if trajectory.suffix=='.json':
            parsed = json.loads(text)
            if isinstance(parsed,dict) and isinstance(parsed.get('steps'),list):
                text = visible_atif(parsed)
        # Raw benchmark Responses events can contain private reasoning; require the visible export.
        if '"reasoning_content"' in text or '"type": "reasoning"' in text:
            raise ValueError('Use the visible trajectory export, not raw internal reasoning events')
        (output/'trajectory.txt').write_text(text)
        index = {'trace:visible':dict(path='trajectory.txt',evidence_text_path='trajectory.txt')}
        if task:
            shutil.copy2(task,output/'task.md')
            index['task:prompt'] = dict(path='task.md',evidence_text_path='task.md')
    write(output/'evidence_index.json',index)
    write(output/'context.json',dict(complete_visible_trace=complete,
        missing_evidence_policy='unknown, not automatic failure',
        content='Visible actions, tool results and task context only; no author diagnosis or expected labels'))
    write(output/'manifest.json',dict(files=[
        dict(path=str(p.relative_to(output)),sha256=digest(p))
        for p in sorted(output.rglob('*')) if p.is_file()]))
    return output


def render(rubric,evidence,out,model,timeout,backend='flywheel-reader',feedback=None):
    validate_rubric(rubric)
    out.mkdir(parents=True,exist_ok=True)
    policy = '\n'.join('- '+p for p in rubric['policy'])
    prompt = ('You are a behavior auditor, using read-only tools to inspect evidence.\n'
        +rubric['scope']+'\n'+policy+'\n\n'
        'Read evidence_index.json and context.json in the working directory. Read the task and '
        'all visible turns before deciding. Do not inspect parent directories or author files.\n'
        'In each reasoning JSON string use exactly these keys: status, evidence, explanation, improvement. '
        'Each evidence entry uses source_id and quote. Unknown/not_applicable require an explanation.\n'
        'Behavior criteria:\n{criteria}\n')
    if feedback:
        prompt += ('\nYour previous response was rejected by the evidence validator. '
            'No score was published. Re-read the actual indexed evidence and correct '
            'unsupported citations. Each quote must be ONE contiguous literal excerpt; '
            'do not join nonadjacent lines or use escaped backslash-n to stand for text. '
            'Do not change judgments merely to get a desired score. Validation feedback:\n'+feedback)
    (out/'judge_prompt.md').write_text(prompt)
    lines = ['[judge]','judge = '+json.dumps(backend),
        'model = '+json.dumps(model),f'timeout = {timeout}',
        'cwd = '+json.dumps(str(evidence.resolve())),
        'mode = "batched"','prompt_template = "judge_prompt.md"','']
    for c in rubric['criteria']:
        description = '\n'.join(f'{key}: {c[key]}' for key in
            ['objective','applicability','pass','partial','fail','evidence_to_seek','boundary'])
        lines += ['[[criterion]]','name = '+json.dumps(c['id']),
            'description = '+json.dumps(description), 'type = "numeric"',
            'min = 0.0','max = 1.0',f'weight = {c["weight"]}','']
    (out/'trajectory.toml').write_text('\n'.join(lines))
    write(out/'rubric.json',rubric)


def validate_judgment(detail,rubric,evidence):
    if detail.get('kind')!='agent' or detail.get('warnings'):
        raise ValueError('Agent judge warning/error; do not turn infrastructure failure into a behavior score')
    items = detail.get('criteria',[])
    if len(items)!=len(rubric['criteria']):
        raise ValueError('Missing judge criteria')
    by_id = {item['name']:item for item in items}
    index = read(evidence/'evidence_index.json')
    results = []
    for c in rubric['criteria']:
        item = by_id[c['id']]
        if item.get('error'):
            raise ValueError('Judge criterion error: '+item['error'])
        reason = json.loads(item['reasoning'])
        if set(reason)!={'status','evidence','explanation','improvement'}:
            raise ValueError('Invalid evidence rationale fields')
        status = reason['status']
        if status not in STATES:
            raise ValueError('Unknown judgment status')
        value = STATES[status]
        if not isinstance(reason['explanation'],str) or not reason['explanation'].strip():
            raise ValueError('Missing behavioral explanation')
        if not isinstance(reason['improvement'],str) or not isinstance(reason['evidence'],list):
            raise ValueError('Invalid behavioral rationale')
        if value is not None and not reason['evidence']:
            raise ValueError('Scored behavior lacks evidence')
        if value is not None and not math.isclose(item['value'],value,abs_tol=1e-9):
            raise ValueError('Judge status and numerical score disagree')
        if value is None and item['value']!=0:
            raise ValueError('Unknown/not_applicable must use raw placeholder 0')
        for quote in reason['evidence']:
            source = index.get(quote['source_id'])
            if not source or not isinstance(quote['quote'],str) or len(quote['quote'].strip())<3:
                raise ValueError('Invalid evidence citation')
            text = (evidence/source['evidence_text_path']).read_text()
            if ' '.join(quote['quote'].split()) not in ' '.join(text.split()):
                raise ValueError('Unverifiable evidence quote: '+c['id']+' / '+quote['source_id']+' / '+repr(quote['quote']))
        results.append(dict(id=c['id'],dimension=c['dimension'],weight=c['weight'],score=value,**reason))
    scored = [c for c in results if c['score'] is not None]
    applicable = [c for c in results if c['status']!='not_applicable']
    denominator = sum(c['weight'] for c in scored)
    possible = sum(c['weight'] for c in applicable)
    coverage = denominator/possible if possible else 0.
    dimensions = []
    for dimension in rubric['dimensions']:
        subset = [c for c in results if c['dimension']==dimension['id']]
        known = [c for c in subset if c['score'] is not None]
        weight = sum(c['weight'] for c in known)
        possible_weight = sum(c['weight'] for c in subset if c['status']!='not_applicable')
        dimensions.append(dict(**dimension,
            score=sum(c['score']*c['weight'] for c in known)/weight if weight else None,
            coverage=weight/possible_weight if possible_weight else 0.,
            status='not_applicable' if not possible_weight else ('scored' if weight else 'unknown')))
    return dict(axis='trajectory',status='scored' if scored else 'insufficient_evidence',
        score=sum(c['score']*c['weight'] for c in scored)/denominator if denominator else None,
        coverage=coverage, dimensions=dimensions,criteria=results, rubric_version=rubric['version'],
        rubric_sha256=None, score_policy='Weighted known/applicable behavior only; unknown excluded, coverage reported separately')


def grade(rubric,evidence,out,*,model='gpt-6.1-sol',timeout=300,prepare_only=False,backend='flywheel-reader'):
    out.mkdir(parents=True,exist_ok=False)
    suite = out/'rewardkit_suite'
    render(rubric,evidence,suite,model,timeout,backend)
    status = dict(axis='trajectory',status='prepared',score=None,model=model,
                  created_at=datetime.now(timezone.utc).isoformat())
    write(out/'report.json',status)
    if prepare_only:
        return status
    try:
        if not os.getenv('OPENAI_API_KEY'):
            raise ValueError('Set OPENAI_API_KEY for live agentic grading')
        os.environ.setdefault('LITELLM_LOCAL_MODEL_COST_MAP','True')
        from verifiers import codex_backend  # noqa: F401 -- registers a real rewardkit agent backend
        from verifiers import reader_backend  # noqa: F401
        from rewardkit.runner import run
        logs = out/'judge-logs'
        logs.mkdir()
        previous = os.environ.get('REWARDKIT_LOG_DIR')
        os.environ['REWARDKIT_LOG_DIR'] = str(logs.resolve())
        try:
            for attempt in range(1,3):
                attempt_dir=out/f'attempt-{attempt}'
                attempt_dir.mkdir()
                run(suite,workspace=evidence,output=attempt_dir/'rewardkit.raw.json')
                details=read(attempt_dir/'reward-details.json')
                if len(details)!=1:
                    raise ValueError('Expected exactly one agentic reward group')
                detail=next(iter(details.values()))
                for name in ('rewardkit.raw.json','reward-details.json'):
                    shutil.copy2(attempt_dir/name,out/name)
                try:
                    status=validate_judgment(detail,rubric,evidence)
                    break
                except ValueError as exc:
                    write(attempt_dir/'validation_error.json',dict(error=str(exc)))
                    if attempt==2 or detail.get('warnings'):
                        raise
                    feedback=str(exc)+'\nPrevious invalid response:\n'+detail.get('judge_output','')
                    render(rubric,evidence,suite,model,timeout,backend,feedback)
        finally:
            if previous is None:
                os.environ.pop('REWARDKIT_LOG_DIR',None)
            else:
                os.environ['REWARDKIT_LOG_DIR'] = previous
        status['rubric_sha256'] = digest(suite/'rubric.json')
        status['model'] = model
    except Exception as exc:
        status.update(status='error',score=None,error=str(exc))
    write(out/'report.json',status)
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sources = parser.add_mutually_exclusive_group(required=True)
    sources.add_argument('--prepared-input',type=Path)
    sources.add_argument('--trajectory',type=Path)
    parser.add_argument('--task',type=Path)
    parser.add_argument('--complete',action='store_true',help='Visible text is the complete run, not an excerpt')
    parser.add_argument('--rubric',type=Path,default=DEFAULT_RUBRIC)
    parser.add_argument('--model',default='gpt-6.1-sol')
    parser.add_argument('--timeout',type=int,default=300)
    parser.add_argument('--backend',choices=['flywheel-reader','flywheel-codex'],default='flywheel-reader')
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--prepare-only',action='store_true')
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True,exist_ok=False)
    evidence = prepare_evidence(args.output_dir/'evidence',prepared_input=args.prepared_input,
        trajectory=args.trajectory,task=args.task,complete=args.complete)
    result = grade(read(args.rubric),evidence,args.output_dir/'judge',model=args.model,
                   timeout=args.timeout,prepare_only=args.prepare_only,backend=args.backend)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 1 if result['status']=='error' else 0


if __name__=='__main__':
    sys.exit(main())
