"""Offline regression tests: every subscription POST gets a new bearer-bound check."""
import datetime
import hashlib
import io
import json
import sqlite3
import sys
import types
import unittest
from unittest import mock

try:
    import httpx
except ImportError:
    import quota_http_stub as httpx
from proctor import broker, common, db


class TransportQuotaTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:', isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        db.init(self.conn)
        self.addCleanup(self.conn.close)
        self.settings = {'quota': {'enabled': True, 'require_fresh': True}}
        self.readings = []
        self.checked = []
        self.posts = []
        self.responses = []
        agent = types.ModuleType('agent')
        agent.__path__ = []
        headers = types.ModuleType('agent.codex_headers')
        headers.codex_account_headers = lambda token: {'chatgpt-account-id': 'account-' + token}
        credentials = types.ModuleType('agent.anthropic_credentials')
        credentials._is_oauth_token = lambda token: token in ('a', 'b')
        self.mods = mock.patch.dict(sys.modules, {'agent': agent, 'agent.codex_headers': headers,
                                                 'agent.anthropic_credentials': credentials, 'httpx': httpx})
        self.mods.start()
        self.addCleanup(self.mods.stop)
        self.stack = [mock.patch.object(httpx.Client, 'get', self.fetch),
                      mock.patch.object(broker, 'load_settings', return_value=self.settings),
                      mock.patch.object(broker.http.client, 'HTTPSConnection', side_effect=self.connection),
                      mock.patch.object(broker.ssl, 'create_default_context', return_value=None)]
        for p in self.stack:
            p.start()
            self.addCleanup(p.stop)
        self.auth = mock.Mock()
        self.auth.token.side_effect = lambda force=False: 'b' if force else 'a'
        self.auth.headers.side_effect = lambda token: {'authorization': 'Bearer ' + token, 'chatgpt-account-id': 'account-' + token}
        for name in ('UP', 'CODEX'):
            p = mock.patch.object(broker, name, self.auth)
            p.start()
            self.addCleanup(p.stop)

    def fetch(self, url, headers, **kwargs):
        provider = 'openai-codex' if 'chatgpt.com' in url else 'anthropic'
        api_key = headers['Authorization'].removeprefix('Bearer ')
        self.checked.append((provider, api_key, True))
        reading = self.readings.pop(0)
        if provider == 'openai-codex':
            raw = {'rate_limit': {'allowed': True,
                   'primary_window': {'limit_window_seconds': 18000, 'used_percent': reading[0]}}}
            if len(reading) > 1:
                raw['rate_limit']['secondary_window'] = {'limit_window_seconds': 604800, 'used_percent': reading[1]}
        else:
            raw = {'five_hour': {'utilization': reading[0]}}
            if len(reading) > 1:
                raw['seven_day'] = {'utilization': reading[1]}
        return httpx.Response(200, content=json.dumps(raw), request=httpx.Request('GET', url))

    def connection(self, *args, **kwargs):
        outer = self
        class Connection:
            def request(self, method, path, body, headers):
                outer.posts.append((path, headers['authorization']))
            def getresponse(self):
                status = outer.responses.pop(0)
                data = (b'{"content": [], "usage": {}}' if status == 200 else b'')
                return mock.Mock(status=status, read=mock.Mock(side_effect=[data, b'']),
                                 getheaders=lambda: [], getheader=lambda *a: 'application/json')
            def close(self):
                pass
        return Connection()

    def gateway(self, provider, count=False):
        gw = broker.Gateway.__new__(broker.Gateway)
        gw.headers = {'content-type': 'application/json'}
        gw.path = '/v1/messages/count_tokens' if count else '/v1/messages'
        gw._block = mock.Mock()
        gw.send_response = mock.Mock()
        gw.send_header = mock.Mock()
        gw.end_headers = mock.Mock()
        gw._chunk = mock.Mock()
        gw._record = mock.Mock()
        gw.wfile = io.BytesIO()
        job, tok = {'id': 'j'}, {'attempt_id': 'a'}
        if provider == 'anthropic':
            gw._forward(self.conn, job, tok, b'{}', 'claude-fixture', {}, 0, None, counted=not count)
        else:
            gw._forward_codex(self.conn, job, tok, b'{}', 'gpt-fixture', {}, 0, None)
        return gw

    def review(self, provider):
        return broker.call_model('claude-fixture' if provider == 'anthropic' else 'gpt-fixture', 's', 'u', 100)

    def test_low_complete_all_paths_and_bearer_binding(self):
        for provider, kind in [('anthropic', 'gateway'), ('anthropic', 'count'), ('anthropic', 'review'),
                               ('openai-codex', 'gateway'), ('openai-codex', 'review')]:
            with self.subTest(provider=provider, kind=kind):
                self.readings, self.responses, self.checked, self.posts = [[2, 3]], [200], [], []
                if kind == 'review':
                    self.review(provider)
                else:
                    self.gateway(provider, kind == 'count')
                self.assertEqual(self.checked, [(provider, 'a', True)])
                self.assertEqual(len(self.posts), 1)
                self.assertEqual(self.posts[0][1], 'Bearer a')

    def test_incomplete_blocks_even_with_cached_low(self):
        for provider, kind in [('anthropic', 'gateway'), ('anthropic', 'count'), ('anthropic', 'review'),
                               ('openai-codex', 'gateway'), ('openai-codex', 'review')]:
            with self.subTest(provider=provider, kind=kind):
                broker.record_quota(self.conn, [('anthropic-ratelimit-unified-5h-utilization', '.01'),
                                    ('anthropic-ratelimit-unified-7d-utilization', '.01')])
                broker.record_quota(self.conn, [('x-codex-primary-window-minutes', '300'),
                                    ('x-codex-secondary-window-minutes', '10080'),
                                    ('x-codex-primary-used-percent', '1'),
                                    ('x-codex-secondary-used-percent', '1')], provider='openai-codex')
                self.readings, self.responses, self.checked, self.posts = [[2]], [], [], []
                if kind == 'review':
                    with self.assertRaisesRegex(RuntimeError, 'quota'):
                        self.review(provider)
                else:
                    gw = self.gateway(provider, kind == 'count')
                    self.assertEqual(gw._block.call_args.args[3], 'quota')
                self.assertEqual(self.posts, [])

    def test_401_retry_fetches_rotated_bearer_and_blocks(self):
        for provider, kind in [('anthropic', 'gateway'), ('anthropic', 'count'), ('anthropic', 'review'),
                               ('openai-codex', 'gateway'), ('openai-codex', 'review')]:
            with self.subTest(provider=provider, kind=kind):
                self.readings, self.responses, self.checked, self.posts = [[2, 3], [99, 2]], [401], [], []
                if kind == 'review':
                    with self.assertRaisesRegex(RuntimeError, 'quota'):
                        self.review(provider)
                else:
                    gw = self.gateway(provider, kind == 'count')
                    self.assertEqual(gw._block.call_args.args[3], 'quota')
                self.assertEqual(self.checked, [(provider, 'a', True), (provider, 'b', True)])
                self.assertEqual(len(self.posts), 1)
                self.assertEqual(self.posts[0][1], 'Bearer a')

    def test_401_retry_permits_only_a_new_complete_low_reading(self):
        for provider in ('anthropic', 'openai-codex'):
            with self.subTest(provider=provider):
                self.readings, self.responses, self.checked, self.posts = [[2, 3], [3, 4]], [401, 200], [], []
                self.gateway(provider)
                self.assertEqual(self.checked, [(provider, 'a', True), (provider, 'b', True)])
                self.assertEqual([p[1] for p in self.posts], ['Bearer a', 'Bearer b'])

    def test_401_rotated_credential_rejects_expired_or_cached_usage(self):
        t = 1800000000
        for provider, kind in [('anthropic', 'gateway'), ('anthropic', 'count'), ('anthropic', 'review'),
                               ('openai-codex', 'gateway'), ('openai-codex', 'review')]:
            for fault in ('expired', 'cached', 'fresh'):
                with self.subTest(provider=provider, kind=kind, fault=fault):
                    self.readings, self.responses, self.checked, self.posts = [[2, 3], [2, 3]], [401, 200], [], []
                    def fetch(client, url, headers, **kwargs):
                        response = self.fetch(url, headers, **kwargs)
                        payload = json.loads(response.content)
                        age = '0'
                        if headers['Authorization'] == 'Bearer b':
                            if fault == 'cached':
                                age = '601'
                            if fault == 'expired':
                                if provider == 'openai-codex':
                                    payload['rate_limit']['secondary_window']['reset_at'] = t - 1
                                else:
                                    payload['seven_day']['resets_at'] = datetime.datetime.fromtimestamp(t-1, datetime.timezone.utc).isoformat()
                        return httpx.Response(200, content=json.dumps(payload), headers={'Age': age}, request=httpx.Request('GET', url))
                    with mock.patch.object(broker, 'now', return_value=t), mock.patch.object(httpx.Client, 'get', fetch):
                        if kind == 'review':
                            if fault == 'fresh':
                                self.review(provider)
                            else:
                                with self.assertRaisesRegex(RuntimeError, 'quota'):
                                    self.review(provider)
                        else:
                            gw = self.gateway(provider, kind == 'count')
                            if fault != 'fresh':
                                self.assertEqual(gw._block.call_args.args[3], 'quota')
                    self.assertEqual(self.checked, [(provider, 'a', True), (provider, 'b', True)])
                    self.assertEqual([p[1] for p in self.posts], ['Bearer a', 'Bearer b'] if fault == 'fresh' else ['Bearer a'])

    def test_account_mismatch_and_unverified_duration_hold(self):
        self.readings = [[2, 3]]
        with self.assertRaisesRegex(RuntimeError, 'quota'):
            broker.authorize_subscription_send('openai-codex', 'a', self.settings, {'authorization': 'Bearer a', 'chatgpt-account-id': 'other'})
        self.assertEqual(self.checked, [])
        def bad(url, headers, **kwargs):
            raw = {'rate_limit': {'primary_window': {'used_percent': 2},
                   'secondary_window': {'limit_window_seconds': 604800, 'used_percent': 3}}}
            return httpx.Response(200, json=raw, request=httpx.Request('GET', url))
        with mock.patch.object(httpx.Client, 'get', bad):
            with self.assertRaisesRegex(RuntimeError, 'quota'):
                broker.authorize_subscription_send('openai-codex', 'a', self.settings, {'authorization': 'Bearer a', 'chatgpt-account-id': 'account-a'})

    def test_unknown_is_not_a_role_or_reviewer_fallback_signal(self):
        self.conn.execute('INSERT INTO quota(id,ts,util_5h,util_7d,source) VALUES (2,?,?,?,?)', (broker.now(), None, .02, 'synthetic'))
        self.conn.execute('INSERT INTO quota(id,ts,util_5h,util_7d,source) VALUES (1,?,?,?,?)', (broker.now(), .02, .02, 'synthetic'))
        project = {'id': 'example', 'roles': {'dev': {'model': 'gpt-fixture', 'fallback_model': 'claude-fixture'}}}
        with self.assertRaises(common.ProjectError):
            common.role_model(project, 'dev', lambda p: broker.quota_selection_reason(self.conn, self.settings, p))
        with self.assertRaises(common.ProjectError):
            common.role_model(project, 'dev', lambda p: broker.quota_block_reason(self.conn, self.settings, p))
        self.settings['review'] = {'for_anthropic': ['gpt-fixture', 'claude-fixture']}
        with mock.patch.object(broker, 'model_allowed', return_value=True), mock.patch.object(broker, 'handle_quota', side_effect=RuntimeError('offline')):
            selected, skipped = broker.pick_reviewer(self.conn, self.settings, project, {'harness': 'claude', 'model': 'claude-fixture'})
        self.assertIsNone(selected)
        self.assertEqual(len(skipped), 1)


if __name__ == '__main__':
    unittest.main()
