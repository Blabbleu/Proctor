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

    def test_catalog_history_and_filters(self):
        c=self.client; r=c.get('/console');self.assertEqual(r.status_code,200)
        overview=r.json();self.assertFalse(overview['controls']);self.assertEqual(sum(p['total'] for p in overview['projects']),54)
        self.assertEqual(c.get('/runs',params={'instance':'wrong'}).status_code,409)
        first=c.get('/runs',params={'instance':'fixture','project':'app'}).json(); self.assertEqual(len(first['rows']),40)
        more=c.get('/runs',params={'instance':'fixture','project':'app','before':first['next']}).json()
        self.assertEqual(len({r['id'] for r in first['rows']+more['rows']}),53)
        self.assertEqual(c.get('/runs',params={'instance':'fixture','q':'Task 50','state':'queued'}).json()['rows'][0]['title'],'Task 50')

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
