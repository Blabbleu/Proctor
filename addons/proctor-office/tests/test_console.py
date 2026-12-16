import importlib.util
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
PROCTOR_SOURCE = Path(os.environ.get('PROCTOR_SOURCE', ROOT.parents[1]))

class Console(unittest.TestCase):
    def setUp(self):
        spec=importlib.util.spec_from_file_location('console_api',ROOT/'dashboard/plugin_api.py')
        self.m=importlib.util.module_from_spec(spec); spec.loader.exec_module(self.m)
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'store.db'; self.inst={'key':'fixture','status':'stored','unit':None}
        with closing(sqlite3.connect(self.path)) as db:
            schema=(PROCTOR_SOURCE/'proctor/db.py').read_text().split('SCHEMA = """',1)[1].split('"""',1)[0]; db.executescript(schema)
            for n in range(54):
                db.execute("insert into jobs(id,project,title,goal,acceptance,harness,state,created_at) values(?,?,?,'Test goal','[]','mock',?,?)",(f'j1207-{n:06x}','app' if n else 'old','Task '+str(n),'queued' if n==50 else 'ready_for_review',n))
            db.commit()
        ctx=patch.object(self.m,'discover',return_value=(self.path,self.inst));ctx.start();self.addCleanup(ctx.stop)
        app=FastAPI();app.include_router(self.m.router);self.client=TestClient(app);self.addCleanup(self.client.close)

    def test_authenticated_connected_view_on_wal_fixture(self):
        # This is an explicit test-host boundary, not Hermes authentication.
        # The real router is mounted behind it, as it is behind its host in use.
        from fastapi.responses import JSONResponse
        app=FastAPI()
        @app.middleware('http')
        async def fixture_auth(request, call_next):
            if request.headers.get('X-Fixture-Session') != 'connected':
                return JSONResponse({'detail':'Fixture authentication required'},status_code=401)
            return await call_next(request)
        app.include_router(self.m.router)
        client=TestClient(app);self.addCleanup(client.close)
        headers={'X-Fixture-Session':'connected'}
        etc=Path(self.tmp.name)/'etc'
        for project in ('app','idle'):
            directory=etc/'projects'/project;directory.mkdir(parents=True)
            (directory/'project.toml').write_text('id="'+project+'"\nname="'+project.title()+'"\n')
        layout=(etc,'/nonexistent/fixture-cli','fixture')
        db=sqlite3.connect(self.path)
        self.addCleanup(db.close)
        self.assertEqual(db.execute('PRAGMA journal_mode=WAL').fetchone()[0].lower(),'wal')
        job='j1207-000032';sha='a'*40
        db.execute("UPDATE jobs SET state='implementing',candidate_commit=? WHERE id=?",(sha,job))
        db.execute("INSERT INTO checks(job_id,stage,name,command,required,commit_sha,exit_code,duration,status,ts) VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (job,'validate-r1','unit','private command',1,sha,0,1.25,'pass',100))
        db.commit()
        before=list(db.iterdump())
        with patch.object(self.m,'installation',return_value=layout):
            for url in ('/console','/floor','/runs?instance=fixture','/jobs/'+job+'?instance=fixture'):
                with self.subTest(anonymous=url):
                    self.assertEqual(client.get(url).status_code,401)
            response=client.get('/console',headers=headers)
            self.assertEqual(response.status_code,200,response.text)
            overview=response.json();self.assertEqual(overview['instance']['key'],'fixture')
            projects={p['id']:p for p in overview['projects']}
            self.assertTrue(projects['app']['registered'])
            self.assertTrue(projects['idle']['registered']);self.assertEqual(projects['idle']['total'],0)
            self.assertFalse(overview['controls']);self.assertIsNone(overview['ticket'])
            ids=[];cursor=None
            while True:
                params={'instance':'fixture'}
                if cursor is not None:params['before']=cursor
                response=client.get('/runs',params=params,headers=headers)
                self.assertEqual(response.status_code,200,response.text)
                page=response.json();ids.extend(row['id'] for row in page['rows']);cursor=page['next']
                if cursor is None:break
            self.assertEqual(len(ids),54)
            self.assertEqual(set(ids),{f'j1207-{n:06x}' for n in range(54)})
            response=client.get('/floor',params={'instance':'fixture'},headers=headers)
            self.assertEqual(response.status_code,200,response.text)
            self.assertIn(job,{row['id'] for row in response.json()['active']})
            response=client.get('/jobs/'+job,params={'instance':'fixture'},headers=headers)
            self.assertEqual(response.status_code,200,response.text)
            detail=response.json();self.assertEqual(detail['job']['candidate_commit'],sha)
            self.assertEqual(detail['checks'],[dict(stage='validate-r1',name='unit',status='pass',required=1,exit_code=0,duration=1.25,commit_sha=sha)])
            self.assertNotIn('private command',response.text)
            payload=dict(instance='fixture',project='app',title='Disabled',goal='A valid isolated test goal',accept=['A valid acceptance criterion'],key='12345678-1234-1234-1234-123456789012')
            self.assertEqual(client.post('/actions/submit',json=payload,headers=headers).status_code,403)
            for url in ('/runs','/floor','/jobs/'+job):
                with self.subTest(wrong_instance=url):
                    self.assertEqual(client.get(url,params={'instance':'wrong'},headers=headers).status_code,409)
                with self.subTest(stale_instance=url), patch.object(self.m,'discover',return_value=(self.path,dict(self.inst,key='new-instance'))):
                    self.assertEqual(client.get(url,params={'instance':'fixture'},headers=headers).status_code,409)
        self.assertEqual(list(db.iterdump()),before)

    def test_catalog_history_and_filters(self):
        c=self.client; r=c.get('/console');self.assertEqual(r.status_code,200)
        overview=r.json();self.assertFalse(overview['controls']);self.assertEqual(sum(p['total'] for p in overview['projects']),54)
        self.assertEqual(c.get('/runs',params={'instance':'wrong'}).status_code,409)
        first=c.get('/runs',params={'instance':'fixture','project':'app'}).json(); self.assertEqual(len(first['rows']),40)
        more=c.get('/runs',params={'instance':'fixture','project':'app','before':first['next']}).json()
        self.assertEqual(len({r['id'] for r in first['rows']+more['rows']}),53)
        self.assertEqual(c.get('/runs',params={'instance':'fixture','q':'Task 50','state':'queued'}).json()['rows'][0]['title'],'Task 50')

    def test_runs_projects_bounded_role_and_round_from_stored_ledger(self):
        cases = [
            ('{"role":"research","private":"do-not-return"}', 3, 'research'),
            ('{}', 0, None),
            ('{"role":', 1, None),
            ('{"role":"research","padding":"' + 'x'*20000 + '"}', 2, None),
            ('{"role":"' + 'a'*100 + '"}', 4, None),
            ('{"role":{"nested":"not a role"}}', 5, None),
            ('{"role":["not a role"]}', 6, None),
            ('{"role":42}', 7, None),
            ('{"role":"token=secret"}', 8, None),
        ]
        with closing(sqlite3.connect(self.path)) as db:
            for n,(meta,round_no,_) in enumerate(cases):
                db.execute('UPDATE jobs SET meta=?,round=? WHERE id=?',(meta,round_no,f'j1207-{n:06x}'))
            db.execute('UPDATE jobs SET round=? WHERE id=?',(-1,'j1207-000009'))
            db.execute('UPDATE jobs SET round=? WHERE id=?',(sqlite3.Binary(b'invalid'),'j1207-00000a'))
            db.commit()
        response=self.client.get('/runs',params={'instance':'fixture'})
        self.assertEqual(response.status_code,200,response.text)
        first=response.json(); self.assertEqual(len(first['rows']),40)
        second=self.client.get('/runs',params={'instance':'fixture','before':first['next']}).json()
        self.assertIsNone(second['next'])
        rows={row['id']:row for row in first['rows']+second['rows']}
        self.assertEqual(len(rows),54)
        for n,(_,round_no,role) in enumerate(cases):
            row=rows[f'j1207-{n:06x}']
            self.assertEqual(row['round'],round_no)
            self.assertEqual(row['role'],role)
            self.assertNotIn('meta',row)
        self.assertIsNone(rows['j1207-000009']['round'])
        self.assertIsNone(rows['j1207-00000a']['round'])
        self.assertNotIn('do-not-return',response.text+str(second))

    def test_all_views_omit_malformed_roles_from_stored_ledger(self):
        cases = [
            ('{"role":"research","private":"PRIVATE_MARKER"}', 'research'),
            ('{"role":"backend_2-qa"}', 'backend_2-qa'),
            ('{"role":"' + 'a'*31 + '"}', 'a'*31),
            (r'{"role":"\ud800"}', None),
            (r'{"role":"title\u0000bad"}', None),
            (r'{"role":"title\nfoo"}', None),
            ('{"role":1}', None),
            ('{"role":{"nested":1}}', None),
            ('{"role":"company","role":"title"}', None),
            (r'{"role":"company","\u0072ole":"title"}', None),
            ('{"role":"research","padding":"' + 'x'*20000 + '"}', None),
            ('{"role":"token=secret"}', None),
            ('{"role":"github_pat_abcdefgh"}', None),
            ('{"role":"' + 'a'*32 + '"}', None),
            ('{"role":"Backend"}', None),
            ('{"role":', None),
            ('["research"]', None),
            (sqlite3.Binary(b'{"role":"research"}'), None),
            ('{"role":"research","extra":NaN}', None),
            ('{"role":"résearch"}', None),
        ]
        with closing(sqlite3.connect(self.path)) as db:
            for n,(meta,_) in enumerate(cases):
                db.execute('UPDATE jobs SET meta=?,round=?,state=?,created_at=? WHERE id=?',
                           (meta,n+1,('implementing','queued','ready_for_review')[n%3],1000+n,f'j1207-{n:06x}'))
            db.commit()
        runs=[]; before=None
        while True:
            params={'instance':'fixture'}
            if before is not None: params['before']=before
            response=self.client.get('/runs',params=params)
            self.assertEqual(response.status_code,200,response.text)
            self.assertNotIn('PRIVATE_MARKER',response.text)
            page=response.json();runs.extend(page['rows']);before=page['next']
            if before is None: break
        self.assertEqual(len(runs),54)
        response=self.client.get('/floor',params={'instance':'fixture'})
        self.assertEqual(response.status_code,200,response.text)
        self.assertNotIn('PRIVATE_MARKER',response.text)
        floor=response.json()
        floor_rows={row['id']:row for group in ('active','waiting','recent') for row in floor[group]}
        runs_by_id={row['id']:row for row in runs}
        for n,(_,role) in enumerate(cases):
            job_id=f'j1207-{n:06x}'
            with self.subTest(job_id=job_id):
                response=self.client.get('/jobs/'+job_id,params={'instance':'fixture'})
                self.assertEqual(response.status_code,200,response.text)
                self.assertNotIn('PRIVATE_MARKER',response.text)
                detail=response.json()['job']
                for row in (runs_by_id[job_id],floor_rows[job_id],detail):
                    self.assertEqual(row['role'] or None,role)
                    self.assertEqual(row['round'],n+1)
                    self.assertNotIn('meta',row)
                    self.assertNotIn('role_meta',row)
                if role == 'research' and n % 3 == 0:
                    self.assertEqual(floor_rows[job_id]['department'],'Research')

    def test_metadata_sql_projection_is_byte_bounded(self):
        prefix='{"role":"research","padding":"'
        suffix='"}'
        exact=prefix+'x'*(16384-len(prefix)-len(suffix))+suffix
        too_big=prefix+'é'*(8192)+suffix
        with closing(sqlite3.connect(self.path)) as db:
            for n,meta in enumerate((exact,too_big)):
                db.execute('UPDATE jobs SET meta=? WHERE id=?',(meta,f'j1207-{n:06x}'))
            db.execute("UPDATE jobs SET meta=CAST(? AS TEXT) WHERE id=?",(sqlite3.Binary(b'{"role":"\xff"}'),'j1207-000002'))
            db.execute("UPDATE jobs SET state='implementing',created_at=1000 WHERE id IN ('j1207-000000','j1207-000001','j1207-000002')")
            db.commit()
            values=[db.execute('SELECT '+self.m.ROLE_META_SQL+' FROM jobs WHERE id=?',(f'j1207-{n:06x}',)).fetchone()[0] for n in range(3)]
        self.assertEqual(len(values[0]),16384)
        self.assertIsNone(values[1])
        self.assertEqual(values[2],b'{"role":"\xff"}')
        for n,role in enumerate(('research',None,None)):
            for url in ('/runs','/floor','/jobs/j1207-%06x'%n):
                response=self.client.get(url,params={'instance':'fixture'})
                self.assertEqual(response.status_code,200,response.text)
                payload=response.json()
                if url=='/runs':
                    # These rows are on the second page.
                    response=self.client.get(url,params={'instance':'fixture','before':payload['next']})
                    self.assertEqual(response.status_code,200,response.text)
                    row=next(r for r in response.json()['rows'] if r['id']==f'j1207-{n:06x}')
                elif url=='/floor':
                    row=next(r for r in payload['active'] if r['id']==f'j1207-{n:06x}')
                else:
                    row=payload['job']
                self.assertEqual(row['role'] or None,role)

    def test_controls_and_real_isolated_cli(self):
        from uuid import uuid4
        import os,subprocess,sys
        payload=dict(instance='fixture',project='app',title='Desktop trial',goal='Create an isolated example file',accept=['File is present in the working tree'],key=str(uuid4()))
        self.assertEqual(self.client.post('/actions/submit',json=payload).status_code,403)
        self.assertEqual(self.client.post('/actions/submit',json=dict(payload,instance='old')).status_code,409)
        tmp=Path(self.tmp.name); (tmp/'db').mkdir(); (tmp/'db/proctor.db').hardlink_to(self.path)
        # Point the CLI and API at one disposable SQLite path (including WAL siblings).
        self.path=tmp/'db/proctor.db'; proj=tmp/'projects/app';proj.mkdir(parents=True)
        (proj/'project.toml').write_text('id="app"\n[source]\npath="/srv/test"\nowner="developer"\n[harness]\ndefault="mock"\nallowed=["mock"]\n')
        (tmp/'settings.toml').write_text('[prices]\n'); self.inst['status']='running'
        layout=(tmp,'/usr/local/bin/proctor','proctor')
        def fixture_cli(layout,argv):
            r=subprocess.run([sys.executable,'-m','proctor.cli',*argv],cwd=PROCTOR_SOURCE,env=dict(os.environ,PROCTOR_STATE=str(tmp),PROCTOR_ETC=str(tmp)),capture_output=True,text=True,timeout=25)
            self.assertEqual(r.returncode,0,r.stderr);return r.stdout
        with patch.object(self.m,'discover',return_value=(self.path,self.inst)),patch.object(self.m,'installation',return_value=layout),patch.object(self.m,'can_control',return_value=True),patch.object(self.m,'run_cli',side_effect=fixture_cli):
            payload['ticket']=self.client.get('/console').json()['ticket']
            self.assertEqual(self.client.post('/actions/submit',json=dict(payload,ticket='wrong')).status_code,403)
            r=self.client.post('/actions/submit',json=payload); self.assertEqual(r.status_code,200,r.text);jid=r.json()['id']
            self.assertEqual(self.client.post('/actions/submit',json=payload).json()['id'],jid)
            cancel=dict(instance='fixture',project='app',ticket=payload['ticket'],job=jid)
            self.assertEqual(self.client.post('/actions/cancel',json=dict(cancel,project='wrong')).status_code,409)
            self.assertEqual(self.client.post('/actions/cancel',json=cancel).status_code,200)
            self.assertEqual(self.client.get('/jobs/'+jid).json()['job']['cancel_requested'],1)
