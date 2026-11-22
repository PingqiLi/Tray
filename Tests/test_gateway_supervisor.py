import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('gateway', ROOT / 'tools/gateway-supervisor.py')
gateway = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gateway)


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.control, self.state = self.root / 'control', self.root / 'state'
        self.control.mkdir()
        self.slots, self.desired = {}, {}
        for i, name in enumerate(['app', 'peer', 'portal']):
            root = self.root / name
            release = root / 'releases/one'
            release.mkdir(parents=True)
            (release / 'web').mkdir()
            (release / 'personal-access.py').write_text('print("fixture")')
            config = root / 'configs/one.json'
            config.parent.mkdir()
            config.write_text(json.dumps({'kind': 'static', 'port': 18000 + i, 'root': str(release / 'web')}))
            self.slots[name] = {'root': str(root), 'uid': 8100 + i, 'port': 18000 + i, 'kind': 'static'}
            self.desired[name] = {'generation': 'one', 'release': str(release), 'config': str(config)}
            gateway.atomic(self.control / (name + '.json'), self.desired[name])
        self.supervisor = gateway.Supervisor({'slots': self.slots}, self.control, self.state)
        self.events = []
        def launch(name, desired):
            self.events.append(('launch', name))
            self.supervisor.workers[name] = dict(desired, pid=1000 + list(self.slots).index(name), running=True)
        def stop(name):
            if name in self.supervisor.workers:
                self.events.append(('stop', name))
                self.supervisor.workers.pop(name)
        self.supervisor.launch, self.supervisor.stop = launch, stop
        self.wait = patch.object(gateway.os, 'waitpid', return_value=(0, 0))
        self.wait.start()
        self.addCleanup(self.wait.stop)
        group = patch.object(gateway.os, 'setegid')
        group.start(); self.addCleanup(group.stop)
        self.supervisor.tick()
        self.events.clear()

    def test_app_generation_change_keeps_peer_and_portal_worker_identity(self):
        before = dict(self.supervisor.workers)
        changed = dict(self.desired['app'], generation='two')
        gateway.atomic(self.control / 'app.json', changed)
        self.supervisor.tick()
        self.assertEqual(self.events, [('stop', 'app'), ('launch', 'app')])
        for name in ['peer', 'portal']:
            self.assertIs(self.supervisor.workers[name], before[name])

    def test_corrupt_or_wrong_port_config_preserves_existing_workers(self):
        before = dict(self.supervisor.workers)
        (self.control / 'app.json').write_text('{bad')
        self.supervisor.tick()
        self.assertEqual(self.events, [])
        gateway.atomic(self.control / 'app.json', dict(self.desired['app'], config=self.desired['peer']['config']))
        self.supervisor.tick()
        self.assertEqual(self.events, [])
        self.assertEqual(self.supervisor.workers, before)

    def test_release_config_and_static_roots_cannot_point_to_peer(self):
        for key in ['release', 'config']:
            value = dict(self.desired['app'])
            value[key] = self.desired['peer'][key]
            with self.assertRaises(ValueError): gateway.validate_slot(self.slots['app'], value)
        config = Path(self.desired['app']['config'])
        value = json.loads(config.read_text())
        value['root'] = str(Path(self.desired['peer']['release']) / 'web')
        config.write_text(json.dumps(value))
        with self.assertRaises(ValueError): gateway.validate_slot(self.slots['app'], self.desired['app'])

    def test_desired_state_cannot_add_command_or_change_user(self):
        for key, value in [('command', ['kill', '-1']), ('uid', 0)]:
            with self.assertRaises(ValueError):
                gateway.validate_slot(self.slots['app'], dict(self.desired['app'], **{key: value}))

    def test_distinct_workers_require_distinct_security_identities(self):
        self.slots['peer']['uid'] = self.slots['app']['uid']
        with self.assertRaises(ValueError): gateway.Supervisor({'slots': self.slots}, self.control, self.state)

    def test_app_crash_does_not_stop_or_restart_healthy_peers(self):
        pid = self.supervisor.workers['app']['pid']
        gateway.os.waitpid.side_effect = lambda current, _: (pid, 1) if current == pid else (0, 0)
        self.supervisor.tick()
        self.assertEqual(self.events, [])
        self.assertIn('peer', self.supervisor.workers)
        self.assertIn('portal', self.supervisor.workers)
        self.assertNotIn('app', self.supervisor.workers)


if __name__ == '__main__': unittest.main()
