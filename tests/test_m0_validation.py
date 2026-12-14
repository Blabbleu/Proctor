import copy, json, sqlite3, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from proctor import supervisor

class Evidence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.s = supervisor.Supervisor.__new__(supervisor.Supervisor)
        self.s.conn = sqlite3.connect(':memory:', isolation_level=None); self.addCleanup(self.s.conn.close)
        self.s.conn.execute('CREATE TABLE checks (job_id,stage,name,command,required,commit_sha,exit_code,duration,status,log_path,ts)')
        self.s.conn.execute("CREATE TABLE attempts (id,job_id,seq,round,kind,status,exit_code,ended_at)")
        self.s.jdir = lambda _: Path(self.tmp.name)
        self.project = {'prepare': [], 'checks': [{'name':'unit','command':'true','required':True}], 'roles': {}}
        self.job = {'id':'job','round':0,'candidate_commit':'a'*40,'base_commit':'b'*40,'meta':'{}','attempt_seq':0,'current_attempt':None}
        self.stage='validate-r0'; root=Path(self.tmp.name)
        self.pin_policy()
        self.out=root/'out'/self.stage
        self.report={'commit':'a'*40,'prepare_ok':True,'prepare':[], 'checks':[{'name':'unit','command':'true','required':True,'status':'pass','exit':0,'seconds':1,'log':'logs/unit.log'}]}
    def pin_policy(self):
        self.job.update(attempt_seq=0, current_attempt=None)
        self.s.checks_spec(self.job, self.project, self.stage)
        self.job.update(attempt_seq=1, current_attempt='job-a1')
        self.s.conn.execute("DELETE FROM attempts WHERE id=?", ('job-a1',))
        self.s.conn.execute("INSERT INTO attempts VALUES (?,?,?,?,?,?,?,?)", ('job-a1','job',1,0,self.stage,'ok',0,1))
        logs=Path(self.tmp.name)/'out'/self.stage/'logs'
        for c in self.project['checks']:
            (logs/(c['name']+'.log')).write_text('ok')
    def invoke(self, report=None, rc=0):
        (self.out/'checks.json').write_text(json.dumps(report or self.report))
        with patch.object(self.s,'ev'), patch.object(self.s,'upd') as upd:
            self.s.after_validate(self.job,self.project,rc)
            return upd
    def test_valid_report_advances(self):
        self.assertTrue(self.invoke().called)
        self.assertEqual(self.s.conn.execute('select count(*) from checks').fetchone()[0],1)
    def test_bad_reports_never_persist(self):
        for kind in ('missing','wrongsha','command','required','exit','nonzero'):
            with self.subTest(kind=kind):
                r=copy.deepcopy(self.report); rc=0
                if kind=='missing': r['checks']=[]
                if kind=='wrongsha': r['commit']='c'*40
                if kind=='command': r['checks'][0]['command']='false'
                if kind=='required': r['checks'][0]['required']=False
                if kind=='exit': r['checks'][0]['exit']=1
                if kind=='nonzero': rc=1
                with self.assertRaises((supervisor.Blocked, ValueError, RuntimeError)):
                    self.invoke(r,rc)
                self.assertEqual(self.s.conn.execute('select count(*) from checks').fetchone()[0],0)

    def test_duplicate_keys_rejected(self):
        path=self.out/'checks.json'; path.write_text('{"commit":"bad",'+json.dumps(self.report)[1:])
        with self.assertRaises(supervisor.Blocked):
            self.s.collect_checks_for_project(self.job,self.stage,self.job['candidate_commit'],self.project)
        self.assertEqual(self.s.conn.execute('select count(*) from checks').fetchone()[0],0)

    def test_infra_failure_even_optional_or_preexisting(self):
        self.project['checks'][0]['required']=False
        self.pin_policy()
        self.report['checks'][0].update(required=False,status='timeout',exit=124)
        with self.assertRaises(supervisor.Blocked): self.invoke()
        self.assertEqual(self.s.conn.execute('select count(*) from checks').fetchone()[0],0)

    def test_required_baseline_failure_cannot_be_waived(self):
        self.job.update(meta=json.dumps({'baseline':{'unit':'fail'}}), harness='mock', failure_sig=None, deadline=99999999999)
        self.project['limits']={'repair_rounds':0}
        self.report['checks'][0].update(status='fail',exit=1)
        with self.assertRaises(supervisor.Blocked) as err: self.invoke()
        self.assertEqual(err.exception.state,'failed')

    def test_empty_configured_checks_is_valid(self):
        self.project['checks']=[]; self.report['checks']=[]
        self.pin_policy()
        self.assertTrue(self.invoke().called)

    def test_atomic_database_rollback(self):
        self.project['checks'].append({'name':'beta','command':'true','required':True})
        self.report['checks'].append({'name':'beta','command':'true','required':True,'status':'pass','exit':0,'seconds':1,'log':'logs/beta.log'})
        (self.out/'logs/beta.log').write_text('ok')
        self.pin_policy()
        self.s.conn.execute("CREATE TRIGGER nope BEFORE INSERT ON checks WHEN NEW.name='beta' BEGIN SELECT RAISE(ABORT,'fail'); END")
        with self.assertRaises(sqlite3.IntegrityError): self.invoke()
        self.assertEqual(self.s.conn.execute('select count(*) from checks').fetchone()[0],0)

    def test_role_required_failed_check_never_waived(self):
        self.job.update(meta=json.dumps({'role':'dev','baseline':{'unit':'fail'}}), harness='mock', failure_sig=None, deadline=99999999999)
        self.project['roles']={'dev':{'checks':['unit']}}
        self.project['limits']={'repair_rounds':0}
        self.project['checks'][0]['required']=False
        self.report['checks'][0].update(required=False,status='fail',exit=1)
        pin={'role':'dev','role_checks':['unit'],'stage':self.stage,'commit':'a'*40,'round':0,'job':'job'}
        self.pin_policy()
        with self.assertRaises(supervisor.Blocked) as err: self.invoke()
        self.assertEqual(err.exception.state,'failed')

    def test_role_change_after_launch_is_rejected(self):
        self.job['meta']=json.dumps({'role':'dev'})
        self.project['roles']={'dev':{'checks':['unit']}}
        with self.assertRaises(supervisor.Blocked): self.invoke()
        self.assertEqual(self.s.conn.execute('select count(*) from checks').fetchone()[0],0)

    def test_lab_override_keeps_same_collect_signature(self):
        import inspect
        from proctor.lab_supervisor import LabSupervisor
        self.assertEqual(inspect.signature(supervisor.Supervisor.collect_checks), inspect.signature(LabSupervisor.collect_checks))

    def test_launch_spec_has_exact_runner_schema_and_separate_pin(self):
        self.job.update(attempt_seq=0, current_attempt=None)
        self.s.checks_spec(self.job, self.project, self.stage)
        data=json.loads((Path(self.tmp.name)/"in"/("checks-"+self.stage+".json")).read_text())
        self.assertEqual(data, {"prepare":self.project["prepare"],"checks":self.project["checks"]})
        self.assertTrue((Path(self.tmp.name)/"check-pins"/(self.stage+".json")).is_file())

    def test_attempt_changed_is_rejected(self):
        self.job.update(attempt_seq=0, current_attempt=None)
        self.s.checks_spec(self.job, self.project, self.stage)
        (self.out/"logs/unit.log").write_text("ok")
        self.job.update(attempt_seq=2, current_attempt="job-a2")
        with self.assertRaises(supervisor.Blocked): self.invoke()
        self.assertEqual(self.s.conn.execute("select count(*) from checks").fetchone()[0],0)

    def test_unrecorded_attempt_is_rejected(self):
        self.s.conn.execute("DELETE FROM attempts WHERE id=?", ('job-a1',))
        with self.assertRaises(supervisor.Blocked): self.invoke()
        self.assertEqual(self.s.conn.execute("select count(*) from checks").fetchone()[0],0)

    def test_launch_spec_tampering_is_rejected(self):
        path=Path(self.tmp.name)/"in"/("checks-"+self.stage+".json")
        spec=json.loads(path.read_text()); spec["checks"][0]["command"]="false"; path.write_text(json.dumps(spec))
        with self.assertRaises(supervisor.Blocked): self.invoke()
        self.assertEqual(self.s.conn.execute("select count(*) from checks").fetchone()[0],0)

    def test_attempt_status_is_checked(self):
        self.s.conn.execute("UPDATE attempts SET status=? WHERE id=?", ("running","job-a1"))
        with self.assertRaises(supervisor.Blocked): self.invoke()
        self.assertEqual(self.s.conn.execute("select count(*) from checks").fetchone()[0],0)
