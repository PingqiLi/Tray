#!/usr/bin/env python3
"""Standalone Tray project checks and local release preparation; no runtime SDK.

Copy into an app's scripts/tray-contract.py. Never deploys, registers, reads
production storage, changes services, or follows runtime compatibility links.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tarfile
import tempfile
from datetime import datetime, timezone
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def local(value):
    path = Path(value)
    if path.is_absolute() or '..' in path.parts or (not path.parts and value != '.'):
        raise ValueError('项目文件必须使用不含 .. 的相对路径')
    target = ROOT / path
    if any(p.is_symlink() for p in [target, *target.parents] if p != ROOT.parent):
        raise ValueError('项目文件不能通过符号链接读取')
    if not target.resolve().is_relative_to(ROOT):
        raise ValueError('项目文件越界')
    return target


def git(*args):
    return subprocess.check_output(['git', '-C', str(ROOT), *args]).decode().strip()


def private(name):
    parts = Path(name).parts
    leaf = Path(name).name.lower()
    return (any(p.lower() in {'.git', '.local', '.venv', 'node_modules', 'private',
                             'evidence', 'local', '__pycache__', 'storage', 'release', 'releases'} for p in parts)
            or (leaf.startswith('.env') and leaf != '.env.example')
            or leaf in {'rclone.conf', 'auth.json'} or 'credential' in leaf or leaf.endswith(('.secret', '.pem', '.key', '.p12', '.jks', '.keystore',
                '.mobileprovision', '.sqlite', '.sqlite3', '.db', '.log', '-wal', '-shm')))


def inventory(config):
    names = git('ls-files', '-c', '-o', '--exclude-standard', '-z').split('\0')
    roots = config['sourceRoots']
    records = []
    for name in sorted(set(n for n in names if n)):
        if not any(name == r or name.startswith(r.rstrip('/') + '/') for r in roots) or private(name):
            continue
        path = local(name)
        if path.is_file():
            records.append({'file': name, 'bytes': path.stat().st_size, 'sha256': digest(path)})
    if not records:
        raise ValueError('未找到可封存的项目源码')
    return records


def check():
    config = json.loads(local('tray-project.json').read_text())
    manifest_path = local('app.tray.json')
    if manifest_path.stat().st_size > 262144:
        raise ValueError('注册文件超过 256 KiB')
    manifest = json.loads(manifest_path.read_text())
    if config['developmentProtocolVersion'] != '1' or config['schemaVersion'] != 1:
        raise ValueError('不支持的开发约定版本')
    if manifest['schemaVersion'] != 1 or manifest['id'] != config['appId']:
        raise ValueError('应用 ID 或注册协议版本不一致')
    if not re.fullmatch(r'[a-z0-9]+([.-][a-z0-9]+)*', manifest['id']) or len(manifest['id']) > 100:
        raise ValueError('无效的应用 ID')
    if not manifest['name'].strip() or len(manifest['name']) > 40:
        raise ValueError('无效的应用名称')
    launch = manifest['launch']
    if launch['kind'] == 'url':
        from urllib.parse import urlsplit
        url = urlsplit(launch['value'])
        if url.scheme not in {'http', 'https'} or not url.hostname or url.username or url.password:
            raise ValueError('入口必须是无内嵌凭据的 HTTP/HTTPS 地址')
    elif launch['kind'] == 'bundleID':
        if not re.fullmatch(r'[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+', launch['value']):
            raise ValueError('无效的 bundle ID')
    else:
        raise ValueError('不支持的入口类型')
    icon = base64.b64decode(manifest['iconPNG'], validate=True)
    if len(icon) < 24 or len(icon) > 65536 or icon[:8] != b'\x89PNG\r\n\x1a\n' or icon[12:16] != b'IHDR':
        raise ValueError('图标必须是 64 KiB 以内的 PNG')
    width, height = struct.unpack('>II', icon[16:24])
    if not 0 < width <= 512 or not 0 < height <= 512:
        raise ValueError('图标尺寸超出协议范围')
    for key in ['brand', 'storage', 'operations']:
        if not local(config['documents'][key]).is_file():
            raise ValueError('缺少项目规范文件：' + key)
    if not local(config['brand']['source']).is_file():
        raise ValueError('缺少品牌源资源')
    if not config['storage']['entries']:
        raise ValueError('缺少存储分类')
    for entry in config['storage']['entries']:
        for key in ['name', 'host', 'location', 'role', 'access', 'recovery']:
            if not isinstance(entry.get(key), str) or not entry[key].strip():
                raise ValueError('存储分类缺字段：' + key)
    for target in config['release']['targets'].values():
        for command in target['commands']:
            if not command or not all(isinstance(arg, str) for arg in command):
                raise ValueError('构建命令必须是参数数组')
        local(target.get('cwd', '.'))
    for name in config['release']['targets']:
        if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', name):
            raise ValueError('发布目标名称必须是小写标识')
    if config['release'].get('versionSource'):
        package = json.loads(local(config['release']['versionSource']).read_text())
        if package['version'] != config['release']['version']:
            raise ValueError('项目声明与包版本不一致')
    output = local(config['release']['root'])
    # check-ignore does not require creating or opening production directories.
    for name in [str(output.relative_to(ROOT) / 'probe'), 'storage/probe']:
        result = subprocess.run(['git', '-C', str(ROOT), 'check-ignore', '-q', name])
        if result.returncode != 0:
            raise ValueError('生成目录未被 Git 忽略：' + name)
    if config.get('deployment'):
        import importlib.util
        spec = importlib.util.spec_from_file_location('personal_access', Path(__file__).with_name('personal-access.py'))
        access = importlib.util.module_from_spec(spec); spec.loader.exec_module(access)
        deploy = access.deployment_check(local(config['deployment']['manifest']))
        if deploy['appId'] != config['appId']: raise ValueError('部署声明 appId 不一致')
        if not local(deploy['modes']['personal']['operationsDocument']).is_file(): raise ValueError('缺少个人部署运维文档')
    if config.get('deployment', {}).get('isolation'):
        isolation = config['deployment']['isolation']
        update = json.loads(local(isolation['manifest']).read_text())
        if isolation.get('protocolVersion') != '1' or update.get('schemaVersion') != 1 or update.get('appId') != config['appId'] or update.get('scope') != 'single-app' or update.get('sharedRuntime') is not False:
            raise ValueError('单app隔离更新声明不一致')
        if not local(isolation['operations']).is_file() or not local('scripts/tray-update.py').is_file() or not local('scripts/isolated-deploy.py').is_file():
            raise ValueError('缺少隔离更新工具或运维资料')
    print('项目协议静态检查通过：' + manifest['name'] + '（不代表正式部署、注册或恢复已验收）')
    return config


def archive(destination, entries):
    with tarfile.open(destination, 'w:gz') as package:
        for name, path in entries:
            if private(name) or path.is_symlink():
                raise ValueError('产物含私有文件或符号链接：' + name)
            info = package.gettarinfo(str(path), arcname=name)
            info.uid = info.gid = 0
            info.uname = info.gname = ''
            with path.open('rb') as stream:
                package.addfile(info, stream)


def prepare(config, target_name):
    target = config['release']['targets'][target_name]
    before = inventory(config)
    source_id = hashlib.sha256(encoded(before)).hexdigest()
    for command in target['commands']:
        subprocess.run(command, cwd=local(target.get('cwd', '.')),
                       env={**os.environ, **target.get('environment', {})}, check=True)
    if inventory(config) != before:
        raise ValueError('构建期间源码发生变化，未封存发布资料')
    version = config['release']['version']
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]*', version):
        raise ValueError('无效的应用版本')
    release_root = local(config['release']['root'])
    release_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.tray-prepare-', dir=release_root) as tmp:
        stage = Path(tmp)
        source = stage / 'source.tar.gz'
        archive(source, [(r['file'], local(r['file'])) for r in before])
        with tarfile.open(source, 'r:gz') as package:
            for record in before:
                result = hashlib.sha256()
                with package.extractfile(record['file']) as stream:
                    for block in iter(lambda: stream.read(1024 * 1024), b''):
                        result.update(block)
                if result.hexdigest() != record['sha256']:
                    raise ValueError('封存期间源码发生变化，未发布候选目录')
        (stage / 'source-inventory.json').write_bytes(encoded(before))
        shutil.copy2(local('app.tray.json'), stage / 'app.tray.json')
        shutil.copy2(local('tray-project.json'), stage / 'tray-project.json')
        if config.get('deployment'):
            shutil.copy2(local(config['deployment']['manifest']), stage / 'tray-deployment.json')
        artifacts = []
        if target['artifacts']:
            entries = []
            for item in target['artifacts']:
                path = local(item)
                if path.is_file():
                    entries.append((item, path))
                elif path.is_dir():
                    for child in sorted(path.rglob('*')):
                        if child.is_symlink():
                            raise ValueError('构建产物不能含符号链接')
                        if child.is_file():
                            entries.append((child.relative_to(ROOT).as_posix(), child))
                else:
                    raise ValueError('缺少构建产物：' + item)
            archive(stage / 'artifacts.tar.gz', entries)
            artifacts.append({'file': 'artifacts.tar.gz', 'sha256': digest(stage / 'artifacts.tar.gz')})
        receipt = {
            'developmentProtocolVersion': '1', 'appId': config['appId'],
            'version': version, 'target': target_name, 'status': 'prepared',
            'sourceRevision': git('rev-parse', 'HEAD'),
            'sourceWorkingTree': bool(git('status', '--porcelain')),
            'sourceSnapshotSha256': source_id,
            'sourceArchive': {'file': 'source.tar.gz', 'sha256': digest(source)},
            'releasedAt': None, 'preparedAt': datetime.now(timezone.utc).isoformat(),
            'dataSchemaVersion': config.get('dataSchemaVersion'),
            'registrationFile': 'app.tray.json', 'artifacts': artifacts,
            'buildCommands': target['commands'],
            'deployment': 'not-performed', 'registration': 'not-performed',
            'requirements': target.get('requirements', []),
        }
        (stage / 'release.json').write_bytes(encoded(receipt))
        files = [p for p in stage.iterdir() if p.is_file()]
        (stage / 'SHA256SUMS').write_text(''.join(f'{digest(p)}  {p.name}\n' for p in sorted(files)))
        destination = release_root / version / (target_name + '-candidate-' + uuid4().hex[:12])
        destination.parent.mkdir(parents=True, exist_ok=True)
        stage.rename(destination)
    print('已准备本地候选发布，未安装或部署：' + str(destination))
    verify(destination)


def verify(directory):
    directory = Path(directory).resolve()
    for line in (directory / 'SHA256SUMS').read_text().splitlines():
        expected, name = line.split('  ', 1)
        if Path(name).name != name or (directory / name).is_symlink():
            raise ValueError('校验清单路径无效')
        if digest(directory / name) != expected:
            raise ValueError('发布资料校验失败：' + name)
    print('候选发布资料 SHA-256 校验通过')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('check')
    prep = sub.add_parser('prepare'); prep.add_argument('--target', required=True)
    verify_parser = sub.add_parser('verify-release'); verify_parser.add_argument('directory')
    args = parser.parse_args()
    if args.command == 'verify-release':
        verify(args.directory)
    else:
        config = check()
        if args.command == 'prepare': prepare(config, args.target)


if __name__ == '__main__':
    try: main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit('协议检查/发布准备失败：' + str(error))
