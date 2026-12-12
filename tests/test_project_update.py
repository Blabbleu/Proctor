"""Exercise the actual store, project reader and Linux package exchange."""
import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from proctor import db
from proctor.release import release_id

ROOT = Path(__file__).resolve().parents[1]


class Update(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.current = self.root / 'live/proctor'
        self.next = self.root / 'release/proctor'
        self.etc = self.root / 'etc'
        self.state = self.root / 'state'
        for folder in [self.current, self.next]:
            folder.mkdir(parents=True)
            for p in (ROOT / 'proctor').glob('*.py'):
                shutil.copyfile(p, folder / p.name)
        (self.next / 'feature.py').write_text('FEATURE = True\n')
        self.projects = ['alpha', 'beta', 'gamma']
        for project in self.projects:
            directory = self.etc / 'projects' / project
            directory.mkdir(parents=True)
            sample = (ROOT / 'config/projects/example/project.toml').read_text()
            (directory / 'project.toml').write_text(sample.replace('example', project))
            planner = self.state / 'orch' / project
            planner.mkdir(parents=True)
            (planner / '.lock').touch()
            (planner / 'state.json').write_text(json.dumps({'handled': {'prior':'hold'}, 'submitted': []}))
            (planner / 'decisions.md').write_text('prior decision')
        (self.etc / 'settings.toml').write_text('[budget]\nper_task_usd=3\n')
        (self.state/'run').mkdir()
        (self.state/'run/supervisor.lock').touch()
        self.path = self.state / 'db/proctor.db'
        self.path.parent.mkdir()
        self.conn = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(self.conn.close)
        self.conn.execute('pragma journal_mode=wal')
        self.conn.execute('pragma synchronous=off')  # disposable fixture only
        db.init(self.conn)
        self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at) VALUES('prior','alpha','title','goal','[]','mock','ready_for_review',1)")

    def test_supervisor_booted_during_maintenance_records_fully_released_code(self):
        import subprocess, sys
        script = '''
from pathlib import Path
import sys
sys.path.insert(0,sys.argv[1])
from proctor.project_update import STUB
from proctor.release import release_id
package=Path(sys.argv[1])/'proctor'
cli=package/'cli.py'
real=cli.read_bytes()
cli.write_bytes(STUB)
from proctor import supervisor
cli.write_bytes(real)
assert supervisor.runtime_id() == release_id(package)
'''
        p = subprocess.run([sys.executable, '-IB', '-c', script, str(self.next.parent)],
                           capture_output=True,text=True)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_suspended_real_command_blocks_update_before_ledger(self):
        import os, signal, subprocess, sys
        from proctor import project_update as u
        shutil.rmtree(self.state/'orch/beta')
        code = '''
import os, runpy, signal, sys
path = sys.argv[1]
def trace(frame, event, arg):
    if event == 'call' and frame.f_code.co_name == 'connect' and frame.f_code.co_filename.endswith('/db.py'):
        print('before-ledger', flush=True)
        os.kill(os.getpid(), signal.SIGSTOP)
    return trace
sys.settrace(trace)
sys.argv = [path, '--json', 'list']
runpy.run_path(path, run_name='__main__')
'''
        child = subprocess.Popen([sys.executable, '-IB', '-c', code, str(self.current/'cli.py')],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env={'PATH':'/usr/bin:/bin', 'PROCTOR_ETC':str(self.etc), 'PROCTOR_STATE':str(self.state)})
        self.addCleanup(lambda: child.kill() if child.poll() is None else None)
        self.assertEqual(child.stdout.readline().strip(), 'before-ledger')
        class Services:
            def idle(s): pass
            def stop(s): self.fail('must not stop')
        old = release_id(self.current)
        try:
            with self.assertRaises(BlockingIOError):
                u.activate(self.current, self.next, self.etc, self.state, old,
                           release_id(self.next), self.root/'backups', Services())
            self.assertEqual(release_id(self.current), old)
        finally:
            os.kill(child.pid, signal.SIGCONT)
            child.communicate(timeout=10)
        self.assertEqual(child.returncode, 0)

    def test_preloaded_cli_cannot_resume_after_exchange(self):
        import subprocess, sys
        from proctor import project_update as u
        script = '''
import sys
sys.path.insert(0, sys.argv[1])
from proctor import cli
print('ready', flush=True)
sys.stdin.readline()
sys.argv = ['proctor', '--json', 'version']
cli.main()
'''
        child = subprocess.Popen([sys.executable, '-IB', '-c', script, str(self.current.parent)],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 text=True, env={'PATH':'/usr/bin:/bin', 'PROCTOR_ETC':str(self.etc),
                                                 'PROCTOR_STATE':str(self.state)})
        self.addCleanup(lambda: child.kill() if child.poll() is None else None)
        self.assertEqual(child.stdout.readline().strip(), 'ready')
        class Services:
            def idle(s): pass
            def stop(s): pass
            def start(s): pass
            def healthy(s): return True
        u.activate(self.current, self.next, self.etc, self.state, release_id(self.current),
                   release_id(self.next), self.root/'backups', Services())
        out, err = child.communicate('\n', timeout=10)
        self.assertNotEqual(child.returncode, 0, (out, err))
        self.assertNotIn('release_sha256', out)

    def test_command_feature_update_without_replacing_admission_protocol(self):
        import os, subprocess, sys
        from proctor import project_update as u
        from unittest.mock import Mock
        script = self.next / 'commands.py'
        self.assertTrue(script.exists(), 'dispatch must be separate from the pinned guard')
        script.write_text(script.read_text().replace('Runtime SHA-256: ', 'Feature release: '))
        old, new = release_id(self.current), release_id(self.next)
        (self.current/'__pycache__').mkdir(mode=0o700)
        result = u.activate(self.current, self.next, self.etc, self.state, old, new,
                            self.root/'backups', Mock())
        self.assertEqual(result['status'], 'updated')
        out = subprocess.check_output([sys.executable,'-IB',str(self.current/'cli.py'),'version'],
                                      env={'PATH':'/usr/bin:/bin','PROCTOR_ETC':str(self.etc),
                                           'PROCTOR_STATE':str(self.state)},text=True)
        self.assertEqual(out.strip(), 'Feature release: ' + new)
        self.assertEqual((Path(result['previous'])/'__pycache__').stat().st_mode & 0o777, 0o700)

    def test_refuses_unguarded_cli_on_either_side(self):
        from proctor import project_update as u
        from unittest.mock import Mock
        for package in (self.current, self.next):
            cli = package/'cli.py'
            original = cli.read_bytes()
            try:
                cli.write_bytes(original + b'\n# not the reviewed admission protocol\n')
                old, new = release_id(self.current), release_id(self.next)
                services = Mock()
                with self.assertRaisesRegex(ValueError, 'unguarded'):
                    u.activate(self.current, self.next, self.etc, self.state, old, new,
                               self.root/'backups', services)
                self.assertEqual(release_id(self.current), old)
                services.stop.assert_not_called()
            finally:
                cli.write_bytes(original)

    def test_refuses_inherited_staging_acl_before_switch(self):
        import os, struct
        from proctor import project_update as u
        from unittest.mock import Mock
        entries = [(1, 7, -1), (2, 7, 65534), (4, 5, -1), (16, 5, -1), (32, 5, -1)]
        acl = struct.pack('<I', 2) + b''.join(struct.pack('<HHi', *entry) for entry in entries)
        try:
            os.setxattr(self.current.parent, 'system.posix_acl_default', acl)
        except OSError as exc:
            self.skipTest('default ACL unavailable: ' + str(exc))
        old, new = release_id(self.current), release_id(self.next)
        services = Mock()
        with self.assertRaisesRegex(ValueError, 'metadata'):
            u.activate(self.current, self.next, self.etc, self.state, old, new,
                       self.root/'backups', services)
        self.assertEqual(release_id(self.current), old)
        services.stop.assert_not_called()

    def test_refuses_extended_attributes_before_switch(self):
        import os
        from proctor import project_update as u
        from unittest.mock import Mock
        path = self.current/'db.py'
        try:
            os.setxattr(path, 'user.fixture', b'private')
        except OSError as exc:
            self.skipTest('xattrs unavailable: ' + str(exc))
        old, new = release_id(self.current), release_id(self.next)
        with self.assertRaisesRegex(ValueError, 'metadata'):
            u.activate(self.current, self.next, self.etc, self.state, old, new,
                       self.root/'backups', Mock())
        self.assertEqual(os.getxattr(path, 'user.fixture'), b'private')
        self.assertEqual(release_id(self.current), old)

    def test_refuses_restricted_installed_mode_before_swapping(self):
        from proctor import project_update as u
        from unittest.mock import Mock
        old, new = release_id(self.current), release_id(self.next)
        for path, mode in ((self.current, 0o750), (self.current/'db.py', 0o640),
                           (self.current/'cli.py', 0o640)):
            with self.subTest(path=path):
                original = path.stat().st_mode & 0o777
                path.chmod(mode)
                try:
                    services = Mock()
                    with self.assertRaisesRegex(ValueError, 'metadata'):
                        u.activate(self.current, self.next, self.etc, self.state, old, new,
                                   self.root / 'backups', services)
                    self.assertEqual(release_id(self.current), old)
                    self.assertEqual(path.stat().st_mode & 0o777, mode)
                    services.stop.assert_not_called()
                finally:
                    path.chmod(original)

    def test_offline_bootstrap_retains_legacy_commands_without_changing_source(self):
        import subprocess, sys
        from proctor import project_update as u
        source = self.root / 'old/swe_pilot'
        source.mkdir(parents=True)
        for name in u.REQUIRED:
            shutil.copyfile(self.current/name, source/name)
        (source/'cli.py').write_text('def main():\n    print("legacy feature")\n\nif __name__ == "__main__":\n    main()\n')
        old = release_id(source)
        target = self.root/'bootstrap'
        script = [sys.executable, '-IB', str(ROOT/'scripts/prepare_guarded_cli.py'),str(source),str(target)]
        bad = subprocess.run(script+['--from-id','0'*64],capture_output=True)
        self.assertNotEqual(bad.returncode,0)
        self.assertFalse(target.exists())
        good = subprocess.run(script+['--from-id',old],text=True,capture_output=True)
        self.assertEqual(good.returncode,0,good.stderr)
        candidate = target/'swe_pilot'
        self.assertTrue(u.guarded(candidate))
        self.assertEqual(old,release_id(source))
        self.assertEqual(json.loads(good.stdout)['target'],release_id(candidate))
        out = subprocess.check_output([sys.executable,'-IB',str(candidate/'cli.py')],text=True)
        self.assertEqual(out.strip(),'legacy feature')
        for name in u.REQUIRED - {'cli.py'}:
            self.assertEqual((source/name).read_bytes(),(candidate/name).read_bytes())

    def test_one_plan_all_projects_no_registry_writes(self):
        from proctor import project_update as u
        before = {p:p.read_bytes() for p in self.etc.rglob('*') if p.is_file()}
        report = u.compare(self.current, self.next, self.etc, self.state, release_id(self.next))
        self.assertEqual(sorted(report['projects']), self.projects)
        self.assertEqual(report['policy_changes'], [])
        self.assertEqual(report['current'], release_id(self.current))
        self.assertEqual(before, {p:p.read_bytes() for p in before})
        with self.assertRaisesRegex(ValueError, 'digest'):
            u.compare(self.current, self.next, self.etc, self.state, 'f'*64)
        policy = self.next / 'common.py'
        policy.write_text(policy.read_text().replace('"worker_minutes", 30', '"worker_minutes", 10'))
        report = u.compare(self.current, self.next, self.etc, self.state, release_id(self.next))
        self.assertIn('alpha.limits.worker_minutes', report['policy_changes'])
    def test_atomic_update_reuses_state_and_reverses_after_writes(self):
        from proctor import project_update as u
        old, new = release_id(self.current), release_id(self.next)
        state = self.state / 'orch/alpha/state.json'
        initial = state.read_bytes()
        calls = []
        class Services:
            def idle(s): pass
            def stop(s):
                with self.assertRaisesRegex(sqlite3.IntegrityError, 'maintenance'):
                    self.conn.execute("update jobs set state='cancelled'")
                calls.append('stop')
            def start(s): calls.append('start')
            def healthy(s): return True
        def run(source, target, digest):
            return u.activate(self.current, target, self.etc, self.state, source, digest,
                              self.root / 'backups', Services())
        self.conn.execute("update jobs set state='implementing'")
        with self.assertRaisesRegex(ValueError, 'busy'):
            run(old, self.next, new)
        self.assertEqual(calls, [])
        self.assertEqual(release_id(self.current),old)
        self.conn.execute("update jobs set state='ready_for_review'")
        result = run(old, self.next, new)
        self.assertTrue((self.current / 'feature.py').is_file())
        self.assertEqual(calls, ['stop','start'])
        self.assertEqual(state.read_bytes(), initial)
        self.assertEqual(run(old, self.next, new)['status'], 'current')
        self.assertEqual(len(calls), 2)
        self.conn.execute("insert into events(kind,ts,msg) values ('after',2,'new receipt')")
        decision = state.with_name('decisions.md')
        decision.write_text('new decision')
        run(new, Path(result['previous']), old)
        self.assertEqual(release_id(self.current), old)
        self.assertEqual(self.conn.execute('select msg from events').fetchone(), ('new receipt',))
        self.assertEqual(decision.read_text(), 'new decision')
        self.assertEqual(self.conn.execute('pragma integrity_check').fetchone(), ('ok',))
        self.assertEqual(self.conn.execute("select name from sqlite_master where type='trigger'").fetchall(), [])
    def test_linux_operator_digest_needs_no_service_or_config(self):
        import subprocess, sys
        probe = subprocess.run([sys.executable, '-IB', str(ROOT/'scripts/update_runtime.py'),
                                'digest',str(self.next)], capture_output=True, text=True)
        self.assertEqual(probe.returncode, 0, probe.stderr)
        self.assertEqual(probe.stdout.strip(), release_id(self.next))

    def test_refuse_unreconciled_reservation_and_schema_drift(self):
        from proctor import project_update as u
        args = self.current, self.next, self.etc, self.state
        (self.state/'orch/beta/state.json').write_text('{"workflow_pending":{}}')
        self.assertEqual(u.plan(*args,release_id(self.next))['status'], 'busy')
        db_file = self.next / 'db.py'
        db_file.write_text(db_file.read_text().replace('title TEXT', 'new_field TEXT, title TEXT'))
        with self.assertRaisesRegex(ValueError,'migration'):
            u.compare(*args,release_id(self.next))

    def test_failed_backup_restores_cli_without_stop(self):
        from unittest.mock import Mock, patch
        from proctor import project_update as u
        old, new = release_id(self.current), release_id(self.next)
        services = Mock()
        with patch.object(u, 'backup', side_effect=OSError('storage unavailable')):
            with self.assertRaises(OSError):
                u.activate(self.current,self.next,self.etc,self.state,old,new,self.root/'backups',services)
        services.stop.assert_not_called()
        self.assertEqual(release_id(self.current),old)
        self.assertFalse(self.conn.execute("select name from sqlite_master where type='trigger'").fetchall())

    def test_failed_health_keeps_admission_closed(self):
        from unittest.mock import Mock
        from proctor import project_update as u
        services = Mock()
        services.healthy.return_value = False
        with self.assertRaisesRegex(ValueError, 'healthy'):
            u.activate(self.current,self.next,self.etc,self.state,release_id(self.current),
                       release_id(self.next),self.root/'backups',services)
        self.assertEqual((self.current/'cli.py').read_bytes(),u.STUB)
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'maintenance'):
            self.conn.execute('delete from jobs')
        self.assertEqual(self.conn.execute('select id from jobs').fetchall(), [('prior',)])
        self.assertEqual(json.loads(next((self.root/'backups').glob('*/receipt.json')).read_bytes())['status'],'hold')
    def test_version_never_creates_a_ledger(self):
        import subprocess,sys
        empty = self.root/'empty'
        result = subprocess.run([sys.executable,'-IB',str(self.next/'cli.py'),'--json','version'],
                                env={'PROCTOR_STATE':str(empty),'PATH':'/usr/bin:/bin'}, text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)['release_sha256'],release_id(self.next))
        self.assertFalse(empty.exists())
