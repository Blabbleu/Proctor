import importlib.util
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]


class Storage(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('storage_api', ROOT/'dashboard/plugin_api.py')
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        app = FastAPI(); app.include_router(self.m.router)
        self.session = SimpleNamespace(user_id='fixture-user', provider='basic')
        @app.middleware('http')
        async def authenticated(request, call_next):
            if self.session is not None: request.state.session = self.session
            return await call_next(request)
        self.client = TestClient(app); self.addCleanup(self.client.close)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.etc = self.root/'etc'; self.etc.mkdir()
        self.state = self.root/'state'; self.state.mkdir()
        self.config = self.etc/'settings.toml'
        self.config.write_text('[runner]\nmin_free_disk_gb = 2\n')
        self.path = self.state/'db'/'proctor.db'
        self.inst = dict(key='fixture', unit='proctor-supervisor.service', status='running')
        self.layout = (self.etc, 'unused', 'unused')

    def request(self, discover=None, available=3*2**30):
        if discover is None: discover = [(self.path, self.inst)]*2
        with patch.object(self.m, 'discover', side_effect=discover), \
             patch.object(self.m, 'installation', return_value=self.layout), \
             patch.object(self.m, 'storage_runtime', return_value=True), \
             patch.object(self.m, 'trusted_workflow_stat', return_value=True), \
             patch.object(self.m.os, 'statvfs', return_value=SimpleNamespace(f_bavail=available, f_bfree=2**63-1, f_blocks=2**63-1, f_frsize=1)) as disk:
            response = self.client.get('/storage', params={'instance':'fixture'})
            return response, disk

    def test_required_instance_and_read_only_method(self):
        missing=self.client.get('/storage')
        self.assertEqual(missing.status_code, 422)
        self.assertNotIn(str(self.root), missing.text)
        self.assertEqual(self.client.post('/storage').status_code, 405)

    def test_authentication_precedes_discovery_and_ignores_headers(self):
        for session in (None, SimpleNamespace(user_id='', provider='basic'),
                        SimpleNamespace(user_id='fixture', provider=''),
                        SimpleNamespace(user_id='  ', provider='basic'),
                        SimpleNamespace(user_id='fixture', provider=None),
                        SimpleNamespace(user_id=123, provider='basic')):
            self.session = session
            with patch.object(self.m, 'discover') as discover:
                r = self.client.get('/storage?instance=fixture', headers={'Authorization':'Bearer spoof', 'X-User-Id':'fixture', 'X-Auth-Provider':'basic'})
                self.assertIn(r.status_code, (401, 403)); discover.assert_not_called()
                self.assertEqual(r.headers.get('cache-control'), 'no-store')

    def test_native_storage_capacity(self):
        profile = '/synthetic/hermes/profile'
        principal = dict(subject='desktop', profile_id=profile, instance_id='gateway-1',
                         purpose='native-http', scope='profile', capabilities=frozenset({'http:owner'}))
        descriptor = dict(state='ready', instance_id='gateway-1',
                          served_profiles=[dict(profile_id=profile, home=profile)])
        app = FastAPI(); app.include_router(self.m.router)
        app.state.gateway_runner = SimpleNamespace(session_runtime_descriptor=descriptor)
        @app.middleware('http')
        async def native(request, call_next):
            request.state.native_http_principal = principal
            return await call_next(request)
        constants = SimpleNamespace(get_hermes_home=lambda: Path(profile),
                                    hermes_home_key=lambda p: str(Path(p).resolve()))
        with patch.dict(sys.modules, {'hermes_constants': constants}), TestClient(app) as client, \
             patch.object(self.m, 'discover', return_value=(self.path, self.inst)), \
             patch.object(self.m, 'installation', return_value=self.layout), \
             patch.object(self.m, 'storage_runtime', return_value=True), \
             patch.object(self.m, 'trusted_workflow_stat', return_value=True), \
             patch.object(self.m.os, 'statvfs', return_value=SimpleNamespace(f_bavail=3*2**30, f_bfree=4*2**30, f_blocks=5*2**30, f_frsize=1)):
            r = client.get('/storage?instance=fixture')
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.headers.get('cache-control'), 'no-store')
        body = r.json()
        self.assertEqual(set(body), {'instance', 'observed_at', 'status', 'reason', 'available_bytes',
                                     'threshold_bytes', 'reserved_bytes', 'preview_eligible_bytes', 'last_recovered_bytes'})
        self.assertEqual(body['instance'], 'fixture')
        self.assertEqual(body['status'], 'ok')
        self.assertIsInstance(body['observed_at'], (int, float))
        self.assertIsInstance(body['reason'], str)
        self.assertEqual(body['available_bytes'], 3*2**30)
        self.assertEqual(body['threshold_bytes'], 2*2**30)
        for key in ('reserved_bytes', 'preview_eligible_bytes', 'last_recovered_bytes'):
            self.assertIsNone(body[key])
        self.assertNotIn(str(self.root), r.text)

    @contextmanager
    def native_fixture(self):
        profile = '/synthetic/hermes/profile'
        principal = dict(subject='desktop', profile_id=profile, instance_id='gateway-1',
                         purpose='native-http', scope='profile', capabilities=frozenset({'http:owner'}))
        descriptor = dict(state='ready', instance_id='gateway-1',
                          served_profiles=[dict(profile_id=profile, home=profile)])
        state = SimpleNamespace(principal=principal, session=None, hosted=False, home=profile)
        app = FastAPI(); app.include_router(self.m.router)
        app.state.gateway_runner = SimpleNamespace(session_runtime_descriptor=descriptor)
        @app.middleware('http')
        async def native(request, call_next):
            request.state.native_http_principal = state.principal
            request.state.hosted_http_authenticated = state.hosted
            if state.session is not None: request.state.session = state.session
            return await call_next(request)
        @app.get('/owner-test')
        def owner_test(request: self.m.Request):
            return {'owner': self.m.owner_access(request, self.etc, self.inst)}
        constants = SimpleNamespace(get_hermes_home=lambda: Path(state.home),
                                    hermes_home_key=lambda p: str(Path(p).resolve()))
        with patch.dict(sys.modules, {'hermes_constants': constants}), TestClient(app) as client:
            yield state, app, constants, client

    def test_native_rejects_bad_grants_before_discovery(self):
        with self.native_fixture() as (state, app, constants, client):
            good = state.principal
            bad = [None, True, 'owner', {}, [], SimpleNamespace(**good)]
            for key in ('subject', 'profile_id', 'instance_id'):
                bad.extend([dict(good, **{key: value}) for value in (None, '', '  ', 123)])
                missing = dict(good); del missing[key]; bad.append(missing)
            bad += [dict(good, purpose='interactive'), dict(good, purpose='native-profile-registry'),
                    dict(good, scope='host'), dict(good, scope=None),
                    dict(good, capabilities={'http:owner'}),
                    dict(good, capabilities=frozenset()),
                    dict(good, capabilities=frozenset({'http:owner', 'extra'})),
                    dict(good, profile_id='relative/profile')]
            for principal in bad:
                with self.subTest(principal=principal), patch.object(self.m, 'discover') as discover:
                    state.principal = principal
                    state.hosted = True
                    r = client.get('/storage?instance=fixture', headers={
                        'Authorization':'Bearer spoof', 'X-Hermes-Gateway-Ticket':'spoof',
                        'X-User-Id':'fixture', 'X-Auth-Provider':'basic'})
                    self.assertEqual(r.status_code, 401, r.text)
                    self.assertEqual(r.headers.get('cache-control'), 'no-store')
                    discover.assert_not_called()

    def test_native_rejects_unavailable_malformed_or_different_gateway_before_discovery(self):
        with self.native_fixture() as (state, app, constants, client):
            runner = app.state.gateway_runner
            good = runner.session_runtime_descriptor
            profile = state.principal['profile_id']
            bad = [None, [], {}, dict(good, state='draining'),
                   dict(good, instance_id='old-gateway'), dict(good, served_profiles=None),
                   dict(good, served_profiles=[]), dict(good, served_profiles=[{}]),
                   dict(good, served_profiles=[dict(profile_id=profile, home='/other')]),
                   dict(good, served_profiles=[dict(profile_id='/other', home='/other')]),
                   dict(good, served_profiles=good['served_profiles']+[dict(profile_id='relative', home='relative')]),
                   dict(good, served_profiles=good['served_profiles']*2)]
            for descriptor in bad:
                with self.subTest(descriptor=descriptor), patch.object(self.m, 'discover', side_effect=self.m.HTTPException(409, 'unexpected discovery')) as discover:
                    runner.session_runtime_descriptor = descriptor
                    r = client.get('/storage?instance=fixture')
                    self.assertEqual(r.status_code, 401, r.text)
                    self.assertEqual(r.headers.get('cache-control'), 'no-store')
                    discover.assert_not_called()
            runner.session_runtime_descriptor = good
            state.home = '/synthetic/hermes/different'
            with patch.object(self.m, 'discover') as discover:
                self.assertEqual(client.get('/storage?instance=fixture').status_code, 401)
                discover.assert_not_called()
            state.home = profile
            with patch.object(constants, 'hermes_home_key', return_value=None), \
                 patch.object(self.m, 'discover', side_effect=self.m.HTTPException(409, 'unexpected discovery')) as discover:
                r = client.get('/storage?instance=fixture')
                self.assertEqual(r.status_code, 401)
                discover.assert_not_called()
            with patch.object(constants, 'get_hermes_home', side_effect=RuntimeError('unavailable')), \
                 patch.object(self.m, 'discover') as discover:
                self.assertEqual(client.get('/storage?instance=fixture').status_code, 401)
                discover.assert_not_called()
            with patch.dict(sys.modules, {'hermes_constants': None}), \
                 patch.object(self.m, 'discover') as discover:
                r = client.get('/storage?instance=fixture')
                self.assertEqual(r.status_code, 401)
                self.assertEqual(r.headers.get('cache-control'), 'no-store')
                discover.assert_not_called()
            app.state.gateway_runner = None
            with patch.object(self.m, 'discover') as discover:
                self.assertEqual(client.get('/storage?instance=fixture').status_code, 401)
                discover.assert_not_called()

    def test_native_only_without_session_and_never_owner_access(self):
        with self.native_fixture() as (state, app, constants, client):
            self.assertEqual(client.get('/owner-test').json(), {'owner': False})
            for session in (False, '', {}, SimpleNamespace(user_id='', provider='basic'),
                            SimpleNamespace(user_id='fixture', provider=None)):
                state.session = session
                with self.subTest(session=session), patch.object(self.m, 'discover') as discover:
                    r = client.get('/storage?instance=fixture')
                    self.assertEqual(r.status_code, 401)
                    self.assertEqual(r.headers.get('cache-control'), 'no-store')
                    discover.assert_not_called()
            # A valid dashboard session continues to work without a native grant
            # or even a gateway descriptor.
            state.session = SimpleNamespace(user_id='fixture-user', provider='basic')
            state.principal = None
            app.state.gateway_runner = None
            with patch.object(self.m, 'discover', return_value=(self.path, self.inst)), \
                 patch.object(self.m, 'installation', return_value=self.layout), \
                 patch.object(self.m, 'storage_runtime', return_value=True), \
                 patch.object(self.m, 'trusted_workflow_stat', return_value=True), \
                 patch.object(self.m.os, 'statvfs', return_value=SimpleNamespace(f_bavail=3*2**30, f_bfree=4*2**30, f_blocks=5*2**30, f_frsize=1)):
                self.assertEqual(client.get('/storage?instance=fixture').status_code, 200)

    def test_native_storage_rejects_inactive_and_stale_proctor_instance(self):
        with self.native_fixture() as (state, app, constants, client):
            stale = dict(self.inst, key='other')
            scenarios = [[(self.path, stale)], [(self.path, self.inst), (self.path, stale)],
                         [(self.path, dict(self.inst, status='stored'))],
                         [(self.path, self.inst), (self.path, dict(self.inst, status='stored'))]]
            for values in scenarios:
                with self.subTest(values=values), \
                     patch.object(self.m, 'discover', side_effect=values), \
                     patch.object(self.m, 'installation', return_value=self.layout), \
                     patch.object(self.m, 'storage_runtime', return_value=True), \
                     patch.object(self.m, 'trusted_workflow_stat', return_value=True), \
                     patch.object(self.m.os, 'statvfs', return_value=SimpleNamespace(f_bavail=3*2**30, f_bfree=4*2**30, f_blocks=5*2**30, f_frsize=1)):
                    r = client.get('/storage?instance=fixture')
                    self.assertEqual(r.status_code, 409, r.text)
                    self.assertEqual(r.headers.get('cache-control'), 'no-store')

    def test_native_storage_synthetic_runtime_profiles(self):
        # Exercise the real runtime verifier and threshold parser, using only
        # the same synthetic proc/systemd/filesystem boundary as the session test.
        profiles = [
            ('proctor', '/etc/proctor', '/var/lib/proctor', '/opt/proctor/proctor/supervisor.py', 'proctor.db'),
            ('swe', '/etc/swe-pilot', '/var/lib/swe-pilot', '/opt/swe-pilot/swe_pilot/supervisor.py', 'swe.db'),
        ]
        with self.native_fixture() as (state, app, constants, client):
            for user, etc, root, script, name in profiles:
                with self.subTest(user=user):
                    unit = user+'-supervisor.service'; path = Path(root)/'db'/name
                    layout = (Path(etc), '/usr/local/bin/'+user, user)
                    inst = dict(unit=unit, status='running', key='fixture')
                    output = f'Id={unit}\nMainPID=123\nActiveState=active\nSubState=running\n'
                    proc = self.root/'proc'; (proc/'123'/'fd').mkdir(parents=True, exist_ok=True)
                    ledger = self.root/'ledger'; ledger.write_text('fixture')
                    fd = proc/'123'/'fd'/'5'; fd.unlink(missing_ok=True); fd.symlink_to(ledger)
                    (proc/'123'/'cmdline').write_bytes(b'/usr/bin/python3\0'+script.encode()+b'\0')
                    prefix = user.upper().encode()
                    (proc/'123'/'environ').write_bytes(prefix+b'_ETC='+etc.encode()+b'\0'+prefix+b'_STATE='+root.encode()+b'\0')
                    (proc/'123'/'stat').write_text('123 (python) '+' '.join(['0']*19+['10000']))
                    (proc/'uptime').write_text('200 0')
                    original_stat = Path.stat; original_resolve = Path.resolve
                    original_read_bytes = Path.read_bytes; original_read_text = Path.read_text
                    real_scandir = os.scandir
                    def fake_resolve(p, *a, **kw):
                        return p if p == path else original_resolve(p, *a, **kw)
                    def fake_stat(p, *a, **kw):
                        if p == path: return ledger.stat()
                        if str(p) == '/proc/123': return SimpleNamespace(st_uid=1234)
                        return original_stat(p, *a, **kw)
                    def local(p): return proc / str(p).removeprefix('/proc/')
                    def read_bytes(p): return original_read_bytes(local(p))
                    def read_text(p, *a, **kw): return original_read_text(local(p), *a, **kw)
                    def scandir(p): return real_scandir(local(Path(p)))
                    config_root = self.m.storage_config_root
                    with patch.dict(self.m.os.environ, {}, clear=True), \
                         patch.object(self.m.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout=output)), \
                         patch.object(self.m.pwd, 'getpwnam', return_value=SimpleNamespace(pw_uid=1234)), \
                         patch.object(Path, 'stat', fake_stat), patch.object(Path, 'resolve', fake_resolve), \
                         patch.object(Path, 'read_bytes', read_bytes), patch.object(Path, 'read_text', read_text), \
                         patch.object(self.m.os, 'scandir', scandir), \
                         patch.object(self.m.time, 'time', return_value=20000000000), \
                         patch.object(self.m.os, 'sysconf', return_value=100), \
                         patch.object(self.m, 'storage_config_root', side_effect=lambda _: config_root(self.etc)), \
                         patch.object(self.m, 'trusted_workflow_stat', return_value=True), \
                         patch.object(self.m, 'discover', return_value=(path, inst)), \
                         patch.object(self.m.os, 'statvfs', return_value=SimpleNamespace(f_bavail=3*2**30, f_bfree=4*2**30, f_blocks=5*2**30, f_frsize=1)):
                        r = client.get('/storage?instance=fixture')
                    self.assertEqual(r.status_code, 200, r.text)
                    self.assertEqual(r.headers.get('cache-control'), 'no-store')
                    self.assertEqual(r.json()['instance'], 'fixture')
                    self.assertEqual(r.json()['status'], 'ok')
                    self.assertEqual(r.json()['available_bytes'], 3*2**30)
                    self.assertEqual(r.json()['threshold_bytes'], 2*2**30)
                    for field in ('reserved_bytes', 'preview_eligible_bytes', 'last_recovered_bytes'):
                        self.assertIsNone(r.json()[field])
                    for private in (root, etc, str(self.root), state.home):
                        self.assertNotIn(private, r.text)

    def test_native_gateway_drift_during_storage_read_fails_closed(self):
        with self.native_fixture() as (state, app, constants, client):
            def discover():
                app.state.gateway_runner.session_runtime_descriptor['state'] = 'draining'
                return self.path, self.inst
            with patch.object(self.m, 'discover', side_effect=discover), \
                 patch.object(self.m, 'installation', return_value=self.layout), \
                 patch.object(self.m, 'storage_runtime', return_value=True), \
                 patch.object(self.m, 'trusted_workflow_stat', return_value=True), \
                 patch.object(self.m.os, 'statvfs', return_value=SimpleNamespace(f_bavail=3*2**30, f_bfree=4*2**30, f_blocks=5*2**30, f_frsize=1)):
                r = client.get('/storage?instance=fixture')
                self.assertEqual(r.status_code, 401, r.text)
                self.assertEqual(r.headers.get('cache-control'), 'no-store')

    def test_native_principal_drift_during_storage_read_fails_closed(self):
        with self.native_fixture() as (state, app, constants, client):
            def discover():
                state.principal['subject'] = 'different-desktop'
                return self.path, self.inst
            with patch.object(self.m, 'discover', side_effect=discover), \
                 patch.object(self.m, 'installation', return_value=self.layout), \
                 patch.object(self.m, 'storage_runtime', return_value=True), \
                 patch.object(self.m, 'trusted_workflow_stat', return_value=True), \
                 patch.object(self.m.os, 'statvfs', return_value=SimpleNamespace(f_bavail=3*2**30, f_bfree=4*2**30, f_blocks=5*2**30, f_frsize=1)):
                r = client.get('/storage?instance=fixture')
                self.assertEqual(r.status_code, 401, r.text)
                self.assertEqual(r.headers.get('cache-control'), 'no-store')

    def test_capacity_threshold_and_null_unavailable_fields(self):
        r, disk = self.request()
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body['instance'], 'fixture')
        self.assertEqual(r.headers.get('cache-control'), 'no-store')
        self.assertEqual(body['status'], 'ok')
        self.assertEqual(body['available_bytes'], 3*2**30)
        self.assertEqual(body['threshold_bytes'], 2*2**30)
        self.assertIsInstance(body['observed_at'], (int, float))
        self.assertIsInstance(body['reason'], str)
        for field in ('reserved_bytes', 'preview_eligible_bytes', 'last_recovered_bytes'):
            self.assertIsNone(body[field])
        disk.assert_called_once_with(self.state)
        self.assertNotIn(str(self.root), r.text)
        r, _ = self.request(available=2*2**30-1)
        self.assertEqual(r.json()['status'], 'low')
        r, _ = self.request(available=2*2**30)
        self.assertEqual(r.json()['status'], 'ok')

    def test_invalid_disk_stats_are_unknown(self):
        for available, free, blocks, size in [(-1, 10, 10, 1), (1, 10, 10, 0), (True, 10, 10, 1), (1, 10, 10, -1), (1.5, 10, 10, 1), (2, 1, 10, 1), (1, 11, 10, 1)]:
            with patch.object(self.m, 'discover', return_value=(self.path,self.inst)), \
                 patch.object(self.m, 'installation', return_value=self.layout), \
                 patch.object(self.m, 'storage_runtime', return_value=True), \
                 patch.object(self.m, 'trusted_workflow_stat', return_value=True), \
                 patch.object(self.m.os, 'statvfs', return_value=SimpleNamespace(f_bavail=available, f_bfree=free, f_blocks=blocks, f_frsize=size)):
                body=self.client.get('/storage?instance=fixture').json()
                self.assertEqual(body['status'], 'unknown')
                self.assertIsNone(body['available_bytes'])

    def test_stale_switch_and_inactive(self):
        stale = dict(self.inst, key='other')
        for discoveries in [[(self.path, stale)], [(self.path, self.inst), (self.path, stale)],
                            [(self.path, self.inst), (self.path, dict(self.inst, status='stored'))]]:
            r, _ = self.request(discover=discoveries)
            self.assertEqual(r.status_code, 409, r.text)
            self.assertEqual(r.headers.get('cache-control'), 'no-store')
        r, disk = self.request(discover=[(self.path, dict(self.inst, status='stored'))])
        self.assertEqual(r.status_code, 409, r.text); disk.assert_not_called()

    def test_unknown_config_and_errors_are_sanitized(self):
        for value in ['[runner]\nmin_free_disk_gb = -1', '[runner]\nmin_free_disk_gb = true',
                      '[runner]\nmin_free_disk_gb = inf', '[runner]\nother = 2', 'x'*256001]:
            self.config.write_text(value)
            r, _ = self.request()
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()['status'], 'unknown')
            self.assertIsNone(r.json()['threshold_bytes'])
            self.assertNotIn(str(self.root), r.text)
        self.etc = self.root/'linked-etc'; self.etc.mkdir()
        self.config = self.etc/'settings.toml'; self.config.symlink_to(self.root/'secret')
        self.layout = (self.etc, 'unused', 'unused')
        r, _ = self.request(); self.assertEqual(r.json()['status'], 'unknown')
        self.assertNotIn(str(self.root), r.text)

    def test_runtime_or_settings_switch_after_read_is_rejected(self):
        with patch.object(self.m, 'discover', return_value=(self.path,self.inst)), \
             patch.object(self.m, 'installation', return_value=self.layout), \
             patch.object(self.m, 'storage_runtime', side_effect=[('1', 100), ('2', 200)]), \
             patch.object(self.m, 'trusted_workflow_stat', return_value=True), \
             patch.object(self.m.os, 'statvfs', return_value=SimpleNamespace(f_bavail=1, f_bfree=2, f_blocks=3, f_frsize=1)):
            self.assertEqual(self.client.get('/storage',params={'instance':'fixture'}).status_code, 409)
        def change(_):
            self.config.write_text('[runner]\nmin_free_disk_gb = 3\n')
            return SimpleNamespace(f_bavail=1, f_bfree=2, f_blocks=3, f_frsize=1)
        with patch.object(self.m, 'discover', return_value=(self.path,self.inst)), \
             patch.object(self.m, 'installation', return_value=self.layout), \
             patch.object(self.m, 'storage_runtime', return_value=True), \
             patch.object(self.m, 'trusted_workflow_stat', return_value=True), \
             patch.object(self.m.os, 'statvfs', side_effect=change):
            self.assertEqual(self.client.get('/storage',params={'instance':'fixture'}).status_code, 409)

    def test_only_settings_and_its_directory_ctime_must_predate_service(self):
        original=self.m.storage_config_root
        @contextmanager
        def recent_ancestors(path):
            with original(path) as (fd, ancestors):
                # Represent an unrelated pre-observation /etc or / update.
                changed=[SimpleNamespace(st_ctime=10**12) for _ in ancestors[:-1]]+[ancestors[-1]]
                yield fd,changed
        with patch.object(self.m,'trusted_workflow_stat',return_value=True), \
             patch.object(self.m,'storage_config_root',side_effect=recent_ancestors), \
             patch.object(self.m,'storage_runtime',return_value=('123',1)) as runtime:
            self.m.storage_threshold(self.layout,self.path,self.inst)
            actual=runtime.call_args.args[3]
            self.assertEqual(actual,max(self.config.stat().st_ctime,self.etc.stat().st_ctime))
        # A recent change to the actual settings directory remains significant.
        @contextmanager
        def recent_settings_dir(path):
            with original(path) as (fd, ancestors):
                yield fd,ancestors[:-1]+[SimpleNamespace(st_ctime=10**12)]
        with patch.object(self.m,'trusted_workflow_stat',return_value=True), \
             patch.object(self.m,'storage_config_root',side_effect=recent_settings_dir), \
             patch.object(self.m,'storage_runtime',side_effect=lambda p,i,l,ctime: ctime<10**12):
            with self.assertRaises(ValueError):
                self.m.storage_threshold(self.layout,self.path,self.inst)

    def test_ancestor_changed_during_observation_is_rejected(self):
        with patch.object(self.m,'trusted_workflow_stat',return_value=True):
            with self.assertRaises(ValueError):
                with self.m.storage_config_root(self.etc):
                    (self.root/'unrelated').write_text('changed')

    def test_reopened_settings_and_directories_detect_replacement(self):
        with patch.object(self.m,'trusted_workflow_stat',return_value=True):
            def replace_file(*args):
                self.config.rename(self.etc/'old.toml')
                self.config.write_text('[runner]\nmin_free_disk_gb = 2\n')
                return ('123',1)
            with patch.object(self.m,'storage_runtime',side_effect=replace_file):
                with self.assertRaises((ValueError,OSError)):
                    self.m.storage_threshold(self.layout,self.path,self.inst)
            def replace_directory(*args):
                self.etc.rename(self.root/'old-etc')
                self.etc.mkdir()
                (self.etc/'settings.toml').write_text('[runner]\nmin_free_disk_gb = 2\n')
                return ('123',1)
            with patch.object(self.m,'storage_runtime',side_effect=replace_directory):
                with self.assertRaises((ValueError,OSError)):
                    self.m.storage_threshold(self.layout,self.path,self.inst)

    def test_synthetic_runtime_profiles_and_ledger_identity(self):
        profiles = [
            ('proctor', '/etc/proctor', '/var/lib/proctor', '/opt/proctor/proctor/supervisor.py', 'proctor.db'),
            ('swe', '/etc/swe-pilot', '/var/lib/swe-pilot', '/opt/swe-pilot/swe_pilot/supervisor.py', 'swe.db'),
        ]
        for user, etc, state, script, name in profiles:
            with self.subTest(user=user):
                unit=user+'-supervisor.service'; path=Path(state)/'db'/name
                layout=(Path(etc), '/usr/local/bin/'+user, user)
                inst=dict(unit=unit,status='running',key='fixture')
                output=f'Id={unit}\nMainPID=123\nActiveState=active\nSubState=running\n'
                proc=self.root/'proc'; (proc/'123'/'fd').mkdir(parents=True,exist_ok=True)
                ledger=self.root/'ledger'; ledger.write_text('fixture')
                fd=proc/'123'/'fd'/'5'; fd.unlink(missing_ok=True); fd.symlink_to(ledger)
                (proc/'123'/'cmdline').write_bytes(b'/usr/bin/python3\0'+script.encode()+b'\0')
                prefix=user.upper().encode()
                environ=prefix+b'_ETC='+etc.encode()+b'\0'+prefix+b'_STATE='+state.encode()+b'\0'
                (proc/'123'/'environ').write_bytes(environ)
                (proc/'123'/'stat').write_text('123 (python) '+' '.join(['0']*19+['10000']))
                (proc/'uptime').write_text('200 0')
                original_stat=Path.stat; original_resolve=Path.resolve
                def fake_resolve(p,*a,**kw):
                    return p if p==path else original_resolve(p,*a,**kw)
                def fake_stat(p,*a,**kw):
                    if p==path: return ledger.stat()
                    if str(p)=='/proc/123': return SimpleNamespace(st_uid=1234)
                    return original_stat(p,*a,**kw)
                original_read_bytes=Path.read_bytes; original_read_text=Path.read_text
                def local(p): return proc / str(p).removeprefix('/proc/')
                def read_bytes(p): return original_read_bytes(local(p))
                def read_text(p,*a,**kw): return original_read_text(local(p),*a,**kw)
                real_scandir=os.scandir
                def scandir(p): return real_scandir(local(Path(p)))
                with patch.dict(self.m.os.environ,{},clear=True), \
                     patch.object(self.m.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout=output)), \
                     patch.object(self.m.pwd,'getpwnam',return_value=SimpleNamespace(pw_uid=1234)), \
                     patch.object(Path,'stat',fake_stat), patch.object(Path,'resolve',fake_resolve), patch.object(Path,'read_bytes',read_bytes), \
                     patch.object(Path,'read_text',read_text), patch.object(self.m.os,'scandir',scandir), \
                     patch.object(self.m.time,'time',return_value=1000), patch.object(self.m.os,'sysconf',return_value=100):
                    self.assertTrue(self.m.storage_runtime(path,inst,layout,800))
                    # Exercise the HTTP path with real threshold parsing and runtime
                    # verification; only proc, systemd, filesystem and roots are fixtures.
                    config_root=self.m.storage_config_root
                    with patch.object(self.m,'storage_config_root',side_effect=lambda _: config_root(self.etc)), \
                         patch.object(self.m,'trusted_workflow_stat',return_value=True), \
                         patch.object(self.m,'discover',return_value=(path,inst)), \
                         patch.object(self.m.time,'time',return_value=20000000000), \
                         patch.object(self.m.os,'statvfs',return_value=SimpleNamespace(f_bavail=3*2**30,f_bfree=4*2**30,f_blocks=5*2**30,f_frsize=1)):
                        response=self.client.get('/storage?instance=fixture')
                        self.assertEqual(response.status_code,200,response.text)
                        self.assertEqual(response.json()['status'],'ok')
                        self.assertEqual(response.headers['cache-control'],'no-store')
                        self.assertNotIn(state,response.text)
                        self.assertNotIn(etc,response.text)
                    self.assertFalse(self.m.storage_runtime(path,inst,layout,899))
                    self.assertFalse(self.m.storage_runtime(path,inst,(Path('/etc/other'),layout[1],user),800))
                    (proc/'123'/'environ').write_bytes(b'')
                    self.assertTrue(self.m.storage_runtime(path,inst,layout,800))
                    (proc/'123'/'environ').write_bytes(environ+prefix+b'_ETC='+etc.encode()+b'\0')
                    self.assertFalse(self.m.storage_runtime(path,inst,layout,800))
                    (proc/'123'/'environ').write_bytes(environ)
                    with patch.object(self.m.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout=output+output)):
                        self.assertFalse(self.m.storage_runtime(path,inst,layout,800))
                    with patch.object(self.m.subprocess,'run',side_effect=[SimpleNamespace(returncode=0,stdout=output),SimpleNamespace(returncode=0,stdout=output.replace('123','124'))]):
                        self.assertFalse(self.m.storage_runtime(path,inst,layout,800))
                    with patch.object(self.m.os,'scandir',side_effect=PermissionError('private')):
                        self.assertFalse(self.m.storage_runtime(path,inst,layout,800))
                    reads=[]
                    def changed_ticks(p,*args,**kwargs):
                        text=read_text(p,*args,**kwargs)
                        if str(p)=='/proc/123/stat':
                            reads.append(1)
                            if len(reads)>1: return text.replace('10000','10001')
                        return text
                    with patch.object(Path,'read_text',changed_ticks):
                        self.assertFalse(self.m.storage_runtime(path,inst,layout,800))
                    observations=[]
                    def replaced(p,*args,**kwargs):
                        if p==path:
                            observations.append(1)
                            if len(observations)>1: return original_stat(other)
                        return fake_stat(p,*args,**kwargs)
                    other=self.root/'other'; other.write_text('other')
                    with patch.object(Path,'stat',replaced):
                        self.assertFalse(self.m.storage_runtime(path,inst,layout,800))
                    with patch.dict(self.m.os.environ,{'PROCTOR_OFFICE_DB':'/custom'},clear=True):
                        self.assertFalse(self.m.storage_runtime(path,inst,layout,800))
                    with patch.dict(self.m.os.environ,{'PROCTOR_STATE':'/custom','PROCTOR_ETC':'/custom'},clear=True):
                        self.assertFalse(self.m.storage_runtime(path,inst,layout,800))
                    (proc/'123'/'environ').write_bytes(prefix+b'_ETC='+etc.encode()+b'\0')
                    self.assertTrue(self.m.storage_runtime(path,inst,layout,800))
                    (proc/'123'/'environ').write_bytes(prefix+b'_STATE='+state.encode()+b'\0')
                    self.assertTrue(self.m.storage_runtime(path,inst,layout,800))
                    (proc/'123'/'environ').write_bytes(prefix+b'_ETC=/custom\0')
                    self.assertFalse(self.m.storage_runtime(path,inst,layout,800))
                    (proc/'123'/'environ').write_bytes(environ+b'SWE_STATE=/custom\0')
                    self.assertFalse(self.m.storage_runtime(path,inst,layout,800))
                    (proc/'123'/'environ').write_bytes(environ)
                    other=self.root/'other'; other.write_text('other')
                    fd.unlink(); fd.symlink_to(other)
                    self.assertFalse(self.m.storage_runtime(path,inst,layout,800))

    def test_real_runtime_verifier_uses_only_matching_defaults(self):
        path=Path('/var/lib/proctor/db/proctor.db')
        layout=(Path('/etc/proctor'),'/usr/local/bin/proctor','proctor')
        output='Id=proctor-supervisor.service\nMainPID=123\nActiveState=active\nSubState=running\n'
        original_stat=Path.stat
        def fake_stat(p, *a, **kw):
            if str(p)=='/proc/123': return SimpleNamespace(st_uid=1234)
            return original_stat(p, *a, **kw)
        def read_bytes(p):
            if str(p).endswith('/cmdline'): return b'/usr/bin/python3\0/opt/proctor/proctor/supervisor.py\0'
            if str(p).endswith('/environ'): return b'PROCTOR_STATE=/var/lib/proctor\0PROCTOR_ETC=/etc/proctor\0'
            raise AssertionError(str(p))
        def read_text(p):
            if str(p)=='/proc/uptime': return '200 0'
            if str(p).endswith('/stat'): return '123 (python) '+ ' '.join(['0']*19+['10000'])
            raise AssertionError(str(p))
        with patch.object(self.m.subprocess, 'run', return_value=SimpleNamespace(returncode=0,stdout=output)), \
             patch.object(self.m.pwd, 'getpwnam', return_value=SimpleNamespace(pw_uid=1234)), \
             patch.object(Path, 'stat', fake_stat), patch.object(Path,'read_bytes',read_bytes), \
             patch.object(Path,'read_text',read_text), patch.object(self.m.time,'time',return_value=1000), \
             patch.object(self.m.os,'sysconf',return_value=100):
            self.assertFalse(self.m.storage_runtime(self.path,self.inst,layout,800))
            self.assertFalse(self.m.storage_runtime(path,dict(self.inst,unit='swe-supervisor.service'),layout,800))

    def test_untrusted_or_hardlinked_settings_fail_closed(self):
        self.assertFalse(self.m.trusted_workflow_stat(SimpleNamespace(st_uid=1000,st_mode=0o644)))
        self.assertFalse(self.m.trusted_workflow_stat(SimpleNamespace(st_uid=0,st_mode=0o666)))
        self.assertTrue(self.m.trusted_workflow_stat(SimpleNamespace(st_uid=0,st_mode=0o644)))
        os.link(self.config,self.root/'hardlink')
        r,disk=self.request()
        self.assertEqual(r.json()['status'],'unknown'); disk.assert_not_called()

    def test_unverified_runtime_is_unknown_without_measuring_disk(self):
        with patch.object(self.m, 'discover', return_value=(self.path,self.inst)), \
             patch.object(self.m, 'installation', return_value=self.layout), \
             patch.object(self.m, 'storage_runtime', return_value=False), \
             patch.object(self.m, 'trusted_workflow_stat', return_value=True), \
             patch.object(self.m.os, 'statvfs') as disk:
            r=self.client.get('/storage',params={'instance':'fixture'})
            self.assertEqual(r.json()['status'],'unknown')
            self.assertIsNone(r.json()['available_bytes']); disk.assert_not_called()

    def test_unverified_installation_and_disk_failure(self):
        with patch.object(self.m, 'discover', return_value=(self.path,self.inst)), \
             patch.object(self.m, 'installation', return_value=None):
            r = self.client.get('/storage', params={'instance':'fixture'})
            self.assertEqual(r.status_code, 409)
        with patch.object(self.m, 'discover', return_value=(self.path,self.inst)), \
             patch.object(self.m, 'installation', return_value=self.layout), \
             patch.object(self.m, 'storage_runtime', return_value=True), \
             patch.object(self.m, 'trusted_workflow_stat', return_value=True), \
             patch.object(self.m.os, 'statvfs', side_effect=OSError('private /host/path')):
            r = self.client.get('/storage', params={'instance':'fixture'})
            self.assertEqual(r.status_code, 200); self.assertEqual(r.json()['status'],'unknown')
            self.assertIsNone(r.json()['available_bytes']); self.assertNotIn('/host/path',r.text)

    def capacity_fixture(self):
        # Use the real producer against a private ledger, never a hand-made schema.
        # TMPDIR may be on untrusted /dev/shm; capacity trust walks every ancestor.
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=Path.home())))
        self.etc = self.root/'etc'; self.etc.mkdir()
        self.state = self.root/'state'; self.state.mkdir()
        self.config = self.etc/'settings.toml'
        self.path = self.state/'db'/'proctor.db'
        self.layout = (self.etc, 'unused', 'unused')
        profile=(self.path,self.layout,b'',b'')
        profile_patch=patch.dict(self.m.STORAGE_PROFILES, {'proctor-supervisor.service': profile})
        profile_patch.start(); self.addCleanup(profile_patch.stop)
        group_patch=patch.object(self.m.grp,'getgrnam',return_value=SimpleNamespace(gr_gid=os.getgid()))
        group_patch.start(); self.addCleanup(group_patch.stop)
        repo = ROOT.parents[1]
        sys.path.insert(0, str(repo))
        self.addCleanup(lambda: sys.path.remove(str(repo)))
        from proctor import common, db, disk_capacity
        policy = {'enabled': True, 'isolated_lab': True, 'worker_gib': 3,
                  'validation_gib': 2, 'integration_gib': 1}
        self.config.write_text('[runner]\nmin_free_disk_gb = 2\n[workflow_disk_capacity]\n'
                               'enabled = true\nisolated_lab = true\nworker_gib = 3\n'
                               'validation_gib = 2\nintegration_gib = 1\n')
        self.path.parent.mkdir()
        # db.connect is the real service WAL producer; keep it open through reads.
        old_umask=os.umask(0o002)
        try:
            conn = db.connect(self.path)
            db.init(conn)
        finally:
            os.umask(old_umask)
        self.addCleanup(conn.close)
        for item in (self.state,self.path.parent,self.path,Path(str(self.path)+'-wal'),Path(str(self.path)+'-shm')):
            os.chmod(item, 0o770 if item.is_dir() else 0o660)
        conn.execute('BEGIN IMMEDIATE')
        conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,idem_key,created_at,meta) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     ('job','one','title','goal','[]','mock','queued','key',1,
                      json.dumps({'origin':'orchestrator','workflow_reservation':'nonce'})))
        with patch.object(common,'STATE',self.state), patch.object(disk_capacity,'available_bytes',return_value=100*2**30):
            disk_capacity.reserve(conn, {'workflow_disk_capacity':policy}, 'one','key','nonce','job')
        conn.execute('COMMIT')
        return conn

    def capacity_request(self):
        with patch.object(self.m, 'discover', return_value=(self.path,self.inst)), \
             patch.object(self.m, 'installation', return_value=self.layout), \
             patch.object(self.m, 'storage_runtime', return_value=('fixture',1,('ledger',))), \
             patch.object(self.m, 'trusted_workflow_stat', return_value=True), \
             patch.object(self.m.pwd, 'getpwnam', return_value=SimpleNamespace(pw_uid=os.getuid())), \
             patch.object(self.m.os, 'statvfs', return_value=SimpleNamespace(f_bavail=3*2**30, f_bfree=4*2**30, f_blocks=5*2**30, f_frsize=1)):
            return self.client.get('/storage', params={'instance':'fixture'})

    def test_actual_capacity_producer_is_summed_read_only(self):
        conn=self.capacity_fixture()
        from proctor import common, disk_capacity
        policy={'enabled':True,'isolated_lab':True,'worker_gib':3,'validation_gib':2,'integration_gib':1}
        conn.execute('BEGIN IMMEDIATE')
        conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,idem_key,created_at,meta) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     ('job2','two','title','goal','[]','mock','queued','key2',1,
                      json.dumps({'origin':'orchestrator','workflow_reservation':'nonce2'})))
        with patch.object(common,'STATE',self.state), patch.object(disk_capacity,'available_bytes',return_value=100*2**30):
            disk_capacity.reserve(conn,{'workflow_disk_capacity':policy},'two','key2','nonce2','job2')
        conn.execute('COMMIT')
        before=list(conn.iterdump())
        response=self.capacity_request()
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['reserved_bytes'],12*2**30)
        self.assertIsNone(response.json()['preview_eligible_bytes'])
        self.assertIsNone(response.json()['last_recovered_bytes'])
        self.assertEqual(list(conn.iterdump()),before)

    def test_capacity_requires_producer_schema_token_boundaries(self):
        conn = self.capacity_fixture()
        self.assertEqual(self.capacity_request().json()['reserved_bytes'], 6*2**30)
        # SQLite accepts TEXTNOT as a type name. Removing whitespace from
        # the DDL would hide the loss of the NOT NULL constraint.
        ddl = conn.execute("SELECT sql FROM sqlite_schema WHERE name='workflow_disk_policy'").fetchone()[0]
        conn.execute('ALTER TABLE workflow_disk_policy RENAME TO old_policy')
        conn.execute(ddl.replace('TEXT NOT NULL', 'TEXTNOT NULL'))
        conn.execute('INSERT INTO workflow_disk_policy SELECT * FROM old_policy')
        column = conn.execute("PRAGMA table_info(workflow_disk_policy)").fetchall()[1]
        self.assertEqual((column[2], column[3]), ('TEXTNOT', 0))
        self.assertIsNone(self.capacity_request().json()['reserved_bytes'])

    def test_capacity_malformed_or_ambiguous_is_unknown(self):
        conn=self.capacity_fixture()
        for sql, undo in (("UPDATE workflow_disk_claims SET nonce='wrong'", "UPDATE workflow_disk_claims SET nonce='nonce'"),
                    ("UPDATE workflow_disk_claims SET bytes=bytes+1", "UPDATE workflow_disk_claims SET bytes=bytes-1"),
                    ("UPDATE jobs SET meta='{\"origin\":\"orchestrator\",\"workflow_reservation\":\"nonce\",\"workflow_reservation\":\"nonce\"}'", None),
                    ("UPDATE workflow_disk_policy SET policy='{}'", None)):
            with self.subTest(sql=sql):
                meta=conn.execute('SELECT meta FROM jobs').fetchone()[0]
                policy=conn.execute('SELECT policy FROM workflow_disk_policy').fetchone()[0]
                conn.execute(sql)
                self.assertIsNone(self.capacity_request().json()['reserved_bytes'])
                if undo: conn.execute(undo)
                conn.execute('UPDATE jobs SET meta=?',(meta,))
                conn.execute('UPDATE workflow_disk_policy SET policy=?',(policy,))
        conn.execute('CREATE TABLE workflow_disk_releases(job TEXT)')
        self.assertIsNone(self.capacity_request().json()['reserved_bytes'])

    def test_capacity_untrusted_and_mismatched_policy_unknown(self):
        self.capacity_fixture()
        self.config.write_text(self.config.read_text().replace('worker_gib = 3','worker_gib = 4'))
        self.assertIsNone(self.capacity_request().json()['reserved_bytes'])
        self.config.write_text(self.config.read_text().replace('worker_gib = 4','worker_gib = 3'))
        with patch.object(self.m, 'storage_ledger_trusted', return_value=False):
            self.assertIsNone(self.m.storage_reserved(self.path, self.inst, self.layout, self.config.read_text()))

    def test_real_ledger_trust_sidecars_and_cross_instance(self):
        self.capacity_fixture()
        with patch.object(self.m.pwd,'getpwnam',return_value=SimpleNamespace(pw_uid=os.getuid())):
            self.assertTrue(self.m.storage_ledger_trusted(self.path,self.layout))
            sidecar=Path(str(self.path)+'-wal')
            os.chmod(sidecar,0o666)
            self.assertFalse(self.m.storage_ledger_trusted(self.path,self.layout))
            os.chmod(sidecar,0o660)
            with patch.object(self.m.grp,'getgrnam',return_value=SimpleNamespace(gr_gid=os.getgid()+1)):
                self.assertFalse(self.m.storage_ledger_trusted(self.path,self.layout))
                os.chmod(self.state,0o700); os.chmod(self.path.parent,0o700)
                self.assertFalse(self.m.storage_ledger_trusted(self.path,self.layout))
                for item in (self.path,sidecar,Path(str(self.path)+'-shm')): os.chmod(item,0o600)
                os.chmod(self.state,0o770)
                self.assertFalse(self.m.storage_ledger_trusted(self.path,self.layout))
            os.chmod(self.path.parent,0o770)
            for item in (self.path,sidecar,Path(str(self.path)+'-shm')): os.chmod(item,0o660)
            os.chmod(self.root,0o770)
            self.assertFalse(self.m.storage_ledger_trusted(self.path,self.layout))
            os.chmod(self.root,0o700)
            link=self.root/'extra-link'; os.link(self.path,link)
            self.assertFalse(self.m.storage_ledger_trusted(self.path,self.layout))
            link.unlink()
            self.assertTrue(self.m.storage_ledger_trusted(self.path,self.layout))
            self.assertIsNone(self.m.storage_reserved(self.path,dict(self.inst,unit='swe-supervisor.service'),self.layout,self.config.read_text()))
            self.assertIsNone(self.m.storage_reserved(self.path,self.inst,(self.etc,'unused','other'),self.config.read_text()))

    def test_capacity_rejects_oversized_nul_and_invalid_fields(self):
        conn=self.capacity_fixture()
        self.assertEqual(self.capacity_request().json()['reserved_bytes'],6*2**30)
        # SQL NULL for a separate non-workflow job is distinct from invalid text.
        conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,idem_key,created_at,meta) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     ('other','two','title','goal','[]','mock','queued',None,1,'{}'))
        self.assertEqual(self.capacity_request().json()['reserved_bytes'],6*2**30)
        for table, column, where in [('jobs','id',"id='other'"),('jobs','project',"id='other'"),
                                     ('jobs','idem_key',"id='other'"),('workflow_disk_claims','project','1'),
                                     ('workflow_disk_claims','key','1'),('workflow_disk_claims','nonce','1'),
                                     ('workflow_disk_claims','job','1')]:
            for value in ('é'*129, 'x\0y', 'x'*100000):
                with self.subTest(table=table,column=column,value_len=len(value)):
                    original=conn.execute(f'SELECT {column} FROM {table} WHERE {where}').fetchone()[0]
                    conn.execute(f'UPDATE {table} SET {column}=? WHERE {where}',(value,))
                    self.assertIsNone(self.capacity_request().json()['reserved_bytes'])
                    if table=='jobs' and column=='id':
                        conn.execute('UPDATE jobs SET id=? WHERE id=?',(original,value))
                    else:
                        conn.execute(f'UPDATE {table} SET {column}=? WHERE {where}',(original,))
        self.assertEqual(self.capacity_request().json()['reserved_bytes'],6*2**30)
        conn.execute("UPDATE workflow_disk_claims SET bytes=?",('x'*100000,))
        self.assertIsNone(self.capacity_request().json()['reserved_bytes'])
        conn.execute("UPDATE workflow_disk_claims SET bytes=?",(6*2**30,))
        self.assertEqual(self.capacity_request().json()['reserved_bytes'],6*2**30)

    def test_capacity_job_count_and_metadata_byte_bounds(self):
        conn=self.capacity_fixture()
        conn.execute('BEGIN')
        conn.executemany("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,idem_key,created_at,meta) VALUES (?,?,?,?,?,?,?,?,?,?)",
                         ((f'other-{i}','two','title','goal','[]','mock','queued',None,1,'{}') for i in range(4095)))
        conn.execute('COMMIT')
        self.assertEqual(self.capacity_request().json()['reserved_bytes'],6*2**30)
        conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,idem_key,created_at,meta) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     ('one-too-many','two','title','goal','[]','mock','queued',None,1,'{}'))
        self.assertIsNone(self.capacity_request().json()['reserved_bytes'])
        conn.execute("DELETE FROM jobs WHERE id='one-too-many'")
        conn.execute("UPDATE jobs SET meta=? WHERE id='other-0'",(json.dumps({'data':'é'*8192},ensure_ascii=False),))
        self.assertIsNone(self.capacity_request().json()['reserved_bytes'])
        conn.execute("UPDATE jobs SET meta='{}' WHERE id='other-0'")
        self.assertEqual(self.capacity_request().json()['reserved_bytes'],6*2**30)

    def test_capacity_split_device_matches_producer_refusal(self):
        conn=self.capacity_fixture()
        from proctor import common, disk_capacity
        self.assertEqual(self.capacity_request().json()['reserved_bytes'],6*2**30)
        real_stat=os.stat
        class OtherDevice:
            def __init__(self, wrapped): self.wrapped=wrapped
            def __getattr__(self, name):
                return self.wrapped.st_dev+1 if name=='st_dev' else getattr(self.wrapped,name)
        def split_stat(path, *args, **kwargs):
            result=real_stat(path,*args,**kwargs)
            return OtherDevice(result) if Path(path)==self.state else result
        with patch.object(os,'stat',side_effect=split_stat), patch.object(common,'STATE',self.state):
            with self.assertRaises(disk_capacity.CapacityError):
                disk_capacity._verify_ledger(conn)
            self.assertIsNone(self.capacity_request().json()['reserved_bytes'])
        self.assertEqual(self.capacity_request().json()['reserved_bytes'],6*2**30)

    def test_case_variant_release_table_is_unknown(self):
        conn=self.capacity_fixture()
        self.assertEqual(self.capacity_request().json()['reserved_bytes'],6*2**30)
        conn.execute('CREATE TABLE Workflow_Disk_Releases(job TEXT)')
        self.assertIsNone(self.capacity_request().json()['reserved_bytes'])

    def test_unverified_runtime_does_not_open_capacity_ledger(self):
        self.capacity_fixture()
        with patch.object(self.m,'discover',return_value=(self.path,self.inst)), \
             patch.object(self.m,'installation',return_value=self.layout), \
             patch.object(self.m,'trusted_workflow_stat',return_value=True), \
             patch.object(self.m,'storage_runtime',return_value=False), \
             patch.object(self.m,'storage_reserved') as reserve:
            self.assertIsNone(self.client.get('/storage?instance=fixture').json()['reserved_bytes'])
            reserve.assert_not_called()
