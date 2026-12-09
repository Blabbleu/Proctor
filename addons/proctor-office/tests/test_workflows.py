import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]

class Workflows(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location('workflows_api', ROOT/'dashboard/plugin_api.py')
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        app = FastAPI(); app.include_router(self.m.router)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_inspects_registered_definition_using_real_cli(self):
        import json, os, shutil, sqlite3, subprocess, sys, tempfile
        from contextlib import closing
        source = ROOT.parents[1]
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); etc = root/'etc'; state = root/'state'
            shutil.copytree(source/'config', etc)
            proj = etc/'projects/example'; cfg = proj/'project.toml'
            cfg.write_text(cfg.read_text() + '\n[roles.backend]\nbrief="orchestrator.md"\npaths=["src/*"]\n')
            wf = proj/'workflows'; wf.mkdir()
            shutil.copyfile(source/'tests/fixtures/workflow-diamond.json', wf/'diamond.json')
            (state/'db').mkdir(parents=True)
            db = state/'db/proctor.db'
            with closing(sqlite3.connect(db)) as c:
                schema=(source/'proctor/db.py').read_text().split('SCHEMA = """',1)[1].split('"""',1)[0]
                c.executescript(schema); c.commit()
            before = db.read_bytes()
            inst = {'key':'fixture','unit':'proctor-supervisor.service','status':'running'}
            def invoke(fd, layout):
                env=dict(os.environ, PROCTOR_ETC=str(etc), PROCTOR_STATE=str(state))
                p=subprocess.run([sys.executable,'-m','proctor.cli','--json','workflow','status',f'/proc/self/fd/{fd}'],cwd=source,env=env,pass_fds=(fd,),capture_output=True,timeout=10)
                self.assertEqual(p.returncode,0,p.stderr.decode());return p.stdout
            with patch.object(self.m,'discover',return_value=(db,inst)), patch.object(self.m,'installation',return_value=(etc,'unused','unused')), patch.object(self.m,'workflow_runtime',return_value=True), patch.object(self.m,'workflow_status',side_effect=invoke), patch.object(self.m,'trusted_workflow_stat',return_value=True):
                r=self.client.get('/workflows',params={'instance':'fixture'})
                self.assertEqual(r.status_code,200,r.text); result=r.json()
                self.assertTrue(result['supported'],result); self.assertFalse(result['can_advance'])
                item,=result['workflows']; self.assertEqual(item['id'],'diamond'); self.assertEqual(item['project'],'example')
                self.assertEqual(len(item['definition_sha256']),64); self.assertEqual(item['nodes'][0]['eligibility'],'eligible')
                self.assertNotIn('goal',r.text); self.assertNotIn('accept',r.text)
                self.assertEqual(db.read_bytes(),before)
                (wf/'link.json').symlink_to(wf/'diamond.json')
                self.assertEqual(len(self.client.get('/workflows',params={'instance':'fixture'}).json()['workflows']),1)

    def test_untrusted_entries_and_oversized_definitions_are_rejected(self):
        import os, tempfile
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'safe').write_text('{}'); (root/'link').symlink_to(root/'safe')
            (root/'sub').mkdir(); (root/'sub-link').symlink_to(root/'sub',target_is_directory=True)
            fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
            self.addCleanup(os.close,fd)
            with patch.object(self.m,'trusted_workflow_stat',return_value=True):
                for name,isdirectory in [('link',False),('sub-link',True)]:
                    with self.assertRaises(OSError): self.m.workflow_open(fd,name,isdirectory)
                (root/'huge').write_bytes(b'x'*131073)
                large=self.m.workflow_open(fd,'huge')
                try:
                    with self.assertRaises(ValueError): self.m.workflow_item('app','huge',large,None)
                finally: os.close(large)
                (root/'dupe').write_text('{"project":"app","project":"other"}')
                dupe=self.m.workflow_open(fd,'dupe')
                try:
                    with self.assertRaises(ValueError): self.m.workflow_item('app','dupe',dupe,None)
                finally: os.close(dupe)
            st=(root/'safe').stat()
            with patch.object(self.m.os,'geteuid',return_value=0):
                if st.st_uid!=0: self.assertFalse(self.m.trusted_workflow_stat(st))

    def test_runtime_accepts_trusted_namespace_package(self):
        import os, tempfile, time
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for name in ('supervisor.py', 'cli.py', 'workflow.py'):
                (root/name).write_text('pass')
            original_read_bytes = Path.read_bytes
            original_read_text = Path.read_text
            def read_bytes(p):
                if str(p).endswith('/cmdline'):
                    return b'/usr/bin/python3\0/opt/proctor/proctor/supervisor.py\0'
                if str(p).endswith('/environ'):
                    return b'HOME=/var/lib/proctor\0'
                return original_read_bytes(p)
            def read_text(p, *args, **kwargs):
                if str(p).endswith('/stat'):
                    return '123 (python) ' + ' '.join(['0']*19 + ['0'])
                if str(p) == '/proc/uptime': return '0 0'
                return original_read_text(p, *args, **kwargs)
            original_stat = os.stat
            def fake_stat(path, *args, **kwargs):
                if str(path) == '/proc/123': return SimpleNamespace(st_uid=123)
                return original_stat(path, *args, **kwargs)
            inst = {'unit':'proctor-supervisor.service','status':'running'}
            layout = (Path('/etc/proctor'),'/usr/local/bin/proctor','proctor')
            with patch.object(self.m.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout='MainPID=123')), \
                 patch.object(self.m.os,'stat',side_effect=fake_stat), \
                 patch.object(self.m.pwd,'getpwnam',return_value=SimpleNamespace(pw_uid=123)), \
                 patch.object(Path,'read_bytes',read_bytes), patch.object(Path,'read_text',read_text), \
                 patch.object(self.m,'workflow_root',side_effect=lambda _:os.open(root,os.O_RDONLY|os.O_DIRECTORY)), \
                 patch.object(self.m,'trusted_workflow_stat',return_value=True), \
                 patch.object(self.m,'workflow_command',return_value=b'status'), \
                 patch.object(self.m.time,'time',return_value=time.time()+10):
                self.assertTrue(self.m.workflow_runtime(Path('/var/lib/proctor/db/proctor.db'),inst,layout))
                def denied(p):
                    if str(p).endswith('/environ'): raise PermissionError('ptrace denied')
                    return read_bytes(p)
                with patch.object(Path,'read_bytes',denied), patch.object(self.m,'workflow_command') as command:
                    self.assertFalse(self.m.workflow_runtime(Path('/var/lib/proctor/db/proctor.db'),inst,layout))
                    command.assert_not_called()

    def test_package_change_after_supervisor_start_fails_closed(self):
        import os, tempfile, time
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/'cli.py').write_text('pass')
            fd=os.open(d,os.O_RDONLY|os.O_DIRECTORY)
            try:
                with patch.object(self.m,'trusted_workflow_stat',return_value=True):
                    with self.assertRaises(ValueError): self.m.workflow_package_trusted(fd,time.time())
                    self.m.workflow_package_trusted(fd,time.time()+10)
            finally: os.close(fd)

    def test_legacy_and_stale_selection_never_inspects_or_advances(self):
        with patch.object(self.m, 'discover', return_value=(Path('/var/lib/swe-pilot/db/swe.db'), {'unit':'swe-supervisor.service','status':'running','key':'legacy'})):
            r = self.client.get('/workflows', params={'instance':'legacy'})
            self.assertEqual(r.status_code, 200)
            self.assertFalse(r.json()['supported'])
            self.assertFalse(r.json()['can_advance'])
            self.assertEqual(r.json()['workflows'], [])
            self.assertEqual(self.client.get('/workflows',params={'instance':'other'}).status_code,409)
            r = self.client.post('/workflows/advance',json={'instance':'legacy','project':'app','id':'a','node':'b','definition_sha256':'0'*64})
            self.assertIn(r.status_code, (403,404,405))
