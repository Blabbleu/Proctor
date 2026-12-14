"""Offline workflow integration; supervisor validation rows are simulated, not Docker evidence."""
from contextlib import closing
import json
import os
import pwd
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


class DiamondIntegration(unittest.TestCase):
    @unittest.skipIf(os.geteuid() == 0, 'the registered repository owner must be non-root')
    def test_cli_diamond_landing_and_serial_capacity(self):
        from proctor import broker, common, db, orch
        repo_owner = pwd.getpwuid(os.geteuid()).pw_name

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = root / 'source'
            repo.mkdir()

            def git(*args):
                return subprocess.check_output(['git', '-C', str(repo), *args], text=True).strip()

            git('init', '-q', '-b', 'main')
            git('config', 'user.name', 'Test')
            git('config', 'user.email', 'test@example.invalid')
            (repo / 'base').write_text('base\n')
            git('add', 'base')
            git('commit', '-qm', 'base')
            etc, state = root / 'etc', root / 'state'
            shutil.copytree(ROOT / 'config', etc)
            project = etc / 'projects/example/project.toml'
            project.write_text(f'''id = "example"
name = "Example"
enabled = true
base_branch = "main"
[[checks]]
name = "unit"
command = "true"
required = true
[source]
path = {json.dumps(str(repo))}
owner = {json.dumps(repo_owner)}
[harness]
default = "mock"
allowed = ["mock"]
models = []
[publish]
local_branch = true
remote_push = false
draft_pr = false
[orchestrator]
enabled = true
merge = "audit"
push = false
brief = "orchestrator.md"
max_tasks_per_day = 8
max_open_reviews = 1
day_gap_hours = 0
[roles.backend]
brief = "orchestrator.md"
paths = ["*"]
''')
            (state / 'db').mkdir(parents=True)
            database = state / 'db/proctor.db'
            with closing(sqlite3.connect(database)) as conn:
                db.init(conn)
            env = dict(os.environ, PROCTOR_ETC=str(etc), PROCTOR_STATE=str(state), PYTHONDONTWRITEBYTECODE='1')
            definition = ROOT / 'tests/fixtures/workflow-diamond.json'

            def cli(action, node=None, ok=True):
                before = git('rev-parse', 'refs/heads/main')
                commits = git('cat-file', '--batch-all-objects', '--batch-check=%(objecttype)').splitlines().count('commit')
                cmd = [sys.executable, '-m', 'proctor.cli', '--json', 'workflow', action, str(definition)]
                if node:
                    cmd.append(node)
                result = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)
                self.assertEqual(git('rev-parse', 'refs/heads/main'), before, 'workflow CLI must not merge')
                self.assertEqual(git('cat-file', '--batch-all-objects', '--batch-check=%(objecttype)').splitlines().count('commit'), commits,
                                 'workflow CLI must not create commits')
                if ok:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    return json.loads(result.stdout)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                return result.stderr

            def row(jid):
                with closing(sqlite3.connect(database)) as conn:
                    conn.row_factory = sqlite3.Row
                    return dict(conn.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone())

            def guard(jid, candidates):
                self.assertEqual(json.loads(row(jid)['meta'])['workflow_base_guard']['candidates'], candidates)

            def candidate(jid, name, passed=True):
                # Simulate a supervisor publishing its actual candidate and check row.
                base = git('rev-parse', 'main')
                git('checkout', '-q', '--detach', base)
                (repo / name).write_text(name + '\n')
                git('add', name)
                git('commit', '-qm', name)
                sha = git('rev-parse', 'HEAD')
                git('branch', f'proctor/{jid}', sha)
                git('checkout', '-q', 'main')
                with mock.patch.object(common, "ETC", etc):
                    registered = common.load_project("example")
                attempt = f"{jid}-a1"
                spec_dir = state / "jobs" / jid / "in"
                spec_dir.mkdir(parents=True, exist_ok=True)
                pin = {"role": "backend", "role_checks": registered["roles"]["backend"].get("checks", []),
                       "stage": "validate-r1", "commit": sha, "round": 1, "job": jid}
                (spec_dir / "checks-validate-r1.json").write_text(json.dumps({"prepare": registered["prepare"], "checks": registered["checks"], "pin": pin}))
                with closing(sqlite3.connect(database)) as conn, conn:
                    conn.execute("INSERT INTO attempts(id,job_id,seq,round,kind,started_at,ended_at,status,exit_code) VALUES (?,?,?,?,?,?,?,?,?)", (attempt,jid,1,1,"repair",1,2,"done",0))
                    conn.execute("UPDATE jobs SET state=?, base_branch=?, base_commit=?, candidate_commit=?, round=?, publication=?, attempt_seq=?, current_attempt=? WHERE id=?",
                                 ("ready_for_review", "main", base, sha, 1, json.dumps({"branch": f"proctor/{jid}", "local": "created"}), 1, attempt, jid))
                    conn.execute('INSERT INTO checks(job_id,stage,name,command,required,commit_sha,exit_code,status,ts) VALUES (?,?,?,?,?,?,?,?,?)',
                                 (jid, 'validate-r1', 'unit', 'true', 1, sha, 0 if passed else 1, 'pass' if passed else 'fail', time.time()))
                return sha

            def land(jid):
                # The handler normally runs as root and uses runuser; this test already
                # runs as the registered owner, so only that privilege drop is replaced.
                def owner_git(owner, path, *args, stdout=None, timeout=300, check=True):
                    self.assertEqual(owner, repo_owner)
                    return subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', '-C', path, *args], stdout=stdout or subprocess.PIPE,
                                          stderr=subprocess.PIPE, timeout=timeout, check=check, text=stdout is None)
                payload = {'project': 'example', 'job_id': jid}
                with mock.patch.object(common, 'ETC', etc), mock.patch.object(common, 'STATE', state), \
                     mock.patch.object(broker, 'owner_git', side_effect=owner_git):
                    conn = sqlite3.connect(database, isolation_level=None)
                    conn.row_factory = sqlite3.Row
                    try:
                        result = broker.handle_merge(conn, {}, payload)
                        self.assertTrue(result['merged'], result)
                        self.assertEqual(result['project'], 'example')
                        self.assertEqual(result['base_branch'], 'main')
                        self.assertEqual(result['candidate_commit'], db.job(conn, jid)['candidate_commit'])
                        conn.execute('INSERT INTO requests(kind,job_id,payload,status,created_at,result) VALUES (?,?,?,?,?,?)',
                                     ('merge', jid, json.dumps(payload), 'done', time.time(), json.dumps(result)))
                        with orch.Store('example').locked() as st:
                            orch.mark_handled(st, db.job(conn, jid), 'merged', 'fixture merge', base_after=result['base_after'])
                    finally:
                        conn.close()

            root_job = cli('advance', 'foundation')['id']
            guard(root_job, [])
            self.assertIn('dependency', cli('advance', 'left', ok=False).lower())
            self.assertEqual({n['id']: n['eligibility'] for n in cli('status')['nodes']}['left'], 'blocked')
            foundation = candidate(root_job, 'foundation', passed=False)
            cli('advance', 'left', ok=False)  # checked failure and not yet merged
            with self.assertRaises(orch.OrchError):
                land(root_job)  # failed required validation cannot land
            with closing(sqlite3.connect(database)) as conn, conn:
                conn.execute("UPDATE checks SET status='pass', exit_code=0 WHERE job_id=?", (root_job,))
            land(root_job)
            # Corrupt the synthetic proof after landing to exercise dependency refusal.
            with closing(sqlite3.connect(database)) as conn, conn:
                conn.execute("UPDATE checks SET status='fail', exit_code=1 WHERE job_id=?", (root_job,))
            self.assertIn('check', cli('advance', 'left', ok=False).lower())  # merged, but required check failed
            with closing(sqlite3.connect(database)) as conn, conn:
                conn.execute("UPDATE checks SET status='pass', exit_code=0 WHERE job_id=?", (root_job,))
            status = {n['id']: n for n in cli('status')['nodes']}
            self.assertEqual(status['left']['eligibility'], 'eligible')
            self.assertEqual(status['right']['eligibility'], 'eligible')
            self.assertEqual(status['join']['eligibility'], 'blocked')
            left_job = cli('advance', 'left')['id']
            guard(left_job, [foundation])
            self.assertIn('active job', cli('advance', 'right', ok=False).lower())  # normal serial cap
            left = candidate(left_job, 'left')
            self.assertIn('open review', cli('advance', 'right', ok=False).lower())
            cli('advance', 'join', ok=False)
            land(left_job)
            cli('advance', 'join', ok=False)  # only one direct parent landed
            right_job = cli('advance', 'right')['id']
            guard(right_job, [foundation])
            right = candidate(right_job, 'right')
            cli('advance', 'join', ok=False)  # right is checked but unmerged
            land(right_job)
            join_job = cli('advance', 'join')['id']
            guard(join_job, [left, right])
            self.assertEqual(cli('advance', 'join')['id'], join_job)
            with closing(sqlite3.connect(database)) as conn, conn:
                self.assertEqual(conn.execute('SELECT count(*) FROM jobs').fetchone()[0], 4)
            self.assertEqual(git('rev-parse', 'main'), right)
            self.assertEqual(set(git('ls-tree', '--name-only', right).splitlines()),
                             {'base', 'foundation', 'left', 'right'})
