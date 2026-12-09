import argparse
import json
import sqlite3
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from proctor import common, db, orch, workflow

ROOT = Path(__file__).resolve().parents[1]

class RecoveryTests(unittest.TestCase):
    def test_reconcile_recovers_interrupted_admission_once(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            shutil.copytree(ROOT / 'config', root / 'etc')
            project = root / 'etc/projects/example/project.toml'
            project.write_text(project.read_text().replace('enabled = false', 'enabled = true') + '\n[roles.backend]\nbrief = "orchestrator.md"\npaths = ["src/*"]\n')
            state = root / 'state'; state.mkdir()
            conn = sqlite3.connect(':memory:', isolation_level=None); conn.row_factory = sqlite3.Row
            db.init(conn)
            definition = workflow.read_definition(ROOT / 'tests/fixtures/workflow-diamond.json')
            node = definition['nodes'][0]
            ns = argparse.Namespace(project='example', title=node['title'], goal=node['goal'], accept=node['accept'], role=node['role'], harness=None, model=None, mock='good', force=False, json=True, workflow_definition=definition, workflow_node=node['id'], workflow_key=workflow.node_key(workflow.definition_hash(definition), node['id']))
            original = orch.submit_as_orchestrator
            def interrupted(*args):
                original(*args)
                raise RuntimeError('interrupted')
            with mock.patch.object(common, 'ETC', root / 'etc'), mock.patch.object(common, 'STATE', state):
                with mock.patch.object(orch, 'submit_as_orchestrator', side_effect=interrupted):
                    with self.assertRaisesRegex(RuntimeError, 'interrupted'):
                        orch.cmd_submit(ns, conn)
                from proctor import workflow_recovery
                store = orch.Store('example')
                snapshot = store.snapshot(init=False)
                malformed = dict(snapshot)
                malformed['workflow_pending'] = {}
                store.write('state.json', json.dumps(malformed))
                with self.assertRaisesRegex(workflow.WorkflowError, 'malformed'):
                    workflow_recovery.reconcile(definition, node['id'], conn)
                store.write('state.json', json.dumps(snapshot))
                original_meta = conn.execute('select meta from jobs').fetchone()[0]
                conn.execute("update jobs set meta='{}'")
                with self.assertRaisesRegex(workflow.WorkflowError, 'does not match'):
                    workflow_recovery.reconcile(definition, node['id'], conn)
                conn.execute('update jobs set meta=?', (original_meta,))
                result = workflow_recovery.reconcile(definition, node['id'], conn)
                self.assertEqual(result['result'], 'recovered')
                saved = orch.Store('example').snapshot(init=False)
                self.assertEqual(len(saved['submitted']), 1)
                settings = orch.load_settings()
                p = common.load_project('example')
                cap = orch.capacity(conn, settings, 'example', p, saved, orch.BranchView(p), 'mock')
                self.assertEqual(cap['tasks_today'], 1)
                self.assertNotIn('workflow_pending', saved)
                self.assertEqual(conn.execute('select count(*) from jobs').fetchone()[0], 1)
            conn.close()
