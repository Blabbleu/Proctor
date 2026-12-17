"""Real private admission and handoff; no Docker is used in these tests."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def enough_real_disk():
    s = os.statvfs(tempfile.gettempdir())
    return s.f_bavail * s.f_frsize >= 25 * 1024 ** 3


class ServiceBoundaryTests(unittest.TestCase):
    def invoke(self, script):
        proc = subprocess.run([sys.executable, '-B', '-c', script, str(ROOT / 'examples')],
                              text=True, capture_output=True, timeout=90, env=os.environ.copy())
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_fast_inventory_safety_and_ack(self):
        self.invoke('''
import sqlite3,sys
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0,sys.argv[1])
from hosted_jobfill_pair import first_broker, _inventory_gate_class
from proctor import db,supervisor
with mock.patch.object(supervisor, 'docker', side_effect=AssertionError('docker called')):
    for ack in (None, True, 'disposable'):
        try: first_broker({}, disposable_ack=ack)
        except ValueError: pass
        else: raise AssertionError('missing literal ack accepted')
for first in ('proctor-foreign', None, ''):
    conn=sqlite3.connect(':memory:',isolation_level=None)
    conn.row_factory=sqlite3.Row
    db.init(conn)
    cls=_inventory_gate_class()
    gate=cls.__new__(cls)
    gate.conn=conn
    calls=[]
    def docker(*args, **kwargs):
        calls.append(args)
        assert args[0] == 'ps', args
        if len(calls)==1:
            return SimpleNamespace(returncode=0 if first is not None else 1, stdout=(first+'\\n' if first else ''))
        return SimpleNamespace(returncode=0, stdout='')
    with mock.patch.object(supervisor,'docker',side_effect=docker):
        assert gate.startup_reconcile() is (first == '')
    assert gate.startup_ready is (first == '') and len(calls)==1
    conn.close()
''')

    @unittest.skipIf(enough_real_disk(), 'requires real filesystem below 25 GiB available')
    def test_fast_real_low_space_refusal(self):
        self.invoke('''
import sqlite3,sys,tempfile
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from hosted_jobfill_pair import prepare
with tempfile.TemporaryDirectory() as d:
    try: prepare(Path(d))
    except Exception as exc:
        from proctor import disk_capacity
        assert isinstance(exc.__cause__, disk_capacity.CapacityDenied), repr(exc)
    else: raise AssertionError('low disk admitted')
    conn=sqlite3.connect(Path(d)/'state/db/proctor.db')
    assert conn.execute('SELECT count(*) FROM jobs').fetchone()[0] == 0
    assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='mock_pair_handoff'").fetchone()
    conn.close()
''')

    @unittest.skipUnless(enough_real_disk(), 'requires 25 GiB real available disk')
    def test_real_settings_claims_and_handoff_reopen(self):
        self.invoke('''
import sys,tempfile
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from hosted_jobfill_pair import prepare, reopen
with tempfile.TemporaryDirectory() as d:
    ctx=prepare(Path(d))
    result=reopen(ctx)
    assert result['jobs'] == ctx['jobs'] and len(set(ctx['jobs'])) == 2
    assert result['claims'] == {job: 6*1024**3 for job in ctx['jobs']}
    assert result['policy']['start_gib'] == 25 and result['policy']['floor_gib'] == 10
    assert result['available_bytes'] >= 25*1024**3
    assert len(ctx['measurements']) == 2
    for index, available in enumerate(ctx['measurements']):
        assert available >= 25*1024**3
        assert available - (index+1)*6*1024**3 >= 10*1024**3
    assert result['handoff'] == ctx['handoff']
''')

    @unittest.skipUnless(enough_real_disk(), 'requires 25 GiB real available disk')
    def test_real_pair_admission_and_bounded_broker_with_scripted_inventory(self):
        self.invoke('''
import sys,tempfile
from pathlib import Path
from unittest import mock
from types import SimpleNamespace
sys.path.insert(0,sys.argv[1])
from hosted_jobfill_pair import prepare, first_broker
with tempfile.TemporaryDirectory() as d:
    ctx=prepare(Path(d))
    from proctor import supervisor
    calls=[]
    def docker(*args, **kw):
        calls.append(args)
        assert args[0] == 'ps', args
        return SimpleNamespace(returncode=0, stdout='')
    with mock.patch.object(supervisor, 'docker', side_effect=docker):
        result=first_broker(ctx, disposable_ack='I own this disposable Docker daemon')
    assert calls and len(result['requests']) == 2
    assert [x['job'] for x in result['requests']] == ctx['jobs']
    assert all(x['status'] == 'done' and x['head'] == ctx['base'] and x['size'] > 0 for x in result['requests'])
    assert len(set(x['request'] for x in result['requests'])) == 2
    import sqlite3
    conn=sqlite3.connect(Path(d)/'state/db/proctor.db')
    assert conn.execute('SELECT count(*) FROM attempts').fetchone()[0] == 0
    assert conn.execute('SELECT digest FROM mock_pair_consumed').fetchone()[0] == ctx['handoff']
    assert conn.execute('SELECT count(*) FROM lab_sync_evidence').fetchone()[0] == 2
    assert conn.execute('SELECT count(*) FROM running_pair_consumed').fetchone()[0] == 0
    before=conn.execute('SELECT id,status,result FROM requests ORDER BY id').fetchall()
    with mock.patch.object(supervisor, 'docker', side_effect=docker):
        try: first_broker(ctx, disposable_ack='I own this disposable Docker daemon')
        except ValueError: pass
        else: raise AssertionError('replayed handoff accepted')
    assert conn.execute('SELECT id,status,result FROM requests ORDER BY id').fetchall() == before
    conn.close()
''')

    @unittest.skipUnless(enough_real_disk(), 'requires 25 GiB real available disk')
    def test_unavailable_daemon_holds_before_pair_start(self):
        self.invoke('''
import sys,tempfile,sqlite3
from pathlib import Path
from unittest import mock
from types import SimpleNamespace
sys.path.insert(0,sys.argv[1])
from hosted_jobfill_pair import prepare,first_broker
with tempfile.TemporaryDirectory() as d:
    ctx=prepare(Path(d))
    from proctor import supervisor
    with mock.patch.object(supervisor, 'docker', return_value=SimpleNamespace(returncode=1,stdout='')):
        try: first_broker(ctx, disposable_ack='I own this disposable Docker daemon')
        except RuntimeError as exc: assert 'inventory unavailable' in str(exc)
        else: raise AssertionError('unavailable daemon accepted')
    conn=sqlite3.connect(Path(d)/'state/db/proctor.db')
    assert conn.execute('SELECT count(*) FROM requests').fetchone()[0] == 0
    assert conn.execute('SELECT count(*) FROM attempts').fetchone()[0] == 0
    assert conn.execute('SELECT count(*) FROM mock_pair_consumed').fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM jobs WHERE state='queued'").fetchone()[0] == 2
    conn.close()
''')

    @unittest.skipUnless(enough_real_disk(), 'requires 25 GiB real available disk')
    def test_reopen_rejects_changed_settings_and_missing_claim(self):
        self.invoke('''
import sys,tempfile,sqlite3
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from hosted_jobfill_pair import prepare,reopen
with tempfile.TemporaryDirectory() as d:
    ctx=prepare(Path(d))
    settings=Path(d)/'etc/settings.toml'
    original=settings.read_text()
    settings.write_text(original.replace('min_free_disk_gb = 10', 'min_free_disk_gb = 11'))
    try: reopen(ctx)
    except ValueError: pass
    else: raise AssertionError('changed settings accepted')
    settings.write_text(original)
    conn=sqlite3.connect(Path(d)/'state/db/proctor.db')
    conn.execute('DELETE FROM workflow_disk_claims WHERE job=?',(ctx['jobs'][0],)); conn.commit(); conn.close()
    try: reopen(ctx)
    except ValueError: pass
    else: raise AssertionError('missing claim accepted')
''')
