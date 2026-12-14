import json
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from proctor import db, orch, broker


class MergeSafety(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:')
        self.c.row_factory = sqlite3.Row
        self.c.executescript(db.SCHEMA)
        self.addCleanup(self.c.close)
        self.sha = 'a' * 40
        self.p: dict = {'id':'demo', 'base_branch':'main', 'source':{'owner':'nobody','path':'/unused'},
                  'data':{'lock':False}, 'protected_paths':[],
                  'checks':[{'name':'unit','command':'unit','required':True}, {'name':'lint','command':'lint','required':False}],
                  'roles':{'dev':{'checks':['lint']}},
                  'orchestrator':{'merge':'audit','approval_paths':[], 'approval_checks':[], 'review':True}}
        meta = {'role':'dev','review':{'candidate_commit':self.sha,'verdict':'approve','model':'other'}}
        self.c.execute('INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at,round,candidate_commit,base_commit,publication,meta) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)', ('j1214-abc123','demo','t','g','[]','mock','ready_for_review',1,1,self.sha,'b'*40,json.dumps({'branch':'proctor/j1214-abc123','local':'created'}),json.dumps(meta)))
        for n in ('unit','lint'):
            self.c.execute('INSERT INTO checks(job_id,stage,name,command,required,commit_sha,exit_code,status,ts) VALUES (?,?,?,?,?,?,?,?,?)',('j1214-abc123','validate-r1',n,n,1 if n == 'unit' else 0,self.sha,0,'pass',1))
        self.d = {'available':True,'approval_hits':[]}

    def cli(self, approved=None):
        with patch.object(orch,'need_orch',return_value=self.p), patch.object(orch,'diff_summary',return_value=self.d), patch.object(orch,'load_settings',return_value={}), patch.object(orch,'Store') as store, patch.object(orch,'broker_request',side_effect=RuntimeError('reached broker')) as sink:
            store.return_value.snapshot.return_value={'handled':{}}
            store.return_value.read.return_value='Should we approve A7?'
            try:
                orch.cmd_merge(SimpleNamespace(job='j1214-abc123',approved=approved),self.c)
            finally:
                self.reached = sink.called

    def test_positive_independently_reviewed_control(self):
        with self.assertRaisesRegex(RuntimeError,'reached broker'):
            self.cli()
        self.assertTrue(self.reached)

    def test_missing_duplicate_wrong_command_round_sha_and_inconsistent_results(self):
        cases=["DELETE FROM checks WHERE name='unit'", "DELETE FROM checks WHERE name='lint'", "UPDATE checks SET stage='validate-r0' WHERE name='unit'", "UPDATE checks SET command='other' WHERE name='unit'", "UPDATE checks SET commit_sha='bad' WHERE name='unit'", "UPDATE checks SET exit_code=1 WHERE name='unit'", "UPDATE checks SET required=0 WHERE name='unit'", "INSERT INTO checks(job_id,stage,name,command,required,commit_sha,exit_code,status,ts) SELECT job_id,stage,name,command,required,commit_sha,exit_code,status,ts FROM checks WHERE name='unit'"]
        for sql in cases:
            with self.subTest(sql=sql):
                self.c.execute('SAVEPOINT x'); self.c.execute(sql)
                with self.assertRaises(orch.OrchError): self.cli()
                self.assertFalse(self.reached)
                self.c.execute('ROLLBACK TO x'); self.c.execute('RELEASE x')

    def test_free_text_never_approves(self):
        for text in ('Should we approve A7?', 'approve A7', 'A7', '"approve A7"'):
            self.assertFalse(orch.approval_granted(text,'A7'))
        with self.assertRaises(orch.OrchError): self.cli('A7')
        self.assertFalse(self.reached)
        self.d['approval_hits']=['secret']
        with self.assertRaises(orch.OrchError): self.cli()
        self.assertFalse(self.reached)

    def test_script_entrypoint_reaches_same_evidence_gate(self):
        # The installed systemd unit launches broker.py by filename, not -m.
        import runpy
        import sys
        with patch.object(sys, 'path', list(sys.path)):
            handler = runpy.run_path(broker.__file__)['handle_merge']
        self.c.execute("DELETE FROM checks WHERE name='unit'")
        with patch.dict(handler.__globals__, load_project=lambda _: self.p), self.assertRaisesRegex(orch.OrchError, 'required final check'):
            handler(self.c, {}, {'project':'demo', 'job_id':'j1214-abc123'})

    def test_optional_inventory_must_still_match_frozen_candidate(self):
        self.p['roles']['dev']['checks'] = []
        for sql in ("DELETE FROM checks WHERE name='lint'",
                    "UPDATE checks SET commit_sha='stale' WHERE name='lint'",
                    "UPDATE checks SET required=1 WHERE name='lint'",
                    "UPDATE checks SET status='timeout',exit_code=124 WHERE name='lint'"):
            with self.subTest(sql=sql):
                self.c.execute('SAVEPOINT optional')
                self.c.execute(sql)
                try:
                    with self.assertRaises(orch.OrchError): self.cli()
                    self.assertFalse(self.reached)
                finally:
                    self.c.execute('ROLLBACK TO optional')
                    self.c.execute('RELEASE optional')
        self.c.execute("UPDATE checks SET status='fail',exit_code=1 WHERE name='lint'")
        with self.assertRaisesRegex(RuntimeError,'reached broker'): self.cli()

    def test_broker_rechecks_before_mutation(self):
        self.c.execute("DELETE FROM checks WHERE name='unit'")
        with patch.object(broker,'load_project',return_value=self.p), patch.object(orch,'diff_summary',return_value=self.d), patch.object(orch,'load_settings',return_value={}), patch.object(broker,'_rev',side_effect=AssertionError('reached git')):
            with self.assertRaises((orch.OrchError,RuntimeError)):
                broker.handle_merge(self.c,{}, {'project':'demo','job_id':'j1214-abc123'})

    def test_broker_review_and_gates_cannot_be_bypassed(self):
        cases=[('missing review',None,[]),('stale review',{'candidate_commit':'b'*40,'verdict':'approve','model':'other'},[]),('path gated',{'candidate_commit':self.sha,'verdict':'approve','model':'other'},['secret'])]
        for label, review, hits in cases:
            with self.subTest(label=label):
                self.c.execute('UPDATE jobs SET meta=?',(json.dumps({'role':'dev','review':review}),))
                self.p['orchestrator']['approval_paths']=hits
                with patch.object(broker,'load_project',return_value=self.p), patch.object(orch,'diff_summary',side_effect=AssertionError('mirror used')), patch.object(orch,'load_settings',return_value={}), patch.object(broker,'_rev',return_value=self.sha), patch.object(broker,'owner_git',return_value=SimpleNamespace(stdout='secret\0',returncode=0)):
                    with self.assertRaises((orch.OrchError,RuntimeError)):
                        broker.handle_merge(self.c,{}, {'project':'demo','job_id':'j1214-abc123','approved':'A7'})

    def test_broker_positive_and_changed_evidence_under_lock(self):
        from contextlib import contextmanager
        from types import SimpleNamespace
        @contextmanager
        def lock(*args):
            yield None
        def git(owner, repo, *args, **kwargs):
            if args[0] == 'diff':
                return SimpleNamespace(stdout='file\0', returncode=0, stderr='')
            if args[0] == 'symbolic-ref':
                return SimpleNamespace(stdout='refs/heads/main', returncode=0, stderr='')
            return SimpleNamespace(stdout='', returncode=0, stderr='')
        for changed in (False, True):
            with self.subTest(changed=changed):
                calls = []
                def project(_):
                    calls.append(1)
                    if changed and len(calls) == 2:
                        self.c.execute("DELETE FROM checks WHERE name='unit'")
                    return self.p
                self.p['orchestrator'].update(post_merge=[], push=False)
                with patch.object(broker,'load_project',side_effect=project), patch.object(orch,'diff_summary',return_value=self.d), patch.object(orch,'load_settings',return_value={}), patch.object(broker,'data_lock',lock), patch.object(broker,'_rev',side_effect=[self.sha,'b'*40,'b'*40,self.sha]), patch.object(broker,'_is_ancestor',side_effect=[False,True]), patch.object(broker,'owner_git',side_effect=git) as sink:
                    if changed:
                        with self.assertRaises(orch.OrchError):
                            broker.handle_merge(self.c,{}, {'project':'demo','job_id':'j1214-abc123'})
                        self.assertFalse(any(c.args[2] == 'merge' for c in sink.call_args_list))
                    else:
                        result = broker.handle_merge(self.c,{}, {'project':'demo','job_id':'j1214-abc123'})
                        self.assertTrue(result['merged'])
                        self.assertTrue(any(c.args[2] == 'merge' for c in sink.call_args_list))

    def test_gated_optional_check_requires_real_passing_result(self):
        self.p['roles']['dev']['checks'] = []
        self.p['orchestrator']['approval_checks'] = ['lint']
        for sql in ("DELETE FROM checks WHERE name='lint'", "UPDATE checks SET status='fail',exit_code=1 WHERE name='lint'", "UPDATE checks SET command='other' WHERE name='lint'"):
            with self.subTest(sql=sql):
                self.c.execute('SAVEPOINT gate'); self.c.execute(sql)
                with self.assertRaises(orch.OrchError): self.cli()
                self.assertFalse(self.reached)
                self.c.execute('ROLLBACK TO gate'); self.c.execute('RELEASE gate')
        with self.assertRaisesRegex(RuntimeError,'reached broker'): self.cli()

    def test_role_required_failure_cannot_be_excused_by_baseline(self):
        self.c.execute("UPDATE checks SET status='fail',exit_code=1 WHERE name='lint'")
        self.c.execute("INSERT INTO checks(job_id,stage,name,command,required,commit_sha,exit_code,status,ts) VALUES (?,?,?,?,?,?,?,?,?)",('j1214-abc123','baseline','lint','lint',0,'b'*40,1,'fail',1))
        with self.assertRaises(orch.OrchError): self.cli()
        self.assertFalse(self.reached)

    def test_removed_registered_check_rejected(self):
        self.p["checks"] = [self.p["checks"][1]]
        with self.assertRaises(orch.OrchError): self.cli()
        self.assertFalse(self.reached)

    def test_broker_never_calls_mirror_diff(self):
        with patch.object(broker, "load_project", return_value=self.p), patch.object(orch, "diff_summary", side_effect=AssertionError("root mirror git")), patch.object(orch, "load_settings", return_value={}), patch.object(broker, "_rev", side_effect=RuntimeError("owner git reached")):
            with self.assertRaisesRegex(RuntimeError, "owner git reached"):
                broker.handle_merge(self.c, {}, {"project":"demo","job_id":"j1214-abc123"})

    def test_project_drift_prevents_broker_mutation(self):
        import copy
        from contextlib import contextmanager
        @contextmanager
        def lock(*args):
            yield None
        self.p["orchestrator"].update(post_merge=[], push=False)
        for change in ("owner", "path", "base", "checks", "push"):
            with self.subTest(change=change):
                fresh = copy.deepcopy(self.p)
                if change == "owner": fresh["source"]["owner"] = "other"
                elif change == "path": fresh["source"]["path"] = "/other"
                elif change == "base": fresh["base_branch"] = "other"
                elif change == "checks": fresh["checks"] = fresh["checks"][1:]
                else: fresh["orchestrator"]["push"] = True
                with patch.object(broker, "load_project", side_effect=[self.p, fresh]), patch.object(orch, "diff_summary", side_effect=AssertionError("mirror used")), patch.object(orch, "load_settings", return_value={}), patch.object(broker, "data_lock", lock), patch.object(broker, "_rev", side_effect=[self.sha, "b"*40, "b"*40]), patch.object(broker, "_is_ancestor", side_effect=[False,True]), patch.object(broker, "owner_git", return_value=SimpleNamespace(stdout="file\0",returncode=0,stderr="")) as sink:
                    with self.assertRaises(RuntimeError):
                        broker.handle_merge(self.c, {}, {"project":"demo","job_id":"j1214-abc123"})
                    self.assertFalse(any(c.args[2] in ("merge","fetch") for c in sink.call_args_list))
