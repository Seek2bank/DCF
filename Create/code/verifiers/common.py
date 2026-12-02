from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess


def read(path):
    return json.loads(Path(path).read_text())


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def clean_env():
    """Keep runtime settings but never pass judge credentials to candidate scripts."""
    return {k:v for k,v in os.environ.items()
            if not any(word in k.upper() for word in ('KEY','TOKEN','SECRET','PASSWORD','AUTH'))}


def execute(command, *, cwd=None, timeout=120, env=None, input=None):
    process = subprocess.Popen(command, cwd=cwd, env=env, text=True,
        stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    try:
        stdout,stderr = process.communicate(input, timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        raise TimeoutError(f'Process exceeded {timeout}s: {command[0]}')
    return process.returncode,stdout,stderr
