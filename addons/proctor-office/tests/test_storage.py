import importlib.util
import os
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
        self.root = Path(tempfile.mkdtemp())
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
