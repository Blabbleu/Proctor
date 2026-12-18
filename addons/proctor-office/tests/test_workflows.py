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
        import hashlib, json, os, shutil, sqlite3, subprocess, sys, tempfile
        from contextlib import closing
        source = ROOT.parents[1]
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); etc = root/'etc'; state = root/'state'
            shutil.copytree(source/'config', etc)
            proj = etc/'projects/example'; cfg = proj/'project.toml'
            cfg.write_text(cfg.read_text() + '\n[roles.backend]\nbrief="orchestrator.md"\npaths=["src/*"]\n')
            wf = proj/'workflows'; wf.mkdir()
            definition=json.loads((source/'tests/fixtures/workflow-diamond.json').read_text())
            pin=hashlib.sha256((source/'skills/manifest.json').read_bytes()).hexdigest()
            definition['skill_manifest_sha256']=pin
            (wf/'diamond.json').write_text(json.dumps(definition))
            digest=hashlib.sha256(json.dumps(definition,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()).hexdigest()
            (state/'db').mkdir(parents=True)
            db = state/'db/proctor.db'
            with closing(sqlite3.connect(db)) as c:
                schema=(source/'proctor/db.py').read_text().split('SCHEMA = """',1)[1].split('"""',1)[0]
                c.executescript(schema)
                c.execute('INSERT INTO jobs (id,project,title,goal,acceptance,harness,state,idem_key,created_at,meta) VALUES (?,?,?,?,?,?,?,?,?,?)',
                          ('synthetic-job','example','synthetic','synthetic','[]','mock','queued',f'workflow-{digest}-foundation',1,json.dumps({'workflow_skill_manifest_sha256':pin,'private':'SYNTHETIC_PRIVATE_CONTENT'})))
                c.commit()
            planner=state/'orch/example'; planner.mkdir(parents=True)
            (planner/'.lock').touch()
            policy=json.dumps({'start_gib':25,'floor_gib':10,'worker_gib':3,'validation_gib':2,'integration_gib':1},sort_keys=True,separators=(',',':'))
            planner_file=planner/'state.json'
            planner_file.write_text(json.dumps({'enabled_at':1,'workflow_capacity_waits':{f'workflow-{digest}-foundation':policy,f'workflow-{digest}-left':policy}}))
            planner_before=planner_file.read_bytes(); planner_entries=set(planner.iterdir())
            before = db.read_bytes()
            inst = {'key':'fixture','unit':'proctor-supervisor.service','status':'running'}
            def invoke(fd, layout):
                env=dict(os.environ, PROCTOR_ETC=str(etc), PROCTOR_STATE=str(state))
                p=subprocess.run([sys.executable,'-B','-m','proctor.cli','--json','workflow','status',f'/proc/self/fd/{fd}'],cwd=source,env=env,pass_fds=(fd,),capture_output=True,timeout=10)
                self.assertEqual(p.returncode,0,p.stderr.decode());return p.stdout
            with patch.object(self.m,'discover',return_value=(db,inst)), patch.object(self.m,'installation',return_value=(etc,'unused','unused')), patch.object(self.m,'workflow_runtime',return_value=True), patch.object(self.m,'workflow_status',side_effect=invoke), patch.object(self.m,'trusted_workflow_stat',return_value=True):
                fd=os.open(wf/'diamond.json',os.O_RDONLY)
                try: cli=json.loads(invoke(fd,None))
                finally: os.close(fd)
                cli_nodes={n['id']:n for n in cli['nodes']}
                self.assertEqual(cli['definition_sha256'],digest)
                self.assertIs(cli_nodes['left']['capacity_wait'],True); self.assertEqual(cli_nodes['left']['eligibility'],'blocked')
                self.assertIs(cli_nodes['right']['capacity_wait'],False)
                r=self.client.get('/workflows',params={'instance':'fixture'})
                self.assertEqual(r.status_code,200,r.text); result=r.json()
                self.assertTrue(result['supported'],result); self.assertFalse(result['can_advance'])
                item,=result['workflows']; self.assertEqual(item['id'],'diamond'); self.assertEqual(item['project'],'example')
                self.assertEqual(item['definition_sha256'],digest); self.assertEqual(item['nodes'][0]['eligibility'],'submitted')
                nodes={n['id']:n for n in item['nodes']}
                self.assertIs(nodes['foundation']['capacity_wait'],True)
                self.assertEqual(nodes['foundation']['job_id'],'synthetic-job')
                self.assertIs(nodes['left']['capacity_wait'],True)
                self.assertEqual(nodes['left']['eligibility'],'blocked'); self.assertTrue(nodes['left']['reason']); self.assertIsNone(nodes['left']['job_id'])
                self.assertIs(nodes['right']['capacity_wait'],False)
                self.assertNotIn('workflow_capacity_waits',r.text); self.assertNotIn('start_gib',r.text); self.assertNotIn(policy,r.text)
                self.assertEqual(self.client.get('/workflows',params={'instance':'wrong'}).status_code,409)
                self.assertEqual(planner_file.read_bytes(),planner_before); self.assertEqual(set(planner.iterdir()),planner_entries)
                identity=item['skill_identity']
                self.assertEqual(identity,{'declared_sha256':pin,'checkout':{'version':json.loads((source/'skills/manifest.json').read_text())['version'],'manifest_sha256':pin},'comparison':'match','job_metadata':{'foundation':'match','left':'not_submitted','right':'not_submitted','join':'not_submitted'}})
                self.assertNotIn('goal',r.text); self.assertNotIn('accept',r.text); self.assertNotIn('SYNTHETIC_PRIVATE_CONTENT',r.text)
                self.assertNotIn(str(root),r.text)
                self.assertIn(self.client.post('/workflows/advance',json={}).status_code,(404,405))
                self.assertEqual(db.read_bytes(),before)
                (wf/'link.json').symlink_to(wf/'diamond.json')
                self.assertEqual(len(self.client.get('/workflows',params={'instance':'fixture'}).json()['workflows']),1)
                def get_item():
                    response=self.client.get('/workflows',params={'instance':'fixture'})
                    self.assertEqual(response.status_code,200,response.text)
                    self.assertNotIn('SYNTHETIC_PRIVATE_CONTENT',response.text)
                    item,=response.json()['workflows']
                    return item
                def without_wait(fd,layout):
                    payload=json.loads(invoke(fd,layout)); del payload['nodes'][0]['capacity_wait']
                    return json.dumps(payload).encode()
                with patch.object(self.m,'workflow_status',side_effect=without_wait):
                    older=get_item()['nodes']
                    self.assertNotIn('capacity_wait',older[0]); self.assertIs(older[1]['capacity_wait'],True)
                def wrong_node(fd,layout):
                    payload=json.loads(invoke(fd,layout)); del payload['skill_identity']; payload['nodes'][1]['id']='other'
                    return json.dumps(payload).encode()
                with patch.object(self.m,'workflow_status',side_effect=wrong_node):
                    self.assertEqual(self.client.get('/workflows',params={'instance':'fixture'}).json()['workflows'],[])
                for malformed in (None,0,1,'true',[],{}):
                    def invalid_wait(fd,layout):
                        payload=json.loads(invoke(fd,layout)); payload['nodes'][1]['capacity_wait']=malformed
                        return json.dumps(payload).encode()
                    with self.subTest(capacity_wait=malformed), patch.object(self.m,'workflow_status',side_effect=invalid_wait):
                        bad=self.client.get('/workflows',params={'instance':'fixture'}).json()
                        self.assertTrue(bad['supported']); self.assertEqual(bad['workflows'],[]); self.assertFalse(bad['can_advance'])
                def altered(fd,layout,remove=False):
                    payload=json.loads(invoke(fd,layout))
                    if remove: del payload['skill_identity']
                    else: payload['skill_identity']['comparison']='drift'
                    return json.dumps(payload).encode()
                with patch.object(self.m,'workflow_status',side_effect=lambda fd,layout:altered(fd,layout,True)):
                    older=self.client.get('/workflows',params={'instance':'fixture'}).json()
                    self.assertEqual(len(older['workflows']),1); self.assertNotIn('skill_identity',older['workflows'][0])
                with patch.object(self.m,'workflow_status',side_effect=altered):
                    bad_result=self.client.get('/workflows',params={'instance':'fixture'}).json()
                    self.assertTrue(bad_result['supported']); self.assertEqual(bad_result['workflows'],[]); self.assertFalse(bad_result['can_advance'])
                with closing(sqlite3.connect(db)) as c:
                    c.execute('UPDATE jobs SET meta=?',(json.dumps({'workflow_skill_manifest_sha256':'b'*64,'private':'SYNTHETIC_PRIVATE_CONTENT'}),)); c.commit()
                before=db.read_bytes()
                self.assertEqual(get_item()['skill_identity']['job_metadata']['foundation'],'mismatch')
                self.assertEqual(db.read_bytes(),before)
                with closing(sqlite3.connect(db)) as c:
                    c.execute('UPDATE jobs SET meta=?',('{"workflow_skill_manifest_sha256":"'+pin+'","workflow_skill_manifest_sha256":"'+pin+'"}',)); c.commit()
                before=db.read_bytes()
                self.assertEqual(get_item()['skill_identity']['job_metadata']['foundation'],'unverifiable')
                self.assertEqual(db.read_bytes(),before)
                with closing(sqlite3.connect(db)) as c:
                    c.execute('INSERT INTO jobs SELECT id || "-duplicate", project,title,goal,acceptance,harness,model,state,step,reason,idem_key,created_at,started_at,deadline,finished_at,base_branch,base_commit,candidate_commit,round,infra_retries,attempt_seq,current_attempt,session_id,phase_container,phase_started_at,phase_deadline,kill_reason,cancel_requested,notify,retry_of,image,failure_sig,publication,meta FROM jobs WHERE id=?',('synthetic-job',)); c.commit()
                before=db.read_bytes(); ambiguous=get_item()
                self.assertEqual(ambiguous['nodes'][0]['eligibility'],'ambiguous')
                self.assertIsNone(ambiguous['nodes'][0]['job_id'])
                self.assertEqual(ambiguous['skill_identity']['job_metadata']['foundation'],'unverifiable')
                self.assertEqual(db.read_bytes(),before)
                definition['skill_manifest_sha256']='b'*64
                (wf/'diamond.json').write_text(json.dumps(definition))
                changed=get_item(); drift=changed['skill_identity']
                self.assertTrue(all(n['capacity_wait'] is False for n in changed['nodes']))
                self.assertEqual(drift['comparison'],'drift'); self.assertEqual(drift['checkout']['manifest_sha256'],pin)
                self.assertTrue(all(v=='not_submitted' for v in drift['job_metadata'].values()))
                del definition['skill_manifest_sha256']
                (wf/'diamond.json').write_text(json.dumps(definition))
                unpinned=get_item()['skill_identity']
                self.assertIsNone(unpinned['declared_sha256']); self.assertEqual(unpinned['comparison'],'unpinned')
                self.assertTrue(all(v=='not_applicable' for v in unpinned['job_metadata'].values()))
                self.assertEqual(db.read_bytes(),before)
                definition['skill_manifest_sha256']=pin
                (wf/'diamond.json').write_text(json.dumps(definition))
                with closing(sqlite3.connect(db)) as c:
                    c.execute('DELETE FROM jobs'); c.commit()
                before=db.read_bytes()
                eligible=get_item()['nodes'][0]
                self.assertEqual((eligible['eligibility'],eligible['reason'],eligible['job_id']),('eligible',None,None))
                self.assertIs(eligible['capacity_wait'],True)
                self.assertEqual(db.read_bytes(),before)
                self.assertEqual(planner_file.read_bytes(),planner_before); self.assertEqual(set(planner.iterdir()),planner_entries)

    def test_skill_identity_is_allowlisted_and_consistent(self):
        import copy, hashlib, json, os, tempfile
        pin='a'*64
        definition={'project':'example','skill_manifest_sha256':pin,'nodes':[{'id':'first','role':'backend','depends_on':[]}]}
        digest=hashlib.sha256(json.dumps(definition,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()).hexdigest()
        data={'project':'example','definition_sha256':digest,'nodes':[{'id':'first','role':'backend','depends_on':[],'eligibility':'submitted','reason':None,'job':{'id':'job'}}],
              'skill_identity':{'declared_sha256':pin,'checkout':{'version':'1.2.3','manifest_sha256':pin,'extra':'SYNTHETIC_PRIVATE_CONTENT'},'comparison':'match','job_metadata':{'first':'match'},'extra':'SYNTHETIC_PRIVATE_CONTENT'}}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'definition.json'; path.write_text(json.dumps(definition))
            def inspect(payload):
                fd=os.open(path,os.O_RDONLY)
                try:
                    with patch.object(self.m,'workflow_status',return_value=payload):
                        return self.m.workflow_item('example','demo',fd,None)
                finally: os.close(fd)
            result=inspect(json.dumps(data).encode())
            self.assertEqual(result['skill_identity'],{'declared_sha256':pin,'checkout':{'version':'1.2.3','manifest_sha256':pin},'comparison':'match','job_metadata':{'first':'match'}})
            self.assertNotIn('SYNTHETIC_PRIVATE_CONTENT',json.dumps(result))
            for comparison,checkout,status in [('drift',{'version':'2.3.4','manifest_sha256':'b'*64},'mismatch'),('unverifiable',None,'unverifiable')]:
                good=copy.deepcopy(data); good['skill_identity'].update(comparison=comparison,checkout=checkout,job_metadata={'first':status})
                self.assertEqual(inspect(json.dumps(good).encode())['skill_identity']['comparison'],comparison)
            old=copy.deepcopy(data); del old['skill_identity']
            self.assertNotIn('skill_identity',inspect(json.dumps(old).encode()))
            cases=[]
            def bad(change):
                item=copy.deepcopy(data); change(item); cases.append(item)
            bad(lambda x:x['skill_identity'].update(declared_sha256='b'*64))
            bad(lambda x:x['skill_identity'].pop('declared_sha256'))
            bad(lambda x:x.update(skill_identity=None))
            bad(lambda x:x['skill_identity'].pop('checkout'))
            bad(lambda x:x['skill_identity'].update(comparison='drift'))
            bad(lambda x:x['skill_identity'].update(comparison='match',checkout=None))
            bad(lambda x:x['skill_identity']['checkout'].update(version='1'*65+'.2.3'))
            bad(lambda x:x['skill_identity']['checkout'].update(version='1.2.3/private'))
            bad(lambda x:x['skill_identity']['checkout'].update(manifest_sha256='A'*64))
            bad(lambda x:x['skill_identity']['job_metadata'].update(first='not_submitted'))
            bad(lambda x:x['skill_identity']['job_metadata'].update(other='match'))
            bad(lambda x:x['skill_identity']['job_metadata'].clear())
            bad(lambda x:x['nodes'][0].update(id='other'))
            bad(lambda x:x['nodes'][0].update(role='other'))
            bad(lambda x:x['nodes'][0].update(depends_on=['other']))
            bad(lambda x:x['nodes'][0].update(job=None))
            bad(lambda x:x['nodes'][0].update(eligibility='ambiguous'))
            bad(lambda x:x['nodes'][0].update(eligibility='blocked'))
            for item in cases:
                with self.subTest(item=item), self.assertRaises(ValueError): inspect(json.dumps(item).encode())
            duplicate=json.dumps(data).replace('"comparison": "match"','"comparison": "match", "comparison": "drift"')
            with self.assertRaises(ValueError): inspect(duplicate.encode())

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

    def test_legacy_plan_http_read_only_and_instance_pinning(self):
        import json, os, sqlite3, tempfile
        with tempfile.TemporaryDirectory(dir=Path.home()) as tmp:
            root=Path(tmp); projects=root/'projects'; wf=projects/'example'/'workflows'; wf.mkdir(parents=True)
            (wf.parent/'project.toml').write_text('id="example"\n[roles.backend]\n')
            (wf/'plan.json').write_text(json.dumps({'project':'example','nodes':[{'id':'first','role':'backend','title':'Fixture','goal':'A disposable example goal','accept':['Verify the example fixture'],'depends_on':[]}]}))
            db=root/'swe.db'
            from contextlib import closing
            with closing(sqlite3.connect(db)) as conn:
                conn.execute('CREATE TABLE jobs (id TEXT)'); conn.commit()
            before=db.read_bytes(); inst={'unit':'swe-supervisor.service','status':'running','key':'legacy'}
            with patch.object(self.m,'discover',return_value=(Path('/var/lib/swe-pilot/db/swe.db'),inst)), \
                 patch.object(self.m.legacy_workflows,'_PROJECTS',projects), \
                 patch.object(self.m.legacy_workflows,'_TRUSTED_UID',os.geteuid()), \
                 patch.object(self.m.sqlite3,'connect',side_effect=AssertionError('legacy workflow GET must not open a ledger')):
                r=self.client.get('/workflows',params={'instance':'legacy'}); self.assertEqual(r.status_code,200)
                result=r.json(); self.assertTrue(result['supported']); self.assertEqual(result['mode'],'plan-only')
                self.assertFalse(result['can_advance']); self.assertIn('unsupported',result['reason'])
                node=result['workflows'][0]['nodes'][0]; self.assertEqual(node['role'],'backend'); self.assertEqual(node['eligibility'],'plan-only'); self.assertIsNone(node['job_id']); self.assertNotIn('capacity_wait',node)
                self.assertEqual(self.client.get('/workflows',params={'instance':'stale'}).status_code,409)
                self.assertIn(self.client.post('/workflows/advance',json={}).status_code,(404,405))
                self.assertEqual(before,db.read_bytes())
                (wf/'plan.json').unlink()
                empty=self.client.get('/workflows',params={'instance':'legacy'}).json()
                self.assertTrue(empty['supported']); self.assertEqual(empty['workflows'],[]); self.assertEqual(empty['mode'],'plan-only'); self.assertIn('unsupported',empty['reason'])
                wf.chmod(0o777)
                self.assertFalse(self.client.get('/workflows',params={'instance':'legacy'}).json()['supported'])

    def test_packaged_dashboard_loads_by_file_and_package_name(self):
        import importlib, shutil, sys, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            package=Path(tmp)/'office_package'; package.mkdir()
            (package/'__init__.py').write_text('')
            shutil.copytree(ROOT/'dashboard',package/'dashboard',ignore=shutil.ignore_patterns('__pycache__'))
            (package/'dashboard/__init__.py').write_text('')
            path=package/'dashboard/plugin_api.py'
            spec=importlib.util.spec_from_file_location('standalone_packaged_api',path)
            module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
            self.assertTrue(callable(module.legacy_workflows.inspect_registered))
            with patch.object(sys,'path',[tmp]+sys.path):
                package_api=importlib.import_module('office_package.dashboard.plugin_api')
                self.assertTrue(callable(package_api.legacy_workflows.inspect_registered))
            for name in list(sys.modules):
                if name == 'office_package' or name.startswith('office_package.'):
                    del sys.modules[name]

    def test_instance_switch_during_legacy_read_is_rejected(self):
        path=Path('/var/lib/swe-pilot/db/swe.db')
        old={'unit':'swe-supervisor.service','status':'running','key':'old'}
        new={'unit':'swe-supervisor.service','status':'running','key':'new'}
        with patch.object(self.m,'discover',side_effect=[(path,old),(path,new)]), \
             patch.object(self.m.legacy_workflows,'inspect_registered',return_value={'supported':True,'workflows':[],'can_advance':False}):
            self.assertEqual(self.client.get('/workflows',params={'instance':'old'}).status_code,409)

    def test_legacy_selection_must_be_running_and_canonical(self):
        for path,status in [(Path('/var/lib/swe-pilot/db/swe.db'),'stored'),(Path('/tmp/other.db'),'running')]:
            with self.subTest(path=path,status=status), patch.object(self.m,'discover',return_value=(path,{'unit':'swe-supervisor.service','status':status,'key':'legacy'})), patch.object(self.m.legacy_workflows,'inspect_registered') as inspect:
                result=self.client.get('/workflows',params={'instance':'legacy'}).json()
                self.assertFalse(result['supported']); inspect.assert_not_called()
