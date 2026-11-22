import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location('tray_relay', Path(__file__).resolve().parents[1]/'tools/tailscale-relay.py')
relay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(relay)


class RelayTests(unittest.TestCase):
    def test_unapproved_status_handles_null_tailnet_and_self(self):
        raw = {'BackendState': 'NeedsLogin', 'CurrentTailnet': None, 'Self': None,
               'AuthURL': 'https://login.tailscale.com/a/fixture'}
        with patch.object(relay, 'cli', return_value=Mock(returncode=0, stdout=json.dumps(raw))):
            value = relay.status()
            self.assertEqual(value['state'], 'NeedsLogin')
            self.assertIsNone(value['tailnet'])
            self.assertEqual(value['authURL'], raw['AuthURL'])

    def test_only_public_ipv4_is_accepted(self):
        for value in ['127.0.0.1', '192.168.0.1', '100.64.0.10', '::1', 'example.com']:
            with self.assertRaises(ValueError):
                relay.public_ip(value)
        self.assertEqual(relay.public_ip('1.1.1.1'), '1.1.1.1')

    def test_identity_cannot_take_host_routes_or_dns_and_relay_authenticates(self):
        units = relay.units('1.1.1.1')
        self.assertEqual(set(units), relay.UNITS)
        self.assertIn('--tun=userspace-networking', units[relay.DAEMON])
        self.assertIn('-verify-clients', units[relay.RELAY])
        self.assertIn('-a :8443', units[relay.RELAY])
        self.assertIn('-http-port -1', units[relay.RELAY])
        for value in units.values():
            self.assertIn('MemoryMax=192M', value)
            self.assertIn('CapabilityBoundingSet=\n', value)
            self.assertNotIn('restart xray', value)

    def test_activation_rejects_unapproved_wrong_tailnet_and_host_network_takeover(self):
        prefs = {'CorpDNS': False, 'RouteAll': False, 'ShieldsUp': True}
        valid = {'state': 'Running', 'tailnet': relay.EXPECTED_TAILNET}
        relay.eligible(valid, prefs)
        for state in [{'state': 'NeedsLogin'}, {'state': 'Running', 'tailnet': 'other.ts.net'}]:
            with self.assertRaises(ValueError):
                relay.eligible(state, prefs)
        for bad in [{'CorpDNS': True}, {'RouteAll': True}, {'ShieldsUp': False}, {'AdvertiseRoutes': ['0.0.0.0/0']}]:
            with self.assertRaises(ValueError):
                relay.eligible(valid, {**prefs, **bad})

    def test_policy_merge_preserves_access_and_existing_fallback_regions(self):
        policy = {'grants': [{'src': ['autogroup:member'], 'dst': ['*'], 'ip': ['*']}],
                  'derpMap': {'OmitDefaultRegions': False, 'Regions': {'900': {'RegionID': 900}}}}
        original = json.loads(json.dumps(policy))
        custom = {'Regions': {'901': {'RegionID': 901}}}
        merged = relay.merge_policy(policy, custom)
        self.assertEqual(policy, original)
        self.assertEqual(merged['grants'], original['grants'])
        self.assertFalse(merged['derpMap']['OmitDefaultRegions'])
        self.assertEqual(merged['derpMap']['Regions']['900'], original['derpMap']['Regions']['900'])
        with self.assertRaises(ValueError):
            relay.merge_policy(policy, {'Regions': {'900': {'RegionID': 999}}})

    def test_refuses_to_operate_another_service(self):
        with patch.object(relay, 'run') as run:
            for action, service in [('stop', 'xray.service'), ('restart', relay.DAEMON), ('disable', 'tailscaled.service')]:
                with self.assertRaises(ValueError):
                    relay.systemctl(action, service)
            run.assert_not_called()

    def test_policy_merge_preserves_lowercase_regions_and_custom_only_restriction(self):
        policy = {'derpMap': {'OmitDefaultRegions': True, 'regions': {'1': None}}}
        merged = relay.merge_policy(policy, {'Regions': {'901': {'RegionID': 901}}})
        self.assertTrue(merged['derpMap']['OmitDefaultRegions'])
        self.assertNotIn('Regions', merged['derpMap'])
        self.assertIsNone(merged['derpMap']['regions']['1'])
        with self.assertRaises(ValueError):
            relay.merge_policy({'derpMap': {'regions': {}, 'Regions': {}}}, {'Regions': {}})

    def test_unapproved_identity_never_starts_public_relay(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'installation.json').write_text(json.dumps({'appId': relay.APP, 'originalProxy': {'original': 1}}))
            with patch.object(relay, 'ROOT', root), patch.object(relay, 'proxy_fingerprint', return_value={'original': 1}), \
                 patch.object(relay, 'status', return_value={'state': 'NeedsLogin'}), \
                 patch.object(relay, 'cli', return_value=Mock(stdout='{}')), patch.object(relay, 'systemctl') as systemctl:
                with self.assertRaises(ValueError):
                    relay.activate()
                systemctl.assert_not_called()

    def test_rollback_stops_only_the_two_owned_services(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'installation.json').write_text(json.dumps({'appId': relay.APP}))
            with patch.object(relay, 'ROOT', root), patch.object(relay, 'proxy_fingerprint', return_value={'original': 1}), \
                 patch.object(relay, 'systemctl') as systemctl:
                result = relay.rollback()
                self.assertTrue(result['originalProxyUnchanged'])
                self.assertEqual([tuple(c.args) for c in systemctl.call_args_list],
                                 [('stop', relay.RELAY), ('disable', relay.RELAY), ('stop', relay.DAEMON), ('disable', relay.DAEMON)])


if __name__ == '__main__':
    unittest.main()
