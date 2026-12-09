import json
import os
import pwd
import time
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args], text=True).strip()


class DependencyProofTests(unittest.TestCase):
    def setUp(self):
        global db, orch, workflow
        from proctor import db, orch, workflow
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        git(self.repo, 'init', '-q', '-b', 'main')
        git(self.repo, 'config', 'user.name', 'Test')
        git(self.repo, 'config', 'user.email', 'test@example.com')
        (self.repo / 'file').write_text('base')
        git(self.repo, 'add', 'file')
        git(self.repo, 'commit', '-qm', 'base')
        self.base = git(self.repo, 'rev-parse', 'HEAD')
        (self.repo / 'file').write_text('candidate')
        git(self.repo, 'commit', '-qam', 'candidate')
        self.sha = git(self.repo, 'rev-parse', 'HEAD')
        self.conn = sqlite3.connect(':memory:')
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(db.SCHEMA)
        self.addCleanup(self.conn.close)
        self.project = {'id': 'demo', 'base_branch': 'main', 'source': {'owner': pwd.getpwuid(os.getuid()).pw_name, 'path': str(self.repo)}, 'checks': [{'name': 'unit', 'command': 'run tests', 'required': True}, {'name': 'lint', 'command': 'lint', 'required': False}], 'roles': {'dev': {'checks': ['lint']}}}
        self.node = {'id': 'first', 'role': 'dev', 'title': 'First task', 'goal': 'Implement the first task', 'accept': ['All tests are passing'], 'depends_on': []}
        self.definition = {'project': 'demo', 'nodes': [self.node, {'id': 'second', 'role': 'dev', 'title': 'Second task', 'goal': 'Implement the second task', 'accept': ['All tests are passing'], 'depends_on': ['first']}]}
        self.state = {'submitted': [{'job': 'job1', 'ts': 100.0}], 'handled': {'job1': {'outcome': 'merged', 'base_after': self.sha}}}
        meta = {'origin': 'orchestrator', 'role': 'dev', 'workflow_reservation': 'a' * 64, 'workflow_lane': 'main'}
        self.conn.execute('INSERT INTO jobs(id, project, title, goal, acceptance, harness, state, idem_key, created_at, base_branch, base_commit, candidate_commit, round, meta) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)', ('job1', 'demo', self.node['title'], self.node['goal'], json.dumps(self.node['accept']), 'mock', 'ready_for_review', workflow.node_key(workflow.definition_hash(self.definition), 'first'), 100, 'main', self.base, self.sha, 1, json.dumps(meta)))
        for name, command, required in [('unit', 'run tests', 1), ('lint', 'lint', 1)]:
            self.conn.execute('INSERT INTO checks(job_id,stage,name,command,required,commit_sha,exit_code,status,ts) VALUES (?,?,?,?,?,?,?,?,?)', ('job1', 'validate-r1', name, command, required, self.sha, 0, 'pass', 100))
        self.merge_receipt('job1', self.sha)
        self.ts = time.time()
        self.state['submitted'][0]['ts'] = self.ts
        self.account('job1', self.node)

    def merge_receipt(self, job, candidate):
        result = {'project': 'demo', 'base_branch': 'main', 'candidate_commit': candidate, 'merged': True, 'base_after': self.sha}
        self.conn.execute('INSERT INTO requests(kind,job_id,payload,status,created_at,result) VALUES (?,?,?,?,?,?)', ('merge', job, json.dumps({'project': 'demo', 'job_id': job}), 'done', 100, json.dumps(result)))

    def account(self, job, node):
        from proctor import workflow_recovery as r
        r.receipts(self.conn)
        key = workflow.node_key(workflow.definition_hash(self.definition), node['id'])
        self.conn.execute('INSERT INTO workflow_accounting_receipts VALUES (?,?,?,?,?,?,?)', ('demo', key, job, self.ts, 'main', r.payload(node['title'],node['goal'],node['accept'],node['role']), 'a'*64))

    def collect(self, node='second'):
        from proctor.dependency_proof import collect
        return collect(self.conn, self.project, self.state, self.definition, node)

    def test_success_and_root(self):
        self.assertEqual(self.collect(), [self.sha])
        self.assertEqual(self.collect('first'), [])

    def test_refuses_bad_evidence(self):
        cases = [
            ("UPDATE jobs SET state='held'", ()),
            ("UPDATE jobs SET candidate_commit=?", ('bad',)),
            ("DELETE FROM checks WHERE name='unit'", ()),
            ("UPDATE checks SET commit_sha=? WHERE name='lint'", (self.base,)),
            ("UPDATE checks SET command='swapped' WHERE name='unit'", ()),
            ("UPDATE requests SET status='pending'", ()),
            ("UPDATE requests SET payload=?", (json.dumps({'project': 'other', 'job_id': 'job1'}),)),
            ("UPDATE requests SET result=?", (json.dumps({'merged': True, 'base_after': self.base}),)),
            ("DELETE FROM requests", ()),
            ("UPDATE requests SET result=json_set(result,'$.candidate_commit',?)", (self.base,)),
            ("DELETE FROM workflow_accounting_receipts", ()),
            ("UPDATE jobs SET base_branch='wrong'", ()),
            ("UPDATE jobs SET goal='different'", ()),
            ("UPDATE checks SET exit_code=1 WHERE name='unit'", ()),
            ("UPDATE checks SET stage='validate-r0' WHERE name='unit'", ()),
            ("INSERT INTO checks(job_id,stage,name,command,required,commit_sha,exit_code,status,ts) SELECT job_id,stage,name,command,required,commit_sha,exit_code,status,ts FROM checks WHERE name='unit'", ()),
            ("INSERT INTO checks(job_id,stage,name,command,required,commit_sha,exit_code,status,ts) VALUES ('job1','baseline','extra','x',1,'x',0,'pass',100)", ()),
        ]
        for sql, params in cases:
            with self.subTest(sql=sql):
                self.conn.execute('SAVEPOINT test')
                self.conn.execute(sql, params)
                with self.assertRaises(orch.OrchError):
                    self.collect()
                self.conn.execute('ROLLBACK TO test')
                self.conn.execute('RELEASE test')

    def test_state_and_policy_refusals(self):
        import copy
        changes = [
            lambda: self.state.update(workflow_pending={}),
            lambda: self.state.update(submitted=[]),
            lambda: self.state['submitted'].append(dict(self.state['submitted'][0])),
            lambda: self.state['handled']['job1'].update(outcome='kept'),
            lambda: self.state['handled']['job1'].update(base_after=self.base),
            lambda: self.project.update(checks=[]),
            lambda: self.project['checks'][0].update(command='new command'),
        ]
        for change in changes:
            with self.subTest(change=change):
                state, project = copy.deepcopy(self.state), copy.deepcopy(self.project)
                change()
                with self.assertRaises(orch.OrchError):
                    self.collect()
                self.state, self.project = state, project

    def test_git_replacement_cannot_fake_ancestry(self):
        git(self.repo, 'checkout', '-q', '--detach', self.base)
        (self.repo / 'file').write_text('unrelated')
        git(self.repo, 'commit', '-qam', 'unrelated')
        other = git(self.repo, 'rev-parse', 'HEAD')
        git(self.repo, 'replace', other, self.sha)
        git(self.repo, 'branch', '-f', 'main', other)
        with self.assertRaises(orch.OrchError):
            self.collect()

    def test_direct_dependency_order(self):
        import copy
        second = copy.deepcopy(self.node)
        second.update(id='another', title='Another task', goal='Implement another task')
        self.definition['nodes'].insert(1, second)
        self.definition['nodes'][-1]['depends_on'] = ['another', 'first']
        digest = workflow.definition_hash(self.definition)
        self.conn.execute('UPDATE jobs SET idem_key=?', (workflow.node_key(digest, 'first'),))
        self.conn.execute('INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,idem_key,created_at,base_branch,base_commit,candidate_commit,round,meta) SELECT ?,project,?,?,acceptance,harness,state,?,created_at,base_branch,base_commit,candidate_commit,round,meta FROM jobs WHERE id=?', ('job2', second['title'], second['goal'], workflow.node_key(digest, 'another'), 'job1'))
        self.conn.execute("INSERT INTO checks(job_id,stage,name,command,required,commit_sha,exit_code,status,ts) SELECT 'job2',stage,name,command,required,commit_sha,exit_code,status,ts FROM checks WHERE job_id='job1'")
        self.merge_receipt('job2', self.base)
        self.conn.execute('DELETE FROM workflow_accounting_receipts')
        self.account('job1', self.node)
        self.account('job2', second)
        self.state['submitted'].append({'job': 'job2', 'ts': self.ts})
        self.state['handled']['job2'] = {'outcome': 'merged', 'base_after': self.sha}
        # Different valid candidates make order observable.
        self.conn.execute("UPDATE jobs SET candidate_commit=? WHERE id='job2'", (self.base,))
        self.conn.execute("UPDATE checks SET commit_sha=? WHERE job_id='job2'", (self.base,))
        self.assertEqual(self.collect(), [self.base, self.sha])

    def test_read_only_and_unknown_node(self):
        before = self.conn.total_changes
        state = json.dumps(self.state, sort_keys=True)
        self.assertEqual(self.collect(), [self.sha])
        self.assertEqual(self.conn.total_changes, before)
        self.assertEqual(json.dumps(self.state, sort_keys=True), state)
        with self.assertRaises(orch.OrchError):
            self.collect('unknown')
