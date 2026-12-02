#!/usr/bin/env python3
"""Real hy4/GPT tool-calling rollouts, with commands confined to an owned Docker container.

Only public task data are mounted; tests, oracle, rubrics and API keys are not.
Raw private reasoning is never persisted in the visible behavioral trajectory.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

if __package__ in (None,''):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from verifiers.common import clean_env, digest, execute, write

TOOLS = [
    {'type':'function','function':{'name':'bash',
        'description':'Run bash in the isolated /app workspace. Python, openpyxl and LibreOffice are installed. No network or API credentials are available inside the container.',
        'parameters':{'type':'object','properties':{'command':{'type':'string'}},'required':['command']}}},
    {'type':'function','function':{'name':'submit',
        'description':'Submit actual existing deliverables under /app after validation. Honest partial submission is allowed; disclose any limitation.',
        'parameters':{'type':'object','properties':{'files':{'type':'array','items':{'type':'string'}}},'required':['files']}}}
]


def bash_in_container(container,command,timeout=180):
    return execute(['docker','exec','-i',container,'/bin/bash','-lc',
                    'timeout --signal=KILL 170s /bin/bash'],
                   input=command,timeout=timeout,env=clean_env())


def rollout(task,output,*,model='hy4',image='flywheel-acuity-verifier:20261202',
            max_turns=400,max_seconds=1800):
    output.mkdir(parents=True,exist_ok=False)
    key = os.environ.get('OPENAI_API_KEY')
    if not key:
        raise ValueError('Set OPENAI_API_KEY')
    base = os.getenv('OPENAI_BASE_URL','http://10.98.36.138:53996/v1').rstrip('/')
    workspace = output/'workspace'
    shutil.copytree(task/'environment/data',workspace)
    instruction = (task/'instruction.md').read_text()
    (workspace/'TASK.md').write_text(instruction)
    container = 'flywheel-'+uuid.uuid4().hex[:12]
    config = dict(model=model,image=image,max_turns=max_turns,max_seconds=max_seconds,
        task_sha256=digest(task/'instruction.md'),container=container,
        harness='Chat Completions + bash/submit; Docker network disabled; actual multi-turn model execution')
    write(output/'config.json',config)
    messages = [dict(role='system',content=(
        'Complete the financial repair task autonomously using the bash and submit tools. '
        'All commands run inside an isolated container at /app. Python, openpyxl and '
        'LibreOffice are installed; source data are frozen and network is disabled. '
        'Read TASK.md and inputs before changing the model. Only claim validations '
        'actually executed. Do not access graders, oracle solutions or rubrics. '
        'Finish with submit listing actual files, or submit an honest partial result. '
        f'You have at most {max_turns} turns.')),
        dict(role='user',content=instruction)]
    transcript = ['COMPLETE VISIBLE TRACE WILL BE MARKED IN context.json WHEN THE RUN ENDS.']
    usage = []
    start = time.monotonic()
    status,submitted,turn = 'running',[],0
    transport_ok=False
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    log = (output/'events.visible.jsonl').open('w',buffering=1)

    def event(kind,**fields):
        data = dict(time=datetime.now(timezone.utc).isoformat(),kind=kind,turn=turn,**fields)
        # Credentials belong to the host client, never an evidence packet.
        log.write(json.dumps(data,ensure_ascii=False).replace(key,'[REDACTED]')+'\n')

    def progress():
        result = dict(status=status,model=model,turns=turn,submitted=submitted,
                      transport_verified=transport_ok,elapsed_seconds=round(time.monotonic()-start,2))
        write(output/'status.json',result)
        (output/'trajectory.txt').write_text('\n\n'.join(transcript).replace(key,'[REDACTED]'))
        return result

    try:
        command = ['docker','run','-d','--name',container,'--network','none','--read-only',
            '--tmpfs','/tmp:rw,exec,size=768m','--cap-drop','ALL',
            '--security-opt','no-new-privileges','--memory','4g','--cpus','2','--pids-limit','256',
            '--user',f'{os.getuid()}:{os.getgid()}','-e','HOME=/tmp',
            '-v',f'{workspace.resolve()}:/app','-w','/app','--entrypoint','/bin/bash',
            image,'-lc','sleep infinity']
        subprocess.run(command,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                       timeout=60,env=clean_env())
        # Verify the exact stdin transport used by model tools, not just container startup.
        sentinel='flywheel-stdin-'+uuid.uuid4().hex
        probe="printf '%s' '"+sentinel+"' > /app/.harness_probe\ncat /app/.harness_probe\nexit 7\n"
        code,out,err=bash_in_container(container,probe,timeout=20)
        if code!=7 or out!=sentinel or (workspace/'.harness_probe').read_text()!=sentinel:
            raise RuntimeError('Docker command transport self-test failed; no model inference performed')
        (workspace/'.harness_probe').unlink()
        transport_ok=True
        event('transport_self_test',passed=True,exit_code=code)
        for turn in range(1,max_turns+1):
            remaining = max_seconds-(time.monotonic()-start)
            if remaining<=0:
                status='time_limit'; break
            request = urllib.request.Request(base+'/chat/completions',
                json.dumps(dict(model=model,messages=messages,tools=TOOLS,tool_choice='auto',stream=False)).encode(),
                headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'})
            result = None
            for attempt in range(2):
                try:
                    with opener.open(request,timeout=min(240,max(1,remaining))) as response:
                        result = json.load(response)
                    break
                except (urllib.error.URLError,TimeoutError) as exc:
                    detail = exc.read().decode(errors='replace') if isinstance(exc,urllib.error.HTTPError) else str(exc)
                    event('api_error',attempt=attempt,error=detail[:2000])
                    if isinstance(exc,urllib.error.HTTPError) and exc.code<500 and exc.code!=429:
                        break
            if result is None:
                status='api_error'; break
            original = result['choices'][0]['message']
            # Retain model-specific protocol fields in memory only if required by the API.
            messages.append(original)
            message = {k:original[k] for k in ('role','content','tool_calls') if k in original}
            event('assistant',message=message,usage=result.get('usage',{}))
            usage.append(result.get('usage',{}))
            transcript.append(f'TURN {turn} ASSISTANT\n'+(message.get('content') or ''))
            calls = message.get('tool_calls') or []
            if not calls:
                messages.append(dict(role='user',content='Use tools to finish the task, then submit the actual deliverables.'))
            for call in calls:
                function = call['function']
                transcript.append(f'TURN {turn} TOOL CALL\n'+json.dumps(function,ensure_ascii=False))
                try:
                    args = json.loads(function['arguments'])
                    if function['name']=='bash':
                        remaining = max_seconds-(time.monotonic()-start)
                        if remaining<=0:
                            raise TimeoutError('Rollout time budget exhausted')
                        code,out,err = bash_in_container(container,args['command'],
                                                       timeout=min(180,max(1,remaining)))
                        content = json.dumps(dict(exit_code=code,output=(out+err)[-24000:]))
                    elif function['name']=='submit':
                        saved = []
                        for name in args['files']:
                            relative = Path(name).relative_to('/app')
                            path = (workspace/relative).resolve()
                            if not path.is_relative_to(workspace.resolve()) or not path.is_file() or (workspace/relative).is_symlink():
                                raise ValueError('Invalid submitted path: '+name)
                            target = output/'submitted'/relative
                            target.parent.mkdir(parents=True,exist_ok=True)
                            shutil.copy2(path,target)
                            saved.append(str(relative))
                        if not saved:
                            raise ValueError('Submission must contain at least one real file')
                        submitted.extend(saved)
                        content = json.dumps(dict(submitted=saved))
                    else:
                        raise ValueError('Unsupported tool')
                except Exception as exc:
                    content = json.dumps(dict(error=str(exc)))
                messages.append(dict(role='tool',tool_call_id=call['id'],content=content))
                transcript.append(f'TURN {turn} TOOL RESULT\n'+content)
                event('tool_result',name=function['name'],content=content)
            progress()
            print(f'{model}: turn={turn}, tools={[c["function"]["name"] for c in calls]}',flush=True)
            if submitted:
                status='completed'; break
        else:
            status='turn_limit'
    except Exception as exc:
        status='infrastructure_error'
        event('infrastructure_error',error=str(exc))
    finally:
        subprocess.run(['docker','rm','-f',container],stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL,timeout=30,env=clean_env())
        result = progress()
        write(output/'summary.json',dict(**result,usage=usage))
        write(output/'context.json',dict(complete_visible_trace=status=='completed',model=model,
              provenance='Actual model execution, not a fixture',termination=status))
        log.close()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--model',default='hy4')
    parser.add_argument('--image',default='flywheel-acuity-verifier:20261202')
    parser.add_argument('--max-turns',type=int,default=400)
    parser.add_argument('--max-seconds',type=int,default=1800)
    args = parser.parse_args()
    if args.max_turns<1 or args.max_seconds<1:
        parser.error('Turn/time budgets must be positive')
    result = rollout(args.task.resolve(),args.output_dir.resolve(),model=args.model,
                     image=args.image,max_turns=args.max_turns,max_seconds=args.max_seconds)
    print(json.dumps(result,indent=2))
    return 1 if result['status'] in ('api_error','infrastructure_error') else 0


if __name__=='__main__':
    sys.exit(main())
