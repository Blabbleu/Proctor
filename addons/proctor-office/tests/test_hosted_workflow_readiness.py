import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOURCE))
from proctor import db
from proctor.supervisor import Supervisor

spec = importlib.util.spec_from_file_location('hosted_workflows', Path(__file__).with_name('hosted_workflows.py'))
hosted = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hosted)


class StartupRace(unittest.TestCase):
    def test_recovery_marker_is_emitted_after_recover_returns(self):
        fake = Supervisor.__new__(Supervisor)
        def recover():
            import logging
            logging.getLogger('proctor-supervisor').info('recovery sentinel')
        fake.recover = recover
        with patch('proctor.supervisor.STOP', True), self.assertLogs('proctor-supervisor', level='INFO') as logs:
            fake.run()
        self.assertEqual(logs.output[:2], ['INFO:proctor-supervisor:recovery sentinel',
                                          'INFO:proctor-supervisor:startup recovery complete'])

    def test_journal_readiness_is_scoped_to_service_invocation_and_pid(self):
        with tempfile.TemporaryDirectory() as d:
            ledger = Path(d)/'ledger.db'
            conn = db.connect(ledger)
            try:
                db.init(conn)
                responses = [SimpleNamespace(stdout='unrelated log\n'),
                             SimpleNamespace(stdout='2026-01-01 INFO startup recovery complete\n')]
                with patch.object(hosted, 'cmd', side_effect=responses) as command, \
                     patch.object(hosted.time, 'sleep'):
                    hosted.wait_for_supervisor_ready(ledger, 123, invocation='a'*32)
                self.assertEqual(command.call_count, 2)
                self.assertIn('_PID=123', command.call_args.args)
                self.assertIn('_SYSTEMD_UNIT=proctor-supervisor.service', command.call_args.args)
                self.assertIn('_SYSTEMD_INVOCATION_ID='+'a'*32, command.call_args.args)
                with self.assertRaisesRegex(RuntimeError, 'invocation ID'):
                    hosted.wait_for_supervisor_ready(ledger, 123, invocation='')
            finally:
                conn.close()

    def test_recovery_write_precedes_snapshot_and_cli_is_read_only(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            etc, state = root/'etc', root/'state'
            shutil.copytree(SOURCE/'config', etc)
            cfg = etc/'projects/example/project.toml'
            cfg.write_text(cfg.read_text() + '\n[roles.backend]\nbrief="orchestrator.md"\npaths=["src/*"]\n')
            (state/'db').mkdir(parents=True)
            ledger = state/'db/proctor.db'
            conn = db.connect(ledger)
            definition = SOURCE/'tests/fixtures/workflow-diamond.json'
            env = {'HOME': str(root), 'TMPDIR': str(root), 'PROCTOR_ETC': str(etc),
                   'PROCTOR_STATE': str(state), 'PATH': '/usr/bin:/bin', 'LC_ALL': 'C.UTF-8'}
            script = f"import sys; sys.path.insert(0, {str(SOURCE)!r}); from proctor.cli import main; main()"
            def snapshot():
                return tuple(p.read_bytes() for p in (ledger, Path(str(ledger)+'-wal')))
            def inspect():
                with definition.open('rb') as f:
                    p = subprocess.run(['/usr/bin/python3', '-I', '-c', script, '--json', 'workflow', 'status',
                                        f'/proc/self/fd/{f.fileno()}'], cwd='/', env=env,
                                       pass_fds=(f.fileno(),), capture_output=True, timeout=10)
                self.assertEqual(p.returncode, 0, p.stderr.decode())
                result = json.loads(p.stdout)
                self.assertEqual([(n['id'], n['eligibility']) for n in result['nodes']],
                                 [('foundation', 'eligible'), ('left', 'blocked'),
                                  ('right', 'blocked'), ('join', 'blocked')])
            db.init(conn)
            journal_ready = threading.Event()
            returned = threading.Event()
            failure = []
            def wait():
                try:
                    hosted.wait_for_supervisor_ready(ledger, os.getpid(), lambda pid: journal_ready.is_set())
                except BaseException as exc:
                    failure.append(exc)
                finally:
                    returned.set()
            thread = threading.Thread(target=wait)
            thread.start()
            try:
                early = returned.wait(.5)
                initial = snapshot()
                inspect()
                self.assertEqual(snapshot(), initial, 'CLI altered ledger before recovery')
                fake = Supervisor.__new__(Supervisor)
                fake.conn = conn
                fake.startup_inventory = lambda known: None
                fake.recover()
                after_recovery = snapshot()
                self.assertEqual(after_recovery[0], initial[0])
                self.assertNotEqual(after_recovery[1], initial[1], 'expected recovery event in WAL')
                self.assertEqual(conn.execute('select kind, msg from events').fetchone()[:],
                                 ('recover', 'startup hold: Docker inventory unavailable'))
                journal_ready.set()
                self.assertTrue(returned.wait(5), 'readiness did not complete')
                self.assertFalse(failure, failure)
                inspect()
                self.assertEqual(snapshot(), after_recovery, 'CLI altered ledger after recovery')
                self.assertFalse(early, 'readiness returned before supervisor recovery wrote its event')
            finally:
                journal_ready.set()
                thread.join(timeout=10)
                conn.close()


class HostedStorageProbe(unittest.TestCase):
    def test_disposable_settings_define_explicit_minimum(self):
        import tomllib
        with tempfile.TemporaryDirectory() as d:
            settings = Path(d)/'settings.toml'
            settings.write_bytes((SOURCE/'config/settings.toml').read_bytes())
            self.assertTrue(hasattr(hosted, 'set_disposable_storage_minimum'), 'hosted fixture must specify an inspectable minimum')
            hosted.set_disposable_storage_minimum(settings)
            self.assertEqual(tomllib.loads(settings.read_text())['runner']['min_free_disk_gb'], 10)

    def setUp(self):
        from fastapi.testclient import TestClient
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.state = Path(self.tmp)
        self.ledger = self.state/'db'/'proctor.db'
        self.ledger.parent.mkdir()
        self.ledger.touch()
        self.settings = self.state/'settings.toml'
        self.settings.write_text('[runner]\nmin_free_disk_gb=3\n')
        self.token = 'private-test-only-token'
        self.enterContext(patch.dict(os.environ, {'WORKFLOWS_CHECKOUT':str(SOURCE), 'WORKFLOWS_STORAGE_TEST_TOKEN':self.token}))
        self.app = hosted.create_app()
        self.client = self.enterContext(TestClient(self.app))
        self.assertTrue(hasattr(self.app.state, 'office_api'), 'hosted fixture must expose its Office API for in-process verification')
        self.api = self.app.state.office_api
        self.inst = {'key':'fresh-key','status':'running','unit':'proctor-supervisor.service'}
        self.layout = (self.state, '/fake', 'fake')
        self.enterContext(patch.object(self.api, 'pinned', side_effect=self.pinned))
        self.enterContext(patch.object(self.api, 'installation', return_value=self.layout))
        self.enterContext(patch.object(self.api, 'trusted_workflow_stat', return_value=True))
        self.enterContext(patch.object(self.api, 'storage_runtime', return_value=True))

    def pinned(self, key):
        from fastapi import HTTPException
        if key != self.inst['key']:
            raise HTTPException(409, 'stale')
        return self.ledger, self.inst

    def request(self, key, token=None, extra_headers=None):
        headers = dict(extra_headers or {})
        if token is not None:
            headers['X-Workflow-Storage-Test-Token'] = token
        return self.client.get('/storage', params={'instance':key}, headers=headers)

    def test_scoped_test_session_and_probe(self):
        response = self.request('fresh-key', extra_headers={'X-User-Id':'spoof','X-Auth-Provider':'spoof','Authorization':'Bearer spoof'})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertEqual(self.request('fresh-key','wrong').status_code, 401)
        with patch.object(self.api, 'storage') as route:  # route registration keeps original callable
            hosted.probe_storage(self.request, self.token, self.inst['key'], self.state, self.ledger, self.settings)
            route.assert_not_called()
        # The test token does not inject a session onto unrelated routes.
        from fastapi import Request
        @self.app.get('/session-scope-check')
        def scope_check(request: Request):
            return {'session': hasattr(request.state, 'session')}
        self.assertFalse(self.client.get('/session-scope-check', headers={'X-Workflow-Storage-Test-Token':self.token}).json()['session'])

    def test_probe_rejects_bad_http_envelopes(self):
        cases = ('anonymous', 'bad-token', 'wrong-key', 'no-store')
        for case in cases:
            with self.subTest(case=case):
                def request(key, token=None, extra_headers=None):
                    response = self.request(key, token, extra_headers)
                    selected = ((case == 'anonymous' and token is None) or
                                (case == 'bad-token' and token == self.token+'-wrong') or
                                (case == 'wrong-key' and key.endswith('-wrong')) or
                                (case == 'no-store' and token == self.token and key == self.inst['key']))
                    if not selected:
                        return response
                    headers = dict(response.headers)
                    if case == 'no-store': headers['cache-control'] = 'public'
                    return SimpleNamespace(status_code=200, headers=headers, json=response.json)
                with self.assertRaises(AssertionError):
                    hosted.probe_storage(request, self.token, self.inst['key'], self.state, self.ledger, self.settings)

    def test_probe_rejects_settings_or_ledger_replacement_during_read(self):
        for replacement in ('settings', 'ledger'):
            with self.subTest(replacement=replacement):
                original = self.settings.read_text()
                def request(key, token=None, extra_headers=None):
                    response = self.request(key, token, extra_headers)
                    if token == self.token and key == self.inst['key']:
                        if replacement == 'settings':
                            self.settings.write_text(original+'\n# changed\n')
                        else:
                            new = self.ledger.with_suffix('.new')
                            new.touch(); new.replace(self.ledger)
                    return response
                with self.assertRaises(AssertionError):
                    hosted.probe_storage(request, self.token, self.inst['key'], self.state, self.ledger, self.settings)
                self.settings.write_text(original)

    def test_probe_rejects_false_successes(self):
        mutations = (
            lambda body: body.update(instance='stale'),
            lambda body: body.update(observed_at=0),
            lambda body: body.update(observed_at=2**62),
            lambda body: body.update(available_bytes=None),
            lambda body: body.update(available_bytes=-1),
            lambda body: body.update(available_bytes=2**62),
            lambda body: body.update(threshold_bytes=0),
            lambda body: body.update(reserved_bytes=0),
            lambda body: body.update(preview_eligible_bytes=0),
            lambda body: body.update(last_recovered_bytes=0),
            lambda body: body.update(status='unknown'),
            lambda body: body.update(threshold_bytes=float(body['threshold_bytes'])),
            lambda body: body.update(observed_at=True),
            lambda body: body.update(reason='/private/state/secret'),
            lambda body: body.update(private_path='/private/state/secret'),
            lambda body: body.pop('reason'),
        )
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                def request(key, token=None, extra_headers=None):
                    response = self.request(key, token, extra_headers)
                    if token == self.token and key == self.inst['key']:
                        body = response.json(); mutate(body)
                        return SimpleNamespace(status_code=response.status_code, headers=response.headers, json=lambda: body)
                    return response
                with self.assertRaises(AssertionError):
                    hosted.probe_storage(request, self.token, self.inst['key'], self.state, self.ledger, self.settings)


class StorageTransport(unittest.TestCase):
    def exchange(self, code=200, body=b'{}', location=None, origin='http://127.0.0.1:18764'):
        import io
        import socket
        import urllib.request
        from email.message import Message
        from urllib.response import addinfourl
        calls = []
        def fake_http_open(handler, request):
            calls.append((request.full_url, request.host, request.get_header('X-workflow-storage-test-token'), request.timeout))
            headers = Message()
            if location:
                headers['Location'] = location
            response = addinfourl(io.BytesIO(body), headers, request.full_url, code)
            response.msg = 'synthetic'
            return response
        self.assertTrue(callable(getattr(hosted, 'storage_http_request', None)), 'safe storage transport required')
        # A fake handler and a socket tripwire keep even regressions strictly offline.
        with patch.dict(os.environ, {'http_proxy':'http://proxy.invalid:8888', 'no_proxy':''}), \
             patch.object(urllib.request.HTTPHandler, 'http_open', fake_http_open), \
             patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden')):
            result = hosted.storage_http_request(origin, 'instance-key', 'capability')
        return calls, result

    def test_direct_bounded_request_ignores_proxy(self):
        calls, response = self.exchange(body=b'{"ok":true}')
        self.assertEqual(calls, [('http://127.0.0.1:18764/storage?instance=instance-key',
                                  '127.0.0.1:18764', 'capability', 5)])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'ok': True})

    def test_redirects_never_forward_capability(self):
        for target in ('http://127.0.0.1:18764/other', 'http://remote.invalid/steal'):
            with self.subTest(target=target):
                calls, response = self.exchange(code=302, location=target)
                self.assertEqual(len(calls), 1)
                self.assertEqual(response.status_code, 302)

    def test_response_size_is_bounded(self):
        with self.assertRaisesRegex(ValueError, 'too large'):
            self.exchange(body=b'x' * 65537)

    def test_slow_trickle_cannot_extend_total_request_deadline(self):
        import io
        import socket
        import signal
        import time
        import urllib.request
        from email.message import Message
        from urllib.response import addinfourl
        self.assertTrue(hasattr(hosted, 'STORAGE_TIMEOUT'), 'total deadline required')
        def slow(handler, request):
            time.sleep(.2)
            response = addinfourl(io.BytesIO(b'{}'), Message(), request.full_url, 200)
            response.msg = 'synthetic'
            return response
        previous = signal.getsignal(signal.SIGALRM)
        with patch.object(hosted, 'STORAGE_TIMEOUT', .03), \
             patch.object(urllib.request.HTTPHandler, 'http_open', slow), \
             patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden')):
            with self.assertRaises(TimeoutError):
                hosted.storage_http_request('http://127.0.0.1:18764', 'instance', 'capability')
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL), (0.0, 0.0))
        self.assertEqual(signal.getsignal(signal.SIGALRM), previous)

    def test_json_rejects_duplicate_fields_and_nonfinite_numbers(self):
        for body in (b'{"instance":"a","instance":"b"}', b'{"observed_at":NaN}'):
            with self.subTest(body=body):
                _, response = self.exchange(body=body)
                with self.assertRaises(ValueError):
                    response.json()

    def test_other_origins_refused_before_request(self):
        for origin in ('http://localhost:18764', 'http://127.0.0.2:18764',
                       'http://evil.invalid:18764', 'http://127.0.0.1:18764@evil.invalid',
                       'http://127.0.0.1:18764/path'):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                self.exchange(origin=origin)


