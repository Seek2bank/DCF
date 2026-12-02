#!/usr/bin/env python3
"""Real Docker stdin/exit-code/file-write and trusted oracle smoke check, without any LLM."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import uuid

if __package__ in (None,''):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from verifiers.common import clean_env,write
from verifiers.solver_rollout import bash_in_container


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task',type=Path,required=True)
    parser.add_argument('--image',default='flywheel-acuity-verifier:20261202')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    container='flywheel-transport-'+uuid.uuid4().hex[:10]
    checks=[]
    with tempfile.TemporaryDirectory(prefix='flywheel-transport-') as tmp:
        workspace=Path(tmp)/'work'
        shutil.copytree(args.task/'environment/data',workspace)
        for name in ('model.py','build.py'):
            shutil.copy2(args.task/'solution'/name,workspace/name)
        try:
            subprocess.run(['docker','run','-d','--name',container,'--network','none','--read-only',
                '--tmpfs','/tmp:rw,exec,size=768m','--user',f'{os.getuid()}:{os.getgid()}',
                '-e','HOME=/tmp','-v',f'{workspace}:/app','-w','/app','--entrypoint','/bin/bash',
                args.image,'-lc','sleep infinity'],check=True,capture_output=True,env=clean_env())
            code,out,err=bash_in_container(container,"printf 'stdin-ok' > /app/probe\ncat /app/probe\nexit 7\n",20)
            checks.append(dict(id='stdin_file_write_and_exit_code',passed=code==7 and out=='stdin-ok'
                and (workspace/'probe').read_text()=='stdin-ok',exit_code=code,output=out,stderr=err))
            code,out,err=bash_in_container(container,'python3 /app/build.py\n',180)
            checks.append(dict(id='trusted_oracle_build_in_container',passed=code==0,stderr=err))
            audit=json.loads((workspace/'audit.json').read_text())
            checks.append(dict(id='actual_excel_python_agreement',passed=audit['max_abs_error']<1e-7,
                               maximum_error=audit['max_abs_error']))
        finally:
            subprocess.run(['docker','rm','-f',container],capture_output=True,env=clean_env())
    report=dict(passed=all(c['passed'] for c in checks),checks=checks)
    write(args.output,report)
    print(json.dumps(report,indent=2))
    return 0 if report['passed'] else 1


if __name__=='__main__':
    sys.exit(main())
