import concurrent.futures
import importlib.util
from html.parser import HTMLParser
from pathlib import Path
import unittest
from unittest.mock import patch, MagicMock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('portal_status', ROOT / 'tools/portal_status.py')
portal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(portal)
EXAMPLE_TARGETS = portal.load_targets(ROOT / 'Config/portal.example.json')


class PortalStatusTests(unittest.TestCase):
    def test_registered_targets_match_portal_entrances(self):
        class AppLinks(HTMLParser):
            def __init__(self):
                super().__init__()
                self.apps = []

            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == 'a' and 'data-app' in attrs:
                    self.apps.append((attrs['data-app'], attrs['href']))

        links = AppLinks()
        links.feed((ROOT / 'assets/personal/portal/index.html').read_text())
        self.assertEqual(links.apps, [(target[0], target[1]) for target in EXAMPLE_TARGETS if target[0] != 'local.tray-mail'])
        self.assertEqual(len(links.apps), 4)

    def test_custom_path_probe_uses_fixed_target_and_actual_entrance_path(self):
        target = ('local.example', 'https://mac.tail.ts.net/mobile', '100.64.0.10')
        with patch.object(portal, 'TailnetConnection') as connection:
            connection.return_value.getresponse.return_value.status = 200
            self.assertEqual(portal.probe(target), {'id': 'local.example', 'state': 'online'})
            connection.assert_called_once_with('mac.tail.ts.net', 443, '100.64.0.10')
            connection.return_value.request.assert_called_once_with('HEAD', '/mobile', headers={'Connection': 'close'})
            connection.return_value.close.assert_called_once_with()

    def test_status_codes_and_head_fallback(self):
        sample = EXAMPLE_TARGETS[0]
        for code, state in [(200, 'online'), (302, 'online'), (401, 'online'),
                            (403, 'restricted'), (404, 'error'), (503, 'error')]:
            with patch.object(portal, 'response_code', return_value=code):
                self.assertEqual(portal.probe(sample)['state'], state)
        for code in (405, 501):
            with patch.object(portal, 'response_code', side_effect=[code, 200]) as request:
                self.assertEqual(portal.probe(sample)['state'], 'online')
                self.assertEqual([c.args[1] for c in request.call_args_list], ['HEAD', 'GET'])
        with patch.object(portal, 'response_code', side_effect=OSError('private diagnostics')):
            self.assertEqual(portal.probe(sample), {'id': sample[0], 'state': 'offline'})

    def test_cache_coalesces_requests_and_refreshes_after_expiry(self):
        calls = []
        clock = [100]
        monitor = portal.PortalStatus(
            check=lambda target: calls.append(target[0]) or {'id': target[0], 'state': 'online'},
            clock=lambda: clock[0],
            targets=EXAMPLE_TARGETS,
        )
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: monitor.snapshot(), range(8)))
        self.assertEqual(len(calls), len(EXAMPLE_TARGETS))
        self.assertTrue(all(result == results[0] for result in results))
        self.assertEqual(set(results[0]), {'apps', 'checkedAt', 'refreshAfter'})
        self.assertEqual(set(results[0]['apps'][0]), {'id', 'state'})
        clock[0] += 21
        monitor.snapshot()
        self.assertEqual(len(calls), 2 * len(EXAMPLE_TARGETS))

    def test_fixed_ip_uses_original_tls_hostname_and_verification(self):
        raw, wrapped = MagicMock(), MagicMock()
        with patch.object(portal.socket, 'create_connection', return_value=raw) as dial, \
             patch.object(portal.ssl, 'create_default_context') as tls:
            tls.return_value.wrap_socket.return_value = wrapped
            connection = portal.TailnetConnection('server.tail.ts.net', 8443, '100.64.0.20')
            connection.connect()
            dial.assert_called_once_with(('100.64.0.20', 8443), timeout=2.5)
            tls.return_value.wrap_socket.assert_called_once_with(raw, server_hostname='server.tail.ts.net')
            self.assertIs(connection.sock, wrapped)


if __name__ == '__main__':
    unittest.main()
