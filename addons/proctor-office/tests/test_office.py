from contextlib import closing, contextmanager
import importlib.util
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROCTOR_SOURCE = Path(os.environ.get('PROCTOR_SOURCE', ROOT.parents[1]))

@contextmanager
def writable_db(path):
    with closing(sqlite3.connect(path)) as db, db:
        yield db

class Office(unittest.TestCase):
    def test_working_desk_uses_real_role_and_recent_event(self):
        path = ROOT / 'dashboard/plugin_api.py'
        self.assertTrue(path.exists(), 'office snapshot adapter not implemented')
        spec = importlib.util.spec_from_file_location('office_api', path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / 'proctor.db'
            schema = (PROCTOR_SOURCE / 'proctor/db.py').read_text().split('SCHEMA = """', 1)[1].split('"""', 1)[0]
            with writable_db(db) as c:
                c.executescript(schema)
                c.execute('INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at,meta) VALUES(?,?,?,?,?,?,?,?,?)', ('j1','demo','Fix layout','private goal','[]','codex','implementing',1,'{"role":"frontend"}'))
                c.execute('INSERT INTO events(job_id,ts,kind,msg) VALUES(?,?,?,?)', ('j1',2,'launch','private payload'))
            data = module.snapshot(db)
            desk, = data['active']
            self.assertEqual((desk['department'],desk['role'],desk['events']), ('Engineering','frontend',[{'ts':2,'kind':'launch'}]))
            self.assertNotIn('private',str(data))
            with writable_db(db) as c:
                c.execute("UPDATE jobs SET state='ready_for_review'")
            fresh = module.snapshot(db)
            self.assertFalse(fresh['active'])
            self.assertEqual(fresh['recent'][0]['state'], 'ready_for_review')

    def test_service_selection_ignores_stale_database_and_pins_view(self):
        spec=importlib.util.spec_from_file_location('office_api',ROOT/'dashboard/plugin_api.py');assert spec and spec.loader
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
        self.assertTrue(hasattr(m,'resolve_instance'),'missing live instance discovery')
        with tempfile.TemporaryDirectory() as tmp:
            a,b=Path(tmp)/'proctor.db',Path(tmp)/'swe.db';a.touch();b.touch()
            units=[('proctor-supervisor.service',a),('swe-supervisor.service',b)]
            path,info=m.resolve_instance(units,{'swe-supervisor.service':(True,b)},None)
            self.assertEqual(path,b);self.assertEqual(info['status'],'running');self.assertEqual(info['unit'],'swe-supervisor.service')
            path,info2=m.resolve_instance(units,{},None);self.assertEqual(path,a);self.assertEqual(info2['status'],'stored');self.assertNotEqual(info['key'],info2['key'])
            path,info3=m.resolve_instance(units,{'swe-supervisor.service':(True,b)},a);self.assertEqual(path,a);self.assertEqual(info3['status'],'stored')
            a.unlink();b.unlink();path,info=m.resolve_instance(units,{},None);self.assertIsNone(path);self.assertEqual(info['status'],'not-detected')

    def test_selected_job_log_and_usage(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from unittest.mock import patch
        spec=importlib.util.spec_from_file_location('office_api', ROOT/'dashboard/plugin_api.py')
        assert spec and spec.loader
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        app=FastAPI();app.include_router(module.router);client=TestClient(app)
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'store.db'
            with writable_db(db) as c:
                schema=(PROCTOR_SOURCE/'proctor/db.py').read_text().split('SCHEMA = """',1)[1].split('"""',1)[0];c.executescript(schema)
                for jid in ('a','b'):
                    c.execute('INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at,model) VALUES(?,?,?,?,?,?,?,?,?)',(jid,'app','Fix layout','secret goal','[]','codex','implementing',1,'assigned'))
                for k in range(52):
                    c.execute('INSERT INTO events(job_id,ts,kind,msg,data) VALUES(?,?,?,?,?)',('a',k,'state','stage '+str(k) if k!=51 else 'Authorization: Bearer ***','private data'))
                c.execute('INSERT INTO events(job_id,ts,kind,msg) VALUES(?,?,?,?)',('b',4,'launch','other job'))
                for jid,model,cost,path in [('a','actual',.1,'/v1/responses'),('a','judge',.2,'/review'),('b','other',50,'/review')]:
                    c.execute('INSERT INTO usage(job_id,attempt_id,ts,day,model,path,input,output,cost_usd,reserved_usd) VALUES(?,?,?,?,?,?,?,?,?,?)',(jid,'x',2,'d',model,path,10,5,cost,100))
            with patch.object(module,'discover',return_value=(db,{'key':'fixture'})):
                self.assertEqual(client.get('/jobs/a?instance=old').status_code,409)
                r=client.get('/jobs/a');self.assertEqual(r.status_code,200);v=r.json()
                self.assertEqual(v['job']['model'],'assigned');self.assertAlmostEqual(v['usage']['cost_usd'],.3);self.assertEqual(v['usage']['requests'],2);self.assertEqual(v['usage']['input'],20)
                self.assertEqual({(m['model'],m['lane']) for m in v['models']},{('actual','worker'),('judge','review')})
                self.assertEqual(len(v['events']),50);self.assertEqual(v['events'][1]['message'],'stage 50');self.assertNotIn('secret-example',r.text);self.assertNotIn('other job',r.text);self.assertNotIn('private data',r.text)
                older=client.get('/jobs/a',params={'before':v['older_before']}).json();self.assertEqual(len(older['events']),2);self.assertIsNone(older['older_before']);self.assertEqual(client.get('/jobs/absent').status_code,404)
                with writable_db(db) as c:c.execute("DELETE FROM usage WHERE job_id='a'")
                self.assertIsNone(client.get('/jobs/a').json()['usage']['cost_usd'])