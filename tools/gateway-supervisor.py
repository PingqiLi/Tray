#!/usr/bin/env python3
"""Stable host infrastructure: one container, independent app workers.

Only root-owned desired-state files control workers. Workers run with distinct
UID/GIDs, read-only app roots and individual address-space/process limits.
Publishing an app changes exactly one desired-state file, never this supervisor.
"""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import resource
import runpy
import signal
import sys
import time


def atomic(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, sort_keys=True) + '\n')
    temp.chmod(0o600)
    temp.replace(path)


def validate_slot(slot, desired):
    if set(desired) != {'generation', 'release', 'config'}:
        raise ValueError('Only an app release/config/generation may change')
    if not isinstance(desired['generation'], str) or not desired['generation'].isalnum():
        raise ValueError('Invalid generation')
    root = Path(slot['root']).resolve()
    release, config = Path(desired['release']), Path(desired['config'])
    if (release.is_symlink() or config.is_symlink()
            or not release.resolve().is_relative_to(root / 'releases')
            or not config.resolve().is_relative_to(root / 'configs')
            or not release.is_dir() or not config.is_file()):
        raise ValueError('Release/config must belong to this app')
    if config.stat().st_size > 65536:
        raise ValueError('Oversized config')
    data = json.loads(config.read_text())
    if data.get('port') != slot['port'] or data.get('kind') != slot['kind']:
        raise ValueError('App listener identity changed')
    entry = release / 'personal-access.py'
    if not entry.is_file() or entry.is_symlink():
        raise ValueError('Missing app-owned entrypoint')
    for key in ['root', 'assets']:
        if data.get(key) and not Path(data[key]).resolve().is_relative_to(release.resolve()):
            raise ValueError('Static assets escaped this app release')
    return desired


class Supervisor:
    def __init__(self, registry, control, state):
        self.slots = registry['slots']
        self.control, self.state = Path(control), Path(state)
        self.workers = {}
        self.failures = {}
        self.stopping = False
        uids, ports, roots = set(), set(), []
        for app_id, slot in self.slots.items():
            uid, port = slot['uid'], slot['port']
            root = Path(slot['root']).resolve()
            if (uid < 1000 or uid in uids or port in ports or not root.is_absolute()
                    or any(root == r or root.is_relative_to(r) or r.is_relative_to(root) for r in roots)):
                raise ValueError('App isolation identity collision')
            uids.add(uid); ports.add(port); roots.append(root)
        self.state.mkdir(mode=0o700, parents=True, exist_ok=True)

    def status(self, app_id, value):
        atomic(self.state / (app_id + '.json'), value)

    def stop(self, app_id):
        worker = self.workers.pop(app_id, None)
        if not worker:
            return
        pid = worker['pid']
        try:
            os.killpg(pid, signal.SIGTERM)
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                if os.waitpid(pid, os.WNOHANG)[0]:
                    return
                time.sleep(.05)
            os.killpg(pid, signal.SIGKILL)
            os.waitpid(pid, 0)
        except (ProcessLookupError, ChildProcessError):
            pass

    def launch(self, app_id, desired):
        slot = self.slots[app_id]
        command_name = 'tg-' + hashlib.sha256(app_id.encode()).hexdigest()[:10]
        log = self.state / (app_id + '.log')
        # Keep recovery logs bounded without sharing another app's descriptor.
        if log.exists() and log.stat().st_size > 2 * 1024 * 1024:
            log.replace(log.with_suffix('.previous.log'))
        output = os.open(log, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        pid = os.fork()
        if pid == 0:
            try:
                os.setsid()
                signal.signal(signal.SIGTERM, signal.SIG_DFL)
                signal.signal(signal.SIGINT, signal.SIG_DFL)
                os.dup2(output, 1); os.dup2(output, 2)
                os.close(output)
                os.setgroups([])
                os.setgid(slot['uid']); os.setuid(slot['uid'])
                resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
                resource.setrlimit(resource.RLIMIT_AS, (256 * 1024**2, 256 * 1024**2))
                resource.setrlimit(resource.RLIMIT_NPROC, (64, 64))
                resource.setrlimit(resource.RLIMIT_NOFILE, (512, 512))
                libc = ctypes.CDLL(None)
                libc.prctl(15, command_name.encode(), 0, 0, 0)
                libc.prctl(38, 1, 0, 0, 0)  # PR_SET_NO_NEW_PRIVS
                release = desired['release']
                os.chdir(release)
                sys.dont_write_bytecode = True
                sys.path.insert(0, release)
                sys.argv = [release + '/personal-access.py', 'run', '--config', desired['config']]
                runpy.run_path(sys.argv[0], run_name='__main__')
            except BaseException as error:
                print(type(error).__name__, str(error)[:500], file=sys.stderr, flush=True)
            finally:
                os._exit(1)
        os.close(output)
        worker = dict(desired, pid=pid, name=command_name, running=True, uid=slot['uid'])
        self.workers[app_id] = worker
        self.status(app_id, worker)

    def tick(self):
        for app_id, slot in self.slots.items():
            path = self.control / (app_id + '.json')
            if not path.is_file():
                continue
            try:
                if path.is_symlink() or path.stat().st_size > 8192:
                    raise ValueError('Invalid control file')
                value = json.loads(path.read_text())
                # Root deliberately has no DAC override capability. Read one app
                # using that app's group, then restore before supervising peers.
                group = os.getegid()
                try:
                    os.setegid(slot['uid'])
                    desired = validate_slot(slot, value)
                finally:
                    os.setegid(group)
            except (OSError, ValueError, KeyError):
                # A bad app publication cannot stop its current or peer worker.
                continue
            current = self.workers.get(app_id)
            if current:
                try:
                    dead = os.waitpid(current['pid'], os.WNOHANG)[0] != 0
                except ChildProcessError:
                    dead = True
                if dead:
                    self.workers.pop(app_id)
                    self.status(app_id, dict(current, running=False))
                    self.failures[app_id] = time.monotonic() + 2
                    current = None
            if current and current['generation'] == desired['generation']:
                continue
            if not current and time.monotonic() < self.failures.get(app_id, 0):
                continue
            self.stop(app_id)
            self.launch(app_id, desired)

    def run(self):
        def halt(*_): self.stopping = True
        signal.signal(signal.SIGTERM, halt)
        signal.signal(signal.SIGINT, halt)
        try:
            while not self.stopping:
                self.tick()
                time.sleep(.2)
        finally:
            for app_id in list(self.workers): self.stop(app_id)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--registry', required=True)
    parser.add_argument('--control', required=True)
    parser.add_argument('--state', required=True)
    args = parser.parse_args()
    Supervisor(json.loads(Path(args.registry).read_text()), args.control, args.state).run()
