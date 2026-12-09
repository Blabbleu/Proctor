import tempfile
import time
import unittest
import argparse
import sqlite3
import shutil
import subprocess
import sys
import os
from pathlib import Path
from unittest import mock

from proctor import common, orch, db, workflow, workflow_recovery


class BoundedAccountingTests(unittest.TestCase):
    def test_aged_workflow_retry_uses_receipt(self):
        rootdir = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            shutil.copytree(rootdir / 'config', root / 'etc')
            project = root / 'etc/projects/example/project.toml'
            project.write_text(project.read_text().replace('enabled = false', 'enabled = true') + '\n[roles.backend]\nbrief = "orchestrator.md"\npaths = ["src/*"]\n')
            conn = sqlite3.connect(':memory:', isolation_level=None); conn.row_factory = sqlite3.Row
            db.init(conn)
            definition = workflow.read_definition(rootdir / 'tests/fixtures/workflow-diamond.json')
            node = definition['nodes'][0]
            ns = argparse.Namespace(project='example', title=node['title'], goal=node['goal'], accept=node['accept'], role=node['role'], harness=None, model=None, mock='good', force=False, json=True, workflow_definition=definition, workflow_node=node['id'], workflow_key=workflow.node_key(workflow.definition_hash(definition), node['id']))
            with mock.patch.object(common, 'ETC', root / 'etc'), mock.patch.object(common, 'STATE', root / 'state'):
                orch.cmd_submit(ns, conn)
                store = orch.Store('example')
                original = store.snapshot(init=False)['submitted'][0]
                with store.locked() as st:
                    st['submitted'].append(dict(original))
                with self.assertRaisesRegex(orch.OrchError, 'accounting mismatch'):
                    orch.cmd_submit(ns, conn)
                with store.locked() as st:
                    st['submitted'].pop()
                columns = [r[1] for r in conn.execute('pragma table_info(jobs)')]
                job = dict(conn.execute('select * from jobs').fetchone())
                job['id'] = 'duplicate-job'
                conn.execute('insert into jobs (' + ','.join(columns) + ') values (' + ','.join('?' for _ in columns) + ')', [job[c] for c in columns])
                with self.assertRaisesRegex(orch.OrchError, 'accounting mismatch'):
                    orch.cmd_submit(ns, conn)
                conn.execute('delete from jobs where id=?', ('duplicate-job',))
                receipt = tuple(conn.execute('select * from workflow_accounting_receipts').fetchone())
                conn.execute('delete from workflow_accounting_receipts')
                with self.assertRaisesRegex(orch.OrchError, 'accounting mismatch'):
                    orch.cmd_submit(ns, conn)
                conn.execute('insert into workflow_accounting_receipts values (?,?,?,?,?,?,?)', receipt)
                with mock.patch.object(orch, 'clock', return_value=time.time() + 10 * 86400):
                    with store.locked() as st:
                        st['submitted'].append({'job': 'later', 'ts': time.time() + 9 * 86400})
                    orch.cmd_submit(ns, conn)
                self.assertEqual(conn.execute('select count(*) from jobs').fetchone()[0], 1)
            conn.close()

    def test_interruption_between_json_and_receipt_recovers_original_debit(self):
        rootdir = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            shutil.copytree(rootdir / 'config', root / 'etc')
            project = root / 'etc/projects/example/project.toml'
            project.write_text(project.read_text().replace('enabled = false', 'enabled = true') + '\n[roles.backend]\nbrief = "orchestrator.md"\npaths = ["src/*"]\n')
            conn = sqlite3.connect(':memory:', isolation_level=None); conn.row_factory = sqlite3.Row
            db.init(conn)
            definition = workflow.read_definition(rootdir / 'tests/fixtures/workflow-diamond.json')
            node = definition['nodes'][0]
            ns = argparse.Namespace(project='example', title=node['title'], goal=node['goal'], accept=node['accept'], role=node['role'], harness=None, model=None, mock='good', force=False, json=True, workflow_definition=definition, workflow_node=node['id'], workflow_key=workflow.node_key(workflow.definition_hash(definition), node['id']))
            with mock.patch.object(common, 'ETC', root / 'etc'), mock.patch.object(common, 'STATE', root / 'state'):
                real = workflow_recovery.receipts
                calls = []
                def fail_second(c):
                    calls.append(1)
                    if len(calls) == 2:
                        raise RuntimeError('interrupted')
                    return real(c)
                with mock.patch.object(workflow_recovery, 'receipts', side_effect=fail_second):
                    with self.assertRaisesRegex(RuntimeError, 'interrupted'):
                        orch.cmd_submit(ns, conn)
                before = orch.Store('example').snapshot(init=False)
                self.assertEqual(len(before['submitted']), 1)
                with self.assertRaisesRegex(orch.OrchError, 'reconciliation'):
                    orch.cmd_submit(ns, conn)
                workflow_recovery.reconcile(definition, node['id'], conn)
                after = orch.Store('example').snapshot(init=False)
                self.assertEqual(after['submitted'], before['submitted'])
                self.assertNotIn('workflow_pending', after)
                orch.cmd_submit(ns, conn)
            conn.close()

    def test_cli_rejects_forged_workflow_key(self):
        rootdir = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            shutil.copytree(rootdir / 'config', root / 'etc')
            project = root / 'etc/projects/example/project.toml'
            project.write_text(project.read_text().replace('enabled = false', 'enabled = true'))
            (root / 'state/db').mkdir(parents=True)
            conn = sqlite3.connect(root / 'state/db/proctor.db'); db.init(conn); conn.close()
            env = dict(os.environ, PROCTOR_ETC=str(root / 'etc'), PROCTOR_STATE=str(root / 'state'))
            proc = subprocess.run([sys.executable, '-m', 'proctor.cli', 'submit', 'example', 'Implement a substantial change', '-a', 'All tests pass successfully', '-t', 'Forged', '--mock', 'good', '--harness', 'mock', '--key', 'workflow-forged'], cwd=rootdir, env=env, text=True, capture_output=True, timeout=30)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn('workflow idempotency keys are reserved', proc.stderr)

    def test_old_history_is_bounded_without_dropping_recent_rows(self):
        now = time.time()
        with tempfile.TemporaryDirectory() as td, mock.patch.object(common, 'STATE', Path(td)), mock.patch.object(orch, 'clock', return_value=now):
            store = orch.Store('example')
            with store.locked() as state:
                state['submitted'] = ([{'job': str(i), 'ts': now - 10 * 86400 - i} for i in range(100)]
                                      + [{'job': 'today', 'ts': now}])
            saved = store.snapshot(init=False)['submitted']
            self.assertLessEqual(len(saved), 2)
            self.assertIn({'job': 'today', 'ts': now}, saved)
            with store.locked() as state:
                state['submitted'] = [{'job': str(i), 'ts': now - 3600} for i in range(1000)]
            self.assertEqual(len(store.snapshot(init=False)['submitted']), 1000)
