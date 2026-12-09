import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


class WorkflowCliTests(unittest.TestCase):
    def test_interrupted_after_admission_blocks_all_orchestrator_submissions(self):
        from proctor import common, db, orch, workflow
        definition = workflow.read_definition(ROOT / 'tests/fixtures/workflow-diamond.json')
        key = workflow.node_key(workflow.definition_hash(definition), 'foundation')
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            shutil.copytree(ROOT / 'config', root / 'etc')
            project = root / 'etc/projects/example/project.toml'
            project.write_text(project.read_text().replace('enabled = false', 'enabled = true') +
                               '\n[roles.backend]\nbrief = "orchestrator.md"\npaths = ["src/*"]\n')
            state = root / 'state'
            state.mkdir()
            conn = sqlite3.connect(':memory:', isolation_level=None)
            conn.row_factory = sqlite3.Row
            self.addCleanup(conn.close)
            db.init(conn)
            ns = argparse.Namespace(project='example', title='Foundation', goal='Implement the shared foundation',
                                    accept=['Foundation tests pass'], role='backend', harness=None, model=None,
                                    mock='good', force=False, json=True, workflow_key=key, workflow_definition=definition, workflow_node='foundation')
            original = orch.submit_as_orchestrator
            def interrupted(*args):
                original(*args)
                raise RuntimeError('simulated process interruption after admission')
            with mock.patch.object(common, 'ETC', root / 'etc'), mock.patch.object(common, 'STATE', state):
                with mock.patch.object(orch, 'submit_as_orchestrator', side_effect=interrupted):
                    with self.assertRaisesRegex(RuntimeError, 'simulated process interruption'):
                        orch.cmd_submit(ns, conn)
                self.assertEqual(conn.execute('select count(*) from jobs').fetchone()[0], 1)
                saved = orch.Store('example').snapshot(init=False)
                self.assertEqual(saved['workflow_pending']['key'], key)
                with self.assertRaisesRegex(orch.OrchError, 'reconciliation'):
                    orch.cmd_submit(ns, conn)
                ns.workflow_key = None
                with self.assertRaisesRegex(orch.OrchError, 'reconciliation'):
                    orch.cmd_submit(ns, conn)
                self.assertEqual(conn.execute('select count(*) from jobs').fetchone()[0], 1)

    def test_advance_admits_one_node_and_duplicate_returns_same_job(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            shutil.copytree(ROOT / 'config', root / 'etc')
            project = root / 'etc/projects/example/project.toml'
            project.write_text(project.read_text().replace('enabled = false', 'enabled = true') +
                               '\n[roles.backend]\nbrief = "orchestrator.md"\npaths = ["src/*"]\n')
            state = root / 'state'
            (state / 'db').mkdir(parents=True)
            from proctor import db
            with closing(sqlite3.connect(state / 'db/proctor.db')) as conn:
                db.init(conn)
            env = dict(os.environ, PROCTOR_ETC=str(root / 'etc'), PROCTOR_STATE=str(state))
            fixture = ROOT / 'tests/fixtures/workflow-diamond.json'
            cmd = [sys.executable, '-m', 'proctor.cli', '--json', 'workflow', 'advance', str(fixture), 'foundation']
            first = subprocess.run(cmd, cwd=ROOT, env=env, text=True, capture_output=True)
            self.assertEqual(first.returncode, 0, first.stderr)
            second = subprocess.run(cmd, cwd=ROOT, env=env, text=True, capture_output=True)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(json.loads(first.stdout)['id'], json.loads(second.stdout)['id'])
            status_cmd = [sys.executable, '-m', 'proctor.cli', '--json', 'workflow', 'status', str(fixture)]
            status = subprocess.run(status_cmd, cwd=ROOT, env=env, text=True, capture_output=True)
            self.assertEqual(status.returncode, 0, status.stderr)
            nodes = json.loads(status.stdout)['nodes']
            self.assertEqual(nodes[0]['eligibility'], 'submitted')
            self.assertEqual(nodes[0]['job']['id'], json.loads(first.stdout)['id'])
            self.assertEqual(nodes[0]['job']['state'], 'queued')
            self.assertEqual(nodes[0]['job']['checks'], [])
            with closing(sqlite3.connect(state / 'db/proctor.db')) as conn:
                conn.execute("UPDATE jobs SET state='failed' WHERE id=?", (nodes[0]['job']['id'],))
                conn.commit()
            retry = subprocess.run([sys.executable, '-m', 'proctor.cli', 'retry', nodes[0]['job']['id']],
                                   cwd=ROOT, env=env, text=True, capture_output=True)
            self.assertNotEqual(retry.returncode, 0, 'generic retry must not strip workflow admission evidence')
            self.assertIn('workflow', retry.stderr)
            blocked = subprocess.run(cmd[:-1] + ['left'], cwd=ROOT, env=env, text=True, capture_output=True)
            self.assertNotEqual(blocked.returncode, 0)
            self.assertIn('dependency evidence', blocked.stderr)
            with closing(sqlite3.connect(state / 'db/proctor.db')) as conn:
                self.assertEqual(conn.execute('select count(*) from jobs').fetchone()[0], 1)

    def test_preview_and_status_are_read_only_and_validate_registered_roles(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            shutil.copytree(ROOT / 'config', root / 'etc')
            project = root / 'etc/projects/example/project.toml'
            project.write_text(project.read_text() + '\n[roles.backend]\nbrief = "orchestrator.md"\npaths = ["src/*"]\n')
            state = root / 'state'
            (state / 'db').mkdir(parents=True)
            from proctor import db
            with closing(sqlite3.connect(state / 'db/proctor.db')) as conn:
                db.init(conn)
            env = dict(os.environ, PROCTOR_ETC=str(root / 'etc'), PROCTOR_STATE=str(state))
            fixture = ROOT / 'tests/fixtures/workflow-diamond.json'
            def invoke(action):
                result = subprocess.run([sys.executable, '-m', 'proctor.cli', '--json', 'workflow', action, str(fixture)],
                                        cwd=ROOT, env=env, text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                return result
            preview = json.loads(invoke('preview').stdout)
            status = json.loads(invoke('status').stdout)
            self.assertEqual(preview['definition_sha256'], status['definition_sha256'])
            self.assertEqual([n['id'] for n in status['nodes'] if n['eligibility'] == 'eligible'], ['foundation'])
            self.assertEqual([n['id'] for n in status['nodes'] if n['eligibility'] == 'blocked'], ['left', 'right', 'join'])
            self.assertTrue(all(n['job'] is None for n in status['nodes']))
            self.assertIn('dependency eligibility only', status['notice'])
            self.assertFalse((state / 'orch').exists())
