#!/usr/bin/env python3
"""Project-owned update entrypoint; app identity cannot be selected by CLI."""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['pack','check','deploy','rollback','image-update'])
    parser.add_argument('--source');parser.add_argument('--bundle');parser.add_argument('--version')
    parser.add_argument('--component');parser.add_argument('--image')
    args=parser.parse_args()
    project=json.loads((ROOT/'tray-update.json').read_text())
    if project.get('schemaVersion')!=1:raise ValueError('更新约定版本无效')
    app_id=project['appId']
    declaration=ROOT/'tray-project.json'
    if declaration.is_file() and json.loads(declaration.read_text())['appId']!=app_id:raise ValueError('更新工具身份与项目不一致')
    here=Path(__file__).resolve().parent
    spec=importlib.util.spec_from_file_location('isolated_deploy',here/'isolated-deploy.py')
    helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
    if args.command=='pack':
        helper.pack(app_id,args.source,args.bundle,args.version);print('已准备本app发布包，未部署');return
    if args.command in {'check','deploy'}:
        with tempfile.TemporaryDirectory() as temp:helper.unpack(args.bundle,temp,app_id)
        if args.command=='check':print('本app发布范围及SHA通过');return
    host=project.get('sshHost')
    remote_bundle=None
    if host:
        if not re.fullmatch(r'[A-Za-z0-9-]+',host):raise ValueError('SSH主机必须是登记的别名')
        if args.command=='deploy':
            slot=['python3',project['hostTool'],'upload-slot','--app',app_id,'--registry',project['hostRegistry'],'--bytes',str(Path(args.bundle).stat().st_size)]
            response=subprocess.check_output(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10',host,shlex.join(slot)])
            remote_bundle=json.loads(response)['path']
            try:subprocess.run(['scp','-q','-o','BatchMode=yes',str(Path(args.bundle).resolve()),host+':'+remote_bundle],check=True)
            except BaseException:
                subprocess.run(['ssh','-o','BatchMode=yes',host,shlex.join(['rm','--',remote_bundle])],check=False)
                raise
        command=['python3',project['hostTool'],args.command,'--app',app_id,'--registry',project['hostRegistry']]
    else:
        command=[sys.executable,str(here/'isolated-deploy.py'),args.command,'--app',app_id,'--registry',str(Path(project['hostRegistry']).expanduser())]
    if args.command=='deploy':command+=['--bundle',remote_bundle or str(Path(args.bundle).resolve())]
    if args.command=='image-update':command+=['--component',args.component,'--image',args.image]
    try:
        if host:subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10',host,shlex.join(command)],check=True)
        else:subprocess.run(command,check=True)
    finally:
        if remote_bundle:subprocess.run(['ssh','-o','BatchMode=yes',host,shlex.join(['rm','--',remote_bundle])],check=True)


if __name__=='__main__':
    try:main()
    except (OSError,ValueError,KeyError,subprocess.SubprocessError) as error:raise SystemExit('本app隔离更新失败：'+str(error))