class StoragePublication(unittest.TestCase):
    def test_storage_success_is_after_all_final_identity_and_ledger_checks(self):
        import ast
        import inspect
        source = inspect.getsource(hosted.main)
        tree = ast.parse(source)
        main = tree.body[0]
        final_asserts = [node for node in main.body if isinstance(node, ast.Assert)]
        ledger_check = next(node for node in final_asserts if 'ledger_bytes()==before' in ast.unparse(node).replace(' ', ''))
        storage_prints = [node for node in main.body if isinstance(node, ast.Expr)
                          and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name)
                          and node.value.func.id == 'print' and node.value.args
                          and isinstance(node.value.args[0], ast.Constant)
                          and 'PASS: private test-session storage' in str(node.value.args[0].value)]
        self.assertEqual(len(storage_prints), 1)
        self.assertGreater(storage_prints[0].lineno, max(node.lineno for node in final_asserts))
        self.assertGreater(storage_prints[0].lineno, ledger_check.lineno)
        self.assertEqual(len(storage_prints[0].value.args), 1, 'do not print server data')

    def test_no_unchecked_response_is_printed(self):
        import ast
        import inspect
        tree = ast.parse(inspect.getsource(hosted.main))
        for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)
                     and isinstance(n.func, ast.Name) and n.func.id == 'print'):
            names = {n.id for arg in call.args for n in ast.walk(arg) if isinstance(n, ast.Name)}
            self.assertFalse(names & {'floor', 'instance', 'result', 'item', 'storage'}, names)


if __name__ == '__main__':
    unittest.main()
