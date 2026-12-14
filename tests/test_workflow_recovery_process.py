from contextlib import closing
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from proctor import db

ROOT = Path(__file__).resolve().parents[1]

class RecoveryProcessTests(unittest.TestCase):
    def test_death_and_concurrent_reconcile(self):
        for point in ('before', 'after'):
            with self.subTest(point=point), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                shutil.copytree(ROOT / 'config', root / 'etc')
                project = root / 'etc/projects/example/project.toml'
                project.write_text(project.read_text().replace('enabled = false', 'enabled = true') + '\n[roles.backend]\nbrief = "orchestrator.md"\npaths = ["src/*"]\n')
                state = root / 'state'; (state / 'db').mkdir(parents=True)
                with closing(sqlite3.connect(state / 'db/proctor.db')) as conn, conn:
                    db.init(conn)
                env = dict(os.environ, PROCTOR_ETC=str(root / 'etc'), PROCTOR_STATE=str(state), POINT=point)
                fixture = str(ROOT / 'tests/fixtures/workflow-diamond.json')
                script = '''import os, sqlite3, argparse, sys
from proctor import workflow, orch
c=sqlite3.connect(os.environ['PROCTOR_STATE']+'/db/proctor.db', isolation_level=None); c.row_factory=sqlite3.Row
original=orch.submit_as_orchestrator
def die(*args):
    if os.environ['POINT']=='after': original(*args)
    os._exit(77)
orch.submit_as_orchestrator=die
workflow.dispatch(argparse.Namespace(definition=sys.argv[1], workflow_cmd='advance', node='foundation'), c)
'''
                child = subprocess.run([sys.executable, '-c', script, fixture], cwd=ROOT, env=env, capture_output=True)
                self.assertEqual(child.returncode, 77, child.stderr)
                saved = json.loads((state / 'orch/example/state.json').read_text())
                original_ts = saved['workflow_pending']['ts']
                cmd = [sys.executable, '-m', 'proctor.cli', '--json', 'workflow', 'reconcile', fixture, 'foundation']
                a = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                b = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                out_a, err_a = a.communicate(timeout=90); out_b, err_b = b.communicate(timeout=90)
                self.assertEqual(sorted([a.returncode, b.returncode]), [0, 1], (err_a, err_b))
                result = json.loads(out_a if a.returncode == 0 else out_b)
                self.assertEqual(result['result'], 'cleared' if point == 'before' else 'recovered')
                saved = json.loads((state / 'orch/example/state.json').read_text())
                self.assertNotIn('workflow_pending', saved)
                self.assertEqual(len(saved['submitted']), 0 if point == 'before' else 1)
                if point == 'after':
                    self.assertEqual(saved['submitted'][0]['ts'], original_ts)
                with closing(sqlite3.connect(state / 'db/proctor.db')) as conn, conn:
                    self.assertEqual(conn.execute('select count(*) from jobs').fetchone()[0], 0 if point == 'before' else 1)
