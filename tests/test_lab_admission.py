import argparse
import contextlib
import hashlib
import io
import json
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from proctor import common, db, disk_capacity, lab_admission, orch, workflow, workflow_recovery

ROOT = Path(__file__).resolve().parents[1]
POLICY = {'enabled': True, 'isolated_lab': True, 'worker_gib': 3,
          'validation_gib': 2, 'integration_gib': 1}


class LabAdmissionTests(unittest.TestCase):
    def test_verifier_refuses_unpinned_input(self):
        from proctor import lab_admission
        invalid_pins = [
            {},
            {'digest': 'x', 'nodes': ['left', 'left'], 'source': '/tmp',
             'source_identity': [1, 1], 'base': 'x', 'project_sha256': 'x'},
            {'digest': 'x', 'nodes': ['left', 'right'], 'source': '/tmp',
             'source_identity': [1, 1], 'base': 'x', 'project_sha256': 'x'},
        ]
        for pin in invalid_pins:
            with self.subTest(pin=pin), self.assertRaises(lab_admission.LabAdmissionError):
                lab_admission.verify(None, {}, {}, {}, {}, 'right', pin, 1)

    def test_two_pinned_roots_admit_as_queued(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = root / 'repo'
            repo.mkdir()
            def git(*args):
                return subprocess.check_output(['git', '-C', str(repo), *args], text=True).strip()
            git('init', '-q', '-b', 'main')
            git('config', 'user.email', 'fixture@example.invalid')
            git('config', 'user.name', 'Fixture')
            (repo / 'left.txt').write_text('left\n')
            (repo / 'right.txt').write_text('right\n')
            git('add', 'left.txt', 'right.txt')
            git('commit', '-qm', 'fixture')
            base = git('rev-parse', 'HEAD')
            etc = root / 'etc'
            shutil.copytree(ROOT / 'config', etc)
            project = etc / 'projects/example/project.toml'
            project.write_text(project.read_text().replace('enabled = false', 'enabled = true')
                               .replace('/srv/projects/example', str(repo))
                               + '\nday_gap_hours = 0\n[roles.left]\nbrief = "orchestrator.md"\npaths = ["left.txt"]\n'
                                 '[roles.right]\nbrief = "orchestrator.md"\npaths = ["right.txt"]\n')
            state = root / 'state'
            (state / 'db').mkdir(parents=True)
            conn = sqlite3.connect(state / 'db/proctor.db', isolation_level=None)
            conn.row_factory = sqlite3.Row
            self.addCleanup(conn.close)
            db.init(conn)
            definition = {'project': 'example', 'nodes': [
                {'id': 'left', 'role': 'left', 'title': 'Left task', 'goal': 'Implement the left fixture', 'accept': ['Left fixture tests pass'], 'depends_on': []},
                {'id': 'right', 'role': 'right', 'title': 'Right task', 'goal': 'Implement the right fixture', 'accept': ['Right fixture tests pass'], 'depends_on': []},
                {'id': 'third', 'role': 'left', 'title': 'A distinct third task', 'goal': 'Implement the third fixture', 'accept': ['Third fixture tests pass'], 'depends_on': []}]}
            with mock.patch.object(common, 'ETC', etc), mock.patch.object(common, 'STATE', state):
                p = orch.need_orch('example')
                info = repo.stat()
                pin = {'digest': workflow.definition_hash(definition), 'nodes': ['left', 'right'],
                       'source': str(repo), 'source_identity': [info.st_dev, info.st_ino], 'base': base,
                       'project_sha256': hashlib.sha256(json.dumps(p, sort_keys=True, separators=(',', ':')).encode()).hexdigest()}
                settings = orch.load_settings()
                settings['workflow_disk_capacity'] = POLICY
                with mock.patch.object(orch, 'load_settings', return_value=settings), mock.patch.object(disk_capacity, 'available_bytes', return_value=100 * 1024 ** 3):
                    outputs = []
                    for node in definition['nodes'][:2]:
                        ns = argparse.Namespace(project='example', title=node['title'], goal=node['goal'], accept=node['accept'], role=node['role'], harness='mock', model=None, mock='good', force=False, json=True, workflow_definition=definition, workflow_node=node['id'], workflow_key=workflow.node_key(pin['digest'], node['id']))
                        if outputs:
                            # Namespace fields are not an authorization boundary.
                            with self.assertRaisesRegex(orch.OrchError, 'one active job'):
                                orch.cmd_submit(ns, conn)
                            for field, value in [('title', 'Different title'), ('goal', 'Different valid goal text'),
                                                 ('accept', ['Different acceptance']), ('role', 'left'),
                                                 ('workflow_key', 'incorrect'), ('force', True),
                                                 ('harness', None), ('harness', 'codex'), ('model', 'paid-model')]:
                                altered = argparse.Namespace(**vars(ns))
                                setattr(altered, field, value)
                                with self.subTest(field=field), self.assertRaises(orch.OrchError):
                                    orch.cmd_submit(altered, conn, lab_pin=pin)
                            for field, value in [('source_identity', [0, 0]), ('project_sha256', '0' * 64)]:
                                bad_pin = dict(pin, **{field: value})
                                with self.subTest(pin=field), self.assertRaises(orch.OrchError):
                                    orch.cmd_submit(ns, conn, lab_pin=bad_pin)
                            with mock.patch.object(orch, 'load_settings', return_value={**settings, 'workflow_disk_capacity': {**POLICY, 'isolated_lab': False}}):
                                with self.assertRaises(orch.OrchError):
                                    orch.cmd_submit(ns, conn, lab_pin=pin)
                            for sql in ["DELETE FROM workflow_disk_claims", "DELETE FROM workflow_accounting_receipts",
                                        "UPDATE workflow_disk_claims SET nonce='bad'", "UPDATE workflow_disk_policy SET policy='bad'",
                                        "INSERT INTO workflow_disk_claims VALUES ('example','orphan','token','missing',6442450944)",
                                        "INSERT INTO tokens(hash,job_id,attempt_id,created_at) SELECT 'hash',id,'attempt',0 FROM jobs",
                                        "INSERT INTO checks(job_id,stage,name,command,required,status,ts) SELECT id,'baseline','test','true',1,'pass',0 FROM jobs",
                                        "UPDATE jobs SET cancel_requested=1", "UPDATE jobs SET attempt_seq=1",
                                        "INSERT INTO requests(kind,job_id,payload,created_at) SELECT 'cancel',id,'{}',0 FROM jobs"]:
                                conn.execute('SAVEPOINT bad_evidence')
                                conn.execute(sql)
                                with self.subTest(sql=sql), self.assertRaises(orch.OrchError):
                                    orch.cmd_submit(ns, conn, lab_pin=pin)
                                conn.execute('ROLLBACK TO bad_evidence')
                                conn.execute('RELEASE bad_evidence')
                            st = orch.Store('example').snapshot()
                            now = orch.clock()
                            for timestamp in (now - 49 * 3600, now + 3600):
                                conn.execute('SAVEPOINT bad_time')
                                conn.execute('UPDATE workflow_accounting_receipts SET ts=?', (timestamp,))
                                changed = dict(st, submitted=[dict(st['submitted'][0], ts=timestamp)])
                                with self.assertRaises(lab_admission.LabAdmissionError):
                                    lab_admission.verify(conn, p, settings, changed, definition, 'right', pin, now)
                                conn.execute('ROLLBACK TO bad_time')
                                conn.execute('RELEASE bad_time')
                            for debit in ([], [None], [dict(st['submitted'][0], ts='bad')], st['submitted'] * 2):
                                with self.assertRaises(lab_admission.LabAdmissionError):
                                    lab_admission.verify(conn, p, settings, dict(st, submitted=debit), definition, 'right', pin, now)
                            def recover_empty():
                                key = workflow.node_key(pin['digest'], 'right')
                                self.assertFalse(conn.execute('SELECT 1 FROM jobs WHERE idem_key=?', (key,)).fetchone())
                                self.assertFalse(conn.execute('SELECT 1 FROM workflow_accounting_receipts WHERE key=?', (key,)).fetchone())
                                self.assertFalse(conn.execute('SELECT 1 FROM workflow_disk_claims WHERE key=?', (key,)).fetchone())
                                self.assertEqual(workflow_recovery.reconcile(definition, 'right', conn), {'result': 'cleared'})
                                self.assertNotIn('workflow_pending', orch.Store('example').snapshot())
                            real_verify = lab_admission.verify
                            for drift in ('base', 'policy'):
                                calls = []
                                def mutate_after_first(*args):
                                    calls.append(1)
                                    if len(calls) == 2:
                                        self.assertTrue(conn.in_transaction)
                                        if drift == 'base':
                                            git('commit', '--allow-empty', '-qm', 'drift')
                                        else:
                                            conn.execute("UPDATE workflow_disk_policy SET policy='changed'")
                                    return real_verify(*args)
                                with mock.patch.object(lab_admission, 'verify', side_effect=mutate_after_first):
                                    with self.subTest(drift=drift), self.assertRaises(orch.OrchError):
                                        orch.cmd_submit(ns, conn, lab_pin=pin)
                                self.assertEqual(len(calls), 2)
                                if drift == 'base':
                                    git('reset', '--hard', '-q', base)
                                recover_empty()
                            real_verify = lab_admission.verify
                            calls = []
                            def cancel_during_transaction(*args):
                                calls.append(1)
                                if len(calls) == 2:
                                    self.assertTrue(conn.in_transaction)
                                    conn.execute('UPDATE jobs SET cancel_requested=1 WHERE id=?', (outputs[0]['id'],))
                                return real_verify(*args)
                            with mock.patch.object(lab_admission, 'verify', side_effect=cancel_during_transaction):
                                with self.assertRaises(orch.OrchError):
                                    orch.cmd_submit(ns, conn, lab_pin=pin)
                            self.assertEqual(len(calls), 2)
                            self.assertEqual(conn.execute('SELECT cancel_requested FROM jobs WHERE id=?', (outputs[0]['id'],)).fetchone()[0], 0)
                            self.assertEqual(conn.execute('SELECT count(*) FROM jobs').fetchone()[0], 1)
                            # The failed transactional insertion deliberately leaves a reconciliation hold.
                            with self.assertRaises(orch.OrchError):
                                orch.cmd_submit(ns, conn, lab_pin=pin)
                            recover_empty()
                        out = io.StringIO()
                        with contextlib.redirect_stdout(out):
                            orch.cmd_submit(ns, conn, **({'lab_pin': pin} if outputs else {}))
                        outputs.append(json.loads(out.getvalue()))
                    self.assertEqual(len({o['id'] for o in outputs}), 2)
                    rows = conn.execute('SELECT id,state FROM jobs ORDER BY created_at,id').fetchall()
                    self.assertEqual({r['id'] for r in rows}, {o['id'] for o in outputs})
                    self.assertTrue(all(r['state'] == 'queued' for r in rows))
                    ids = {o['id'] for o in outputs}
                    self.assertEqual(conn.execute('SELECT count(*) FROM workflow_accounting_receipts').fetchone()[0], 2)
                    self.assertEqual(conn.execute('SELECT count(*) FROM workflow_disk_claims').fetchone()[0], 2)
                    self.assertEqual(len(orch.Store('example').snapshot()['submitted']), 2)
                    self.assertEqual({r['job'] for r in conn.execute('SELECT job FROM workflow_accounting_receipts')}, ids)
                    self.assertEqual({r['job'] for r in conn.execute('SELECT job FROM workflow_disk_claims')}, ids)
                    self.assertEqual({r['job'] for r in orch.Store('example').snapshot()['submitted']}, ids)
                    third = argparse.Namespace(**vars(ns))
                    third.title = 'A distinct third task'
                    third.goal = definition['nodes'][2]['goal']
                    third.accept = definition['nodes'][2]['accept']
                    third.role = 'left'
                    third.workflow_node = 'third'
                    third.workflow_key = workflow.node_key(pin['digest'], 'third')
                    with self.assertRaises(orch.OrchError):
                        orch.cmd_submit(third, conn, lab_pin=dict(pin, nodes=['right', 'third']))
                    self.assertEqual(conn.execute('SELECT count(*) FROM jobs').fetchone()[0], 2)
