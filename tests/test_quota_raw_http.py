"""Raw provider usage tests; transports and bearer values are synthetic."""
import json
import datetime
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


class RawQuotaTests(unittest.TestCase):
    def setUp(self):
        self.payload = None
        self.status = 200
        self.response_headers = {}
        self.reads = []
        self.settings = {'quota': {'enabled': True, 'require_fresh': True}}
        self.headers = {'authorization': 'Bearer offline', 'chatgpt-account-id': 'offline-account'}
        agent = types.ModuleType('agent')
        agent.__path__ = []
        codex_headers = types.ModuleType('agent.codex_headers')
        codex_headers.codex_account_headers = lambda token: {'chatgpt-account-id': 'offline-account'}
        credentials = types.ModuleType('agent.anthropic_credentials')
        credentials._is_oauth_token = lambda token: token == 'offline'
        modules = mock.patch.dict(sys.modules, {'agent': agent, 'agent.codex_headers': codex_headers,
                                               'agent.anthropic_credentials': credentials})
        modules.start()
        self.addCleanup(modules.stop)
        module = mock.patch.dict(sys.modules, {'httpx': httpx})
        module.start()
        self.addCleanup(module.stop)
        transport = mock.patch.object(httpx.Client, 'get', self.get)
        transport.start()
        self.addCleanup(transport.stop)

    def get(self, url, headers, **kwargs):
        self.reads.append((url, headers))
        self.assertEqual(headers['Authorization'], 'Bearer offline')
        raw = self.payload if isinstance(self.payload, str) else json.dumps(self.payload)
        return httpx.Response(self.status, content=raw, headers=self.response_headers, request=httpx.Request('GET', url))

    def authorize(self, provider, model):
        return broker.authorize_subscription_send(provider, 'offline', self.settings,
                  self.headers if provider == 'openai-codex' else {'authorization': 'Bearer offline'}, model=model)

    @staticmethod
    def codex(a=2, b=3, durations=(18000, 604800)):
        return {'rate_limit': {'allowed': True, 'limit_reached': False,
                'primary_window': {'limit_window_seconds': durations[0], 'used_percent': a},
                'secondary_window': {'limit_window_seconds': durations[1], 'used_percent': b}}}

    @staticmethod
    def claude(a=2, b=3, **extra):
        return {'five_hour': {'utilization': a}, 'seven_day': {'utilization': b}, **extra}

    def test_codex_raw_validation_and_durations(self):
        for payload, allowed in [(self.codex(), True), (self.codex(durations=(604800, 18000)), True),
                                 (self.codex(95, 2, (604800, 18000)), False),
                                 (self.codex(durations=(18000, 18000)), False),
                                 ({'rate_limit': {'primary_window': {'limit_window_seconds': 604800, 'used_percent': 2}}}, False),
                                 (self.codex(False), False),
                                 (self.codex(85, 3), False),
                                 (self.codex(2, 90), False),
                                 ('{"rate_limit": NaN}', False),
                                 (json.dumps(self.codex()).replace('"used_percent": 2', '"used_percent": 99, "used_percent": 2', 1), False)]:
            with self.subTest(payload=payload):
                self.payload = payload
                if allowed:
                    self.authorize('openai-codex', 'gpt-6.1-terra')
                else:
                    with self.assertRaisesRegex(RuntimeError, 'quota'):
                        self.authorize('openai-codex', 'gpt-6.1-terra')

    def test_status_failure_and_redirect_never_authorize(self):
        self.payload = self.codex()
        for status in (302, 401, 429, 500):
            self.status = status
            with self.subTest(status=status), self.assertRaisesRegex(RuntimeError, 'quota'):
                self.authorize('openai-codex', 'gpt-6.1-terra')

    def test_supplied_deadlines_and_http_age(self):
        t = 1800000000
        iso = lambda n: datetime.datetime.fromtimestamp(n, datetime.timezone.utc).isoformat()
        with mock.patch.object(broker, 'now', return_value=t):
            for provider, model in [('openai-codex', 'gpt-test'), ('anthropic', 'claude-sonnet-4-6')]:
                for value, allowed in [(t+100, True), (t, False), (t-1, False), (None, False),
                                       ('bad', False), (True, False)]:
                    self.payload = self.codex() if provider == 'openai-codex' else self.claude()
                    window = (self.payload['rate_limit']['primary_window'] if provider == 'openai-codex'
                              else self.payload['five_hour'])
                    window['reset_at' if provider == 'openai-codex' else 'resets_at'] = (
                        iso(value) if provider == 'anthropic' and type(value) is int else value)
                    with self.subTest(provider=provider, value=value):
                        if allowed:
                            self.authorize(provider, model)
                        else:
                            with self.assertRaises(RuntimeError):
                                self.authorize(provider, model)
                self.payload = self.codex() if provider == 'openai-codex' else self.claude()
                for age, allowed in [('0', True), ('600', True), ('601', False), ('-1', False), ('bad', False)]:
                    self.response_headers = {'Age': age}
                    with self.subTest(provider=provider, age=age):
                        if allowed:
                            self.authorize(provider, model)
                        else:
                            with self.assertRaises(RuntimeError):
                                self.authorize(provider, model)
                self.response_headers = {}

    def test_all_supplied_window_resets_are_checked(self):
        t = 1800000000
        iso = lambda n: datetime.datetime.fromtimestamp(n, datetime.timezone.utc).isoformat()
        with mock.patch.object(broker, 'now', return_value=t):
            for provider, model, names in [('openai-codex', 'gpt-test', ('primary_window', 'secondary_window')),
                                           ('anthropic', 'claude-sonnet-test', ('five_hour', 'seven_day', 'seven_day_opus', 'seven_day_sonnet'))]:
                for name in names:
                    with self.subTest(provider=provider, window=name):
                        self.payload = self.codex() if provider == 'openai-codex' else self.claude()
                        if name.startswith('seven_day_'):
                            self.payload[name] = {'utilization': 2}
                        window = self.payload['rate_limit'][name] if provider == 'openai-codex' else self.payload[name]
                        field = 'reset_at' if provider == 'openai-codex' else 'resets_at'
                        window[field] = t + 10 if provider == 'openai-codex' else iso(t + 10)
                        self.authorize(provider, model)
                        window[field] = 'invalid'
                        with self.assertRaises(RuntimeError):
                            self.authorize(provider, model)

    def test_anthropic_non_oauth_credential_stops_before_read(self):
        with self.assertRaisesRegex(RuntimeError, 'quota'):
            broker.authorize_subscription_send('anthropic', 'not-oauth', self.settings,
                                               {'authorization': 'Bearer not-oauth'}, model='claude-sonnet-4-6')
        self.assertEqual(self.reads, [])

    def test_anthropic_raw_types_duplicates_and_scoped_caps(self):
        cases = [(self.claude(), 'claude-sonnet-4-6', True),
                 (self.claude('2'), 'claude-sonnet-4-6', False),
                 (self.claude(False), 'claude-sonnet-4-6', False),
                 (self.claude(1), 'claude-sonnet-4-6', False),
                 (json.dumps(self.claude()).replace('"utilization": 2', '"utilization": 99, "utilization": 2', 1), 'claude-sonnet-4-6', False),
                 (self.claude(seven_day_sonnet={'utilization': 100}), 'claude-sonnet-4-6', False),
                 (self.claude(seven_day_opus={'utilization': 100}), 'claude-opus-4-6', False),
                 (self.claude(seven_day_opus={'utilization': 100}), 'claude-sonnet-4-6', True),
                 (self.claude(seven_day_sonnet={'utilization': 100}), 'claude-opus-sonnet-4', False),
                 (self.claude(seven_day_sonnet={'utilization': 100}), 'claude-unknown', False),
                 (self.claude(seven_day_sonnet={'utilization': 2}), 'claude-sonnet-4-6', True),
                 ({'five_hour': {'utilization': 2}}, 'claude-sonnet-4-6', False)]
        for payload, model, allowed in cases:
            with self.subTest(payload=payload, model=model):
                self.payload = payload
                if allowed:
                    self.authorize('anthropic', model)
                else:
                    with self.assertRaisesRegex(RuntimeError, 'quota'):
                        self.authorize('anthropic', model)

    def test_cached_high_never_silently_routes(self):
        conn = sqlite3.connect(':memory:', isolation_level=None)
        conn.row_factory = sqlite3.Row
        db.init(conn)
        self.addCleanup(conn.close)
        for provider, value in [('openai-codex', .99), ('anthropic', .02)]:
            conn.execute('INSERT INTO quota(id,ts,util_5h,util_7d,source) VALUES (?,?,?,?,?)',
                         (broker.QUOTA_ROW[provider], broker.now(), value, .02, 'synthetic'))
        project = {'id': 'offline', 'roles': {'dev': {'model': 'gpt-6.1-terra', 'fallback_model': 'claude-sonnet-4-6'}}}
        with self.assertRaises(common.ProjectError):
            common.role_model(project, 'dev', lambda p: broker.quota_selection_reason(conn, self.settings, p))
        self.settings['review'] = {'for_anthropic': ['gpt-6.1-terra', 'claude-sonnet-4-6']}
        with mock.patch.object(broker, 'model_allowed', return_value=True):
            selected, skipped = broker.pick_reviewer(conn, self.settings, project, {'harness': 'claude', 'model': 'claude-sonnet-4-6'})
        self.assertIsNone(selected)
        self.assertEqual(len(skipped), 1)
