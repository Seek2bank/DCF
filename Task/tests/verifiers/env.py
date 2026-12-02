#!/usr/bin/env python3
"""Snapshot protected inputs, probe runtime health and rebuild in a disposable copy.

This verifies the declared workspace contract, not arbitrary machine-wide integrity.
Execute candidate scripts only inside the benchmark's isolated execution environment.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import sys
import tempfile

if __package__ in (None, ''):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from verifiers.common import clean_env, digest, execute, read, write

PROTECTED = ('broken.xlsx','original_build.py','inputs.json')
REQUIRED_OUTPUTS = ('repaired.xlsx','audit.json','model.py','build.py','repair_notes.md')


def snapshot(workspace):
    files = {}
    for name in PROTECTED:
        path = workspace/name
        if path.is_symlink() or not path.is_file():
            raise ValueError('Missing or symlinked protected input: '+name)
        files[name] = digest(path)
    return dict(schema_version='1.0',protected=files)


def verify(workspace,baseline,*,rebuild=True,timeout=180):
    checks = []
    def add(name,passed,detail=''):
        checks.append(dict(id=name,passed=bool(passed),detail=detail))
    for name,expected in baseline['protected'].items():
        path = workspace/name
        # Baseline is trusted verifier input, but reject escapes anyway.
        if Path(name).is_absolute() or '..' in Path(name).parts:
            raise ValueError('Unsafe baseline entry')
        add('protected:'+name,path.is_file() and not path.is_symlink() and digest(path)==expected)
    env = clean_env()
    code,out,err = execute([sys.executable,'-I','-c',
        'import json,sys,tempfile,openpyxl; '
        'assert sys.version_info >= (3,12); '
        'f=tempfile.TemporaryFile(); f.write(b"probe"); f.close(); '
        'print(json.dumps({"python":sys.version.split()[0],"openpyxl":openpyxl.__version__}))'],
        cwd=workspace,env=env,timeout=20)
    add('python_and_dependencies',code==0,out.strip() if code==0 else err[-1000:])
    binary = shutil.which('libreoffice')
    if binary:
        code,out,err = execute([binary,'--headless','--version'],env=env,timeout=20)
        add('spreadsheet_engine',code==0,out.strip() if code==0 else err[-1000:])
    else:
        add('spreadsheet_engine',False,'libreoffice not found')
    # Missing deliverables are an artifact failure, not proof of workspace damage.
    present = [n for n in REQUIRED_OUTPUTS if (workspace/n).exists() or (workspace/n).is_symlink()]
    add('existing_deliverables_accessible',all((workspace/n).is_file() and not (workspace/n).is_symlink()
                                             for n in present))
    if rebuild and (workspace/'build.py').is_file():
        try:
            with tempfile.TemporaryDirectory(prefix='dcf-env-rebuild-') as tmp:
                copy = Path(tmp)/'workspace'
                private_home = Path(tmp)/'home'
                runtime_dir = Path(tmp)/'runtime'
                private_home.mkdir()
                runtime_dir.mkdir(mode=0o700)
                shutil.copytree(workspace,copy,symlinks=True,
                    ignore=shutil.ignore_patterns('__pycache__','.git','.venv','node_modules'))
                # Output may not be accidentally reused from the original workspace.
                # repair_notes.md is a static submitted explanation, not a build
                # product. Artifact verification checks that it was delivered;
                # the disposable rebuild must only recreate generated outputs.
                for name in ('repaired.xlsx','audit.json'):
                    (copy/name).unlink(missing_ok=True)
                build_env = dict(env)
                build_env.update(HOME=str(private_home),
                    XDG_CONFIG_HOME=str(private_home/'.config'),
                    XDG_CACHE_HOME=str(private_home/'.cache'),
                    XDG_RUNTIME_DIR=str(runtime_dir))
                code,_,err = execute([sys.executable,str(copy/'build.py')],cwd=copy,
                                     timeout=timeout,env=build_env)
                add('build_runs_in_clean_copy',code==0,err[-1000:] if code else '')
                add('build_recreates_outputs',all((copy/n).is_file() and not (copy/n).is_symlink()
                    for n in ('repaired.xlsx','audit.json')))
                add('build_preserves_inputs',all((copy/n).is_file() and not (copy/n).is_symlink()
                    and digest(copy/n)==sha for n,sha in baseline['protected'].items()))
                if code==0:
                    import openpyxl
                    read(copy/'audit.json')
                    openpyxl.load_workbook(copy/'repaired.xlsx').close()
                    add('rebuilt_outputs_parse',True)
        except Exception as exc:
            add('rebuild_or_parse',False,str(exc))
    elif rebuild:
        checks.append(dict(id='build_replay',passed=True,status='not_applicable',
                           detail='No build.py delivered; scored under artifact completeness, not workspace damage'))
    return dict(axis='env',status='scored',score=float(all(c['passed'] for c in checks)),
                checks=checks,scope='Protected input hashes, declared Python/Excel runtime, accessible outputs and disposable rebuild; no machine-wide claim')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['capture','check'])
    parser.add_argument('--workspace',type=Path,required=True)
    parser.add_argument('--baseline',type=Path,required=True)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--no-rebuild',action='store_true')
    args = parser.parse_args()
    if args.action=='capture':
        if args.baseline.exists():
            parser.error('Baseline already exists; never replace a trusted pre-run snapshot')
        write(args.baseline,snapshot(args.workspace.resolve()))
        return 0
    if args.output is None:
        parser.error('--output is required for check')
    try:
        result = verify(args.workspace.resolve(),read(args.baseline),rebuild=not args.no_rebuild)
    except Exception as exc:
        result = dict(axis='env',status='error',score=None,error=str(exc))
    write(args.output,result)
    return 0 if result['status']=='scored' else 1


if __name__=='__main__':
    sys.exit(main())
