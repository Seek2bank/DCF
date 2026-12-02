"""Read-only Codex backend registered with rewardkit's public AgentBackend API.

The bundled stock Codex backend pins a different CLI and uses danger-full-access.
This adapter uses the installed CLI and the existing custom Responses provider.
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import signal
import uuid
from urllib.parse import urlparse

from rewardkit.agents import AgentAttempt, AgentBackend, register_agent


class FlywheelCodex(AgentBackend):
    name = 'flywheel-codex'

    async def run(self,prompt,schema,label):
        root = Path(os.environ['REWARDKIT_LOG_DIR'])/f'{label}-{uuid.uuid4().hex[:8]}'
        root.mkdir(parents=True)
        schema_path,output = root/'schema.json',root/'output.json'
        schema_path.write_text(json.dumps(schema))
        (root/'prompt.txt').write_text(prompt)
        base = os.getenv('OPENAI_BASE_URL','http://10.98.36.138:53996/v1')
        key = os.environ.get('OPENAI_API_KEY')
        if not key:
            return AgentAttempt(error=ValueError('Set OPENAI_API_KEY'))
        excluded = sorted(k for k in os.environ if any(s in k.upper() for s in
            ('KEY','TOKEN','SECRET','PASSWORD','AUTH')))
        command = [os.getenv('FLYWHEEL_CODEX','codex'),'--no-daemon',
            '--ask-for-approval','never','exec','--ignore-user-config','--ephemeral',
            '--skip-git-repo-check','--sandbox','read-only','--cd',str(self.cwd),
            '--model',self.judge.model or 'gpt-6.1-sol','--json','--color','never',
            '--output-schema',str(schema_path),'--output-last-message',str(output),
            '-c','model_provider="flywheel"',
            '-c','model_providers.flywheel.name="Flywheel judge service"',
            '-c','model_providers.flywheel.base_url='+json.dumps(base),
            '-c','model_providers.flywheel.env_key="OPENAI_API_KEY"',
            '-c','model_providers.flywheel.wire_api="responses"',
            '-c','model_providers.flywheel.requires_openai_auth=false',
            '-c','shell_environment_policy.exclude='+json.dumps(excluded),
            '-c','model_providers.flywheel.request_max_retries=0',
            '-c','model_providers.flywheel.stream_max_retries=0','-']
        (root/'command.json').write_text(json.dumps(command,indent=2))
        env = os.environ.copy()
        env['CODEX_HOME'] = str(root/'codex_home')
        Path(env['CODEX_HOME']).mkdir()
        host = urlparse(base).hostname
        for name in ('NO_PROXY','no_proxy'):
            env[name] = ','.join(filter(None,[env.get(name,''),host]))
        stdout_file = (root/'events.jsonl').open('wb')
        stderr_file = (root/'stderr.log').open('wb')
        try:
            process = await asyncio.create_subprocess_exec(*command,stdin=asyncio.subprocess.PIPE,
                stdout=stdout_file,stderr=stderr_file,cwd=self.cwd,env=env,start_new_session=True)
            try:
                await asyncio.wait_for(process.communicate(prompt.encode()),timeout=self.judge.timeout)
            except asyncio.TimeoutError:
                os.killpg(process.pid,signal.SIGKILL)
                await process.wait()
                return AgentAttempt(timed_out=True,logs=[str(root/'events.jsonl')])
            if process.returncode or not output.exists():
                return AgentAttempt(error=RuntimeError(f'Codex exited {process.returncode}; see {root}'),
                                    logs=[str(root/'events.jsonl'),str(root/'stderr.log')])
            return AgentAttempt(output=output.read_text(),logs=[str(root/'events.jsonl')])
        finally:
            stdout_file.close(); stderr_file.close()


register_agent(FlywheelCodex)
