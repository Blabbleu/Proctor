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
            (planner / 'state.json').write_text(json.dumps({'handled': {'prior': {'outcome': 'hold'}}, 'submitted': []}))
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
        from unittest.mock import Mock
        services = Mock()
        with self.assertRaisesRegex(ValueError, 'busy'):
            u.activate(*args, release_id(self.current), release_id(self.next), self.root/'backups', services)
        services.stop.assert_not_called()
        db_file = self.next / 'db.py'
        db_file.write_text(db_file.read_text().replace('title TEXT', 'new_field TEXT, title TEXT'))
        with self.assertRaisesRegex(ValueError,'migration'):
            u.compare(*args,release_id(self.next))

    def test_recovery_evidence_is_immutable_at_service_boundaries(self):
        import subprocess
        import tarfile
        from proctor import project_update as u

        for phase in ('idle', 'stop', 'start', 'healthy'):
            for evidence in ('ledger.sqlite', 'policies.tar'):
                with self.subTest(phase=phase, evidence=evidence):
                    fixture = Update('runTest')
                    fixture.setUp()
                    try:
                        old, new = release_id(fixture.current), release_id(fixture.next)
                        calls = []
                        class Services:
                            def corrupt(s, where):
                                calls.append(where)
                                # The first idle runs before backup; corrupt on the second.
                                if where != phase or (where == 'idle' and calls.count('idle') != 2):
                                    return
                                path = next((fixture.root/'backups').glob('update-*')) / evidence
                                if evidence == 'ledger.sqlite':
                                    with path.open('ab') as out:
                                        out.write(b'corrupt recovery snapshot')
                                else:
                                    with tarfile.open(path, 'w'):
                                        pass
                                    subprocess.run(['tar', '-df', str(path), '-C', '/'], check=True)
                            def idle(s): s.corrupt('idle')
                            def stop(s): s.corrupt('stop')
                            def start(s): s.corrupt('start')
                            def healthy(s):
                                s.corrupt('healthy')
                                return True
                        with self.assertRaises(ValueError):
                            u.activate(fixture.current, fixture.next, fixture.etc, fixture.state,
                                       old, new, fixture.root/'backups', Services())
                        receipt = json.loads(next((fixture.root/'backups').glob('*/receipt.json')).read_text())
                        if phase == 'idle':
                            self.assertEqual(receipt['status'], 'aborted')
                            self.assertNotIn('stop', calls)
                            self.assertEqual(release_id(fixture.current), old)
                            self.assertFalse(fixture.conn.execute("select name from sqlite_master where type='trigger'").fetchall())
                        else:
                            self.assertEqual(receipt['status'], 'hold')
                            self.assertEqual((fixture.current/'cli.py').read_bytes(), u.STUB)
                            with self.assertRaisesRegex(sqlite3.IntegrityError, 'maintenance'):
                                fixture.conn.execute('delete from jobs')
                    finally:
                        fixture.doCleanups()

    def test_recovery_evidence_corrupted_after_final_skill_recheck_holds(self):
        from unittest.mock import patch
        from proctor import project_update as u

        class Services:
            def idle(s): pass
            def stop(s): pass
            def start(s): pass
            def healthy(s): return True

        original_recheck = u.recheck_skills
        def corrupt_after_recheck(current, other, approved, phase):
            original_recheck(current, other, approved, phase)
            if phase == 'before reopening':
                ledger = next((self.root/'backups').glob('update-*')) / 'ledger.sqlite'
                with ledger.open('ab') as out:
                    out.write(b'corrupt recovery snapshot')

        with patch.object(u, 'recheck_skills', side_effect=corrupt_after_recheck):
            with self.assertRaisesRegex(ValueError, 'recovery evidence changed before reopening'):
                u.activate(self.current, self.next, self.etc, self.state,
                           release_id(self.current), release_id(self.next),
                           self.root/'backups', Services())
        receipt = json.loads(next((self.root/'backups').glob('*/receipt.json')).read_text())
        self.assertEqual(receipt['status'], 'hold')
        self.assertEqual((self.current/'cli.py').read_bytes(), u.STUB)
        triggers = {row[0] for row in self.conn.execute("select name from sqlite_master where type='trigger'")}
        self.assertEqual(triggers, {f'proctor_updating_{table}_{verb}'
                                    for table in ('jobs', 'tokens', 'requests')
                                    for verb in ('insert', 'update', 'delete')})

    def test_recovery_evidence_replacement_and_symlink_are_rejected(self):
        import os
        from proctor import project_update as u
        directory = self.root / 'evidence'
        directory.mkdir()
        for name in ('ledger.sqlite', 'policies.tar'):
            (directory/name).write_bytes(b'fixture')
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        self.addCleanup(os.close, fd)
        original = u.evidence_snapshot(directory, fd)
        for name in ('ledger.sqlite', 'policies.tar'):
            path = directory/name
            saved = directory/(name + '.saved')
            path.rename(saved)
            path.write_bytes(saved.read_bytes())
            self.assertNotEqual(u.evidence_snapshot(directory, fd), original)
            path.unlink()
            path.symlink_to(saved.name)
            with self.assertRaises(ValueError):
                u.evidence_snapshot(directory, fd)
            path.unlink()
            saved.rename(path)
            original = u.evidence_snapshot(directory, fd)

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
    def test_review_missing_workflow_receipt_never_switches(self):
        from proctor import project_update as u, workflow_recovery, workflow
        from unittest.mock import Mock
        key = workflow.node_key('a'*64, 'node')
        for marker in ('key', 'meta'):
            for has_table in (False, True):
                if has_table:
                    workflow_recovery.receipts(self.conn)
                meta = {'workflow_reservation':'b'*64} if marker == 'meta' else {}
                self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,idem_key,created_at,meta) VALUES (?,?,?,?,?,?,?,?,?,?)", ('unresolved','alpha','title','goal','[]','mock','ready_for_review',key if marker == 'key' else 'other',1,json.dumps(meta)))
                services = Mock()
                before = release_id(self.current)
                try:
                    report = u.plan(self.current, self.next, self.etc, self.state, release_id(self.next), self.root/'backups')
                    self.assertNotEqual(report['status'], 'compatible')
                    with self.assertRaises(ValueError):
                        u.activate(self.current, self.next, self.etc, self.state, release_id(self.current), release_id(self.next), self.root/'backups', services)
                except ValueError:
                    pass
                services.stop.assert_not_called()
                self.assertEqual(release_id(self.current), before)
                self.conn.execute("DELETE FROM jobs WHERE id='unresolved'")
                if has_table:
                    self.conn.execute('DROP TABLE workflow_accounting_receipts')

    def test_review_capability_mismatch_even_before_optional_tables_exist(self):
        from proctor import project_update as u
        (self.current/'ledger_support.py').unlink()
        with self.assertRaisesRegex(ValueError, 'support|capabilit'):
            u.plan(self.current, self.next, self.etc, self.state, release_id(self.next), self.root/'backups')

    def test_review_legacy_baseline_only_noop_and_strict_capabilities(self):
        from proctor import project_update as u
        (self.current/'ledger_support.py').unlink()
        (self.next/'ledger_support.py').unlink()
        (self.next/'feature.py').unlink()
        self.assertEqual(release_id(self.current), release_id(self.next))
        self.assertEqual(u.plan(self.current, self.next, self.etc, self.state, release_id(self.next), self.root/'backups')['status'], 'current')
        (self.next/'feature.py').write_text('FEATURE = True\n')
        with self.assertRaisesRegex(ValueError, 'support'):
            u.plan(self.current, self.next, self.etc, self.state, release_id(self.next), self.root/'backups')
        (self.current/'ledger_support.py').write_text("LEDGER_SUPPORT = ('workflow-accounting-v1',)\n")
        (self.next/'ledger_support.py').write_text("LEDGER_SUPPORT = ('workflow-accounting-v1', 'workflow-capacity-v1')\n")
        with self.assertRaisesRegex(ValueError, 'capabilit'):
            u.plan(self.current, self.next, self.etc, self.state, release_id(self.next), self.root/'backups')

    def test_review_rejects_ambiguous_planner_and_malformed_declaration(self):
        from proctor import project_update as u
        state = self.state/'orch/alpha/state.json'
        original = state.read_text()
        state.write_text('{"handled":{},"submitted":[],"workflow_pending":{},"workflow_pending":null}')
        with self.assertRaises(ValueError):
            u.plan(self.current, self.next, self.etc, self.state, release_id(self.next), self.root/'backups')
        state.write_text(original)
        declaration = self.next/'ledger_support.py'
        for invalid in ("LEDGER_SUPPORT = ('workflow-accounting-v1',)\nLEDGER_SUPPORT += ('workflow-capacity-v1',)\n",
                        "LEDGER_SUPPORT = ('workflow-accounting-v1',)\nLEDGER_SUPPORT = tuple()\n",
                        "LEDGER_SUPPORT = ('workflow-accounting-v1',)\nother = 1\n"):
            declaration.write_text(invalid)
            with self.assertRaises(ValueError):
                u.plan(self.current, self.next, self.etc, self.state, release_id(self.next), self.root/'backups')

    def test_release_v2_rejects_stale_v1_declarations_even_empty(self):
        from proctor import project_update as u
        for package in (self.current, self.next):
            declaration = package/'ledger_support.py'
            original = declaration.read_text()
            declaration.write_text(original.replace('workflow-release-v2', 'workflow-release-v1'))
            try:
                with self.assertRaisesRegex(ValueError, 'support|capabilit'):
                    u.plan(self.current, self.next, self.etc, self.state, release_id(self.next), self.root/'backups')
            finally:
                declaration.write_text(original)

    def test_capacity_validator_implementation_mismatch_rejected(self):
        from proctor import project_update as u
        from proctor.ledger_contract import OPTIONAL
        self.conn.execute('DELETE FROM jobs')
        with (self.etc/'settings.toml').open('a') as f:
            f.write('\n[workflow_disk_capacity]\nenabled=true\nisolated_lab=true\nworker_gib=3\nvalidation_gib=2\nintegration_gib=1\n')
        self.conn.executescript(OPTIONAL['workflow-capacity-v1'])
        for package in (self.current, self.next):
            module = package/'capacity_release.py'
            original = module.read_bytes()
            try:
                module.write_bytes(original + b'\n# changed validator\n')
                with self.assertRaisesRegex(ValueError, 'capacity.*implementation'):
                    u.plan(self.current, self.next, self.etc, self.state, release_id(self.next), self.root/'backups')
            finally:
                module.write_bytes(original)

    def test_empty_capacity_pair_restart_first_reservation(self):
        from proctor import common, disk_capacity, workflow
        from proctor.ledger_contract import OPTIONAL
        from unittest.mock import patch
        settings = {'workflow_disk_capacity': {'enabled': True, 'isolated_lab': True, 'worker_gib': 3, 'validation_gib': 2, 'integration_gib': 1}}
        self.conn.execute("DELETE FROM jobs")
        self.conn.execute('PRAGMA synchronous=FULL')
        self.conn.executescript(OPTIONAL['workflow-capacity-v1'])
        self.conn.close()
        self.conn = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(self.conn.close)
        with patch.object(common, 'STATE', self.state), patch.object(disk_capacity, 'available_bytes', return_value=40*disk_capacity.GIB):
            self.assertEqual(disk_capacity.check_policy(self.conn, settings), disk_capacity.policy(settings))
            key, nonce = workflow.node_key('a'*64, 'first'), 'b'*64
            self.conn.execute('BEGIN IMMEDIATE')
            self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,idem_key,created_at,meta) VALUES (?,?,?,?,?,?,?,?,?,?)", ('first','alpha','title','goal','[]','mock','queued',key,1,json.dumps({'origin':'orchestrator','workflow_reservation':nonce})))
            disk_capacity.reserve(self.conn, settings, 'alpha', key, nonce, 'first')
            self.conn.execute('COMMIT')
            self.assertEqual(self.conn.execute('SELECT job FROM workflow_disk_claims').fetchall(), [('first',)])
            self.assertEqual(disk_capacity.check_policy(self.conn, settings), disk_capacity.policy(settings))

    def test_empty_capacity_pair_with_existing_job_cannot_switch(self):
        from proctor import project_update as u
        from proctor.ledger_contract import OPTIONAL
        self.conn.executescript(OPTIONAL['workflow-capacity-v1'])
        with (self.etc/'settings.toml').open('a') as f:
            f.write('\n[workflow_disk_capacity]\nenabled=true\nisolated_lab=true\nworker_gib=3\nvalidation_gib=2\nintegration_gib=1\n')
        with self.assertRaisesRegex(ValueError, 'empty.*capacity|capacity.*empty'):
            u.plan(self.current, self.next, self.etc, self.state, release_id(self.next), self.root/'backups')

    def test_empty_capacity_pair_refuses_tampering_and_existing_work(self):
        from proctor import common, disk_capacity, capacity_release
        from proctor.ledger_contract import OPTIONAL
        from unittest.mock import patch
        settings = {'workflow_disk_capacity': {'enabled': True, 'isolated_lab': True, 'worker_gib': 3, 'validation_gib': 2, 'integration_gib': 1}}
        self.conn.execute('PRAGMA synchronous=FULL')
        self.conn.executescript(OPTIONAL['workflow-capacity-v1'])
        with patch.object(common, 'STATE', self.state):
            with self.assertRaises(disk_capacity.CapacityError):
                disk_capacity.check_policy(self.conn, settings)  # existing job
            self.conn.execute('DELETE FROM jobs')
            self.conn.execute("INSERT INTO workflow_disk_claims VALUES ('alpha','k','n','missing',1)")
            with self.assertRaises(disk_capacity.CapacityError):
                disk_capacity.check_policy(self.conn, settings)
            self.conn.execute('DELETE FROM workflow_disk_claims')
            self.conn.execute(capacity_release.DDL)
            with self.assertRaises(disk_capacity.CapacityError):
                disk_capacity.check_policy(self.conn, settings)
            self.conn.execute('DROP TABLE workflow_disk_releases')
            self.conn.execute('CREATE INDEX unexpected_capacity_index ON workflow_disk_claims(nonce)')
            with self.assertRaises(disk_capacity.CapacityError):
                disk_capacity.check_policy(self.conn, settings)

    def test_capacity_policy_implementation_mismatch_rejected(self):
        from proctor import project_update as u
        from proctor.ledger_contract import OPTIONAL
        self.conn.execute('DELETE FROM jobs')
        self.conn.executescript(OPTIONAL['workflow-capacity-v1'])
        with (self.etc/'settings.toml').open('a') as f:
            f.write('\n[workflow_disk_capacity]\nenabled=true\nisolated_lab=true\nworker_gib=3\nvalidation_gib=2\nintegration_gib=1\n')
        for package in (self.current, self.next):
            module = package/'disk_capacity.py'
            original = module.read_bytes()
            try:
                module.write_bytes(original + b'\n# changed capacity implementation\n')
                with self.assertRaisesRegex(ValueError, 'capacity.*implementation'):
                    u.plan(self.current, self.next, self.etc, self.state, release_id(self.next), self.root/'backups')
            finally:
                module.write_bytes(original)

    def test_released_empty_capacity_pair_switch_and_reverse(self):
        from proctor import common, disk_capacity, project_update as u
        from proctor.ledger_contract import OPTIONAL
        from unittest.mock import Mock, patch
        settings = {'workflow_disk_capacity': {'enabled': True, 'isolated_lab': True, 'worker_gib': 3, 'validation_gib': 2, 'integration_gib': 1}}
        with (self.etc/'settings.toml').open('a') as f:
            f.write('\n[workflow_disk_capacity]\nenabled=true\nisolated_lab=true\nworker_gib=3\nvalidation_gib=2\nintegration_gib=1\n')
        self.conn.execute('DELETE FROM jobs')
        self.conn.execute('PRAGMA synchronous=FULL')
        self.conn.executescript(OPTIONAL['workflow-capacity-v1'])
        old, new = release_id(self.current), release_id(self.next)
        services = Mock(); services.healthy.return_value = True
        self.assertEqual(u.plan(self.current, self.next, self.etc, self.state, new, self.root/'backups')['status'], 'compatible')
        result = u.activate(self.current, self.next, self.etc, self.state, old, new, self.root/'backups', services)
        with patch.object(common, 'STATE', self.state):
            self.assertEqual(disk_capacity.check_policy(self.conn, settings), disk_capacity.policy(settings))
        u.activate(self.current, Path(result['previous']), self.etc, self.state, new, old, self.root/'backups', services)
        self.assertEqual(release_id(self.current), old)
        self.assertEqual(self.conn.execute('SELECT * FROM workflow_disk_policy').fetchall(), [])
        self.assertEqual(self.conn.execute('SELECT * FROM workflow_disk_claims').fetchall(), [])
        self.conn.execute("INSERT INTO workflow_disk_policy VALUES (1,'{}')")
        with self.assertRaisesRegex(ValueError, 'policy'):
            u.plan(self.current, self.next, self.etc, self.state, new, self.root/'backups')

    def test_released_capacity_upgrade_and_reverse(self):
        from proctor import common, disk_capacity, capacity_release, workflow, workflow_recovery, project_update as u
        from unittest.mock import patch, Mock
        policy = {'enabled': True, 'isolated_lab': True, 'worker_gib': 3, 'validation_gib': 2, 'integration_gib': 1}
        settings = {'workflow_disk_capacity': policy}
        with (self.etc/'settings.toml').open('a') as f:
            f.write('\n[workflow_disk_capacity]\nenabled=true\nisolated_lab=true\nworker_gib=3\nvalidation_gib=2\nintegration_gib=1\n')
        self.conn.execute('PRAGMA synchronous=FULL')
        workflow_recovery.receipts(self.conn)
        def release(job, key, nonce):
            meta = {'origin':'orchestrator', 'workflow_reservation':nonce, 'workflow_lane':'main', 'role':'backend'}
            self.conn.execute('BEGIN IMMEDIATE')
            self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,idem_key,created_at,finished_at,meta) VALUES (?,?,?,?,?,?,?,?,?,?,?)", (job,'alpha','title','goal','[]','mock','cancelled',key,1,2,json.dumps(meta)))
            disk_capacity.reserve(self.conn, settings, 'alpha', key, nonce, job)
            self.conn.execute('INSERT INTO workflow_accounting_receipts VALUES (?,?,?,?,?,?,?)', ('alpha',key,job,1,'main',workflow_recovery.payload('title','goal',[],'backend'),nonce))
            self.conn.execute('COMMIT')
            path = self.state/'orch/alpha/state.json'
            state = json.loads(path.read_text())
            state['submitted'].append({'job':job,'ts':1})
            state['handled'][job] = {'outcome':'cancelled'}
            path.write_text(json.dumps(state))
            report = u.plan(self.current, self.next, self.etc, self.state, release_id(self.next), self.root/'backups')
            self.assertIn(report['status'], ('busy', 'current'))
            self.assertGreaterEqual(report['busy']['workflow_disk_claims'], 1)
            self.assertEqual(capacity_release.sweep(self.conn, settings), {job})
        def snapshot():
            tables = [r[0] for r in self.conn.execute("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            return {t: sorted(self.conn.execute('SELECT * FROM "'+t+'"').fetchall(), key=repr) for t in tables}
        with patch.object(common, 'STATE', self.state), patch.object(disk_capacity, 'available_bytes', return_value=40*disk_capacity.GIB):
            release('one', workflow.node_key('1'*64,'one'), 'a'*64)
            old, new = release_id(self.current), release_id(self.next)
            def plan():
                return u.plan(self.current,self.next,self.etc,self.state,release_id(self.next),self.root/'backups')
            evidence = self.conn.execute('SELECT evidence FROM workflow_disk_releases').fetchone()[0]
            stale = json.loads(evidence)
            self.assertEqual(stale['version'], 2)
            stale['version'] = 1
            self.conn.execute('UPDATE workflow_disk_releases SET evidence=?', (json.dumps(stale, sort_keys=True, separators=(',', ':')),))
            with self.assertRaises(ValueError):
                plan()
            self.conn.execute("UPDATE workflow_disk_releases SET evidence='{}'")
            with self.assertRaises(ValueError):
                plan()
            self.conn.execute('UPDATE workflow_disk_releases SET evidence=?', (evidence,))
            settings_path = self.etc/'settings.toml'
            original = settings_path.read_text()
            settings_path.write_text(original.replace('worker_gib=3', 'worker_gib=4'))
            with self.assertRaisesRegex(ValueError, 'policy'):
                plan()
            settings_path.write_text(original)
            for package in (self.current, self.next):
                declaration = package/'ledger_support.py'
                original_support = declaration.read_text()
                declaration.write_text("LEDGER_SUPPORT = ('workflow-accounting-v1', 'workflow-capacity-v1')\n")
                with self.assertRaisesRegex(ValueError, 'support'):
                    plan()
                declaration.write_text(original_support)
            self.assertEqual(plan()['status'], 'compatible')
            before = snapshot()
            services = Mock(); services.healthy.return_value = True
            result = u.activate(self.current,self.next,self.etc,self.state,old,new,self.root/'backups',services)
            self.assertEqual(snapshot(), before)
            release('two', workflow.node_key('2'*64,'two'), 'b'*64)
            after = snapshot()
            planner = (self.state/'orch/alpha/state.json').read_bytes()
            u.activate(self.current,Path(result['previous']),self.etc,self.state,new,old,self.root/'backups',services)
            self.assertEqual(snapshot(), after)
            self.assertEqual((self.state/'orch/alpha/state.json').read_bytes(), planner)

    def test_real_capacity_reservation_blocks_apply(self):
        from proctor import common, disk_capacity, project_update as u, workflow, workflow_recovery
        from unittest.mock import patch, Mock
        key = workflow.node_key('3'*64, 'claim')
        policy = {'enabled':True, 'isolated_lab':True, 'worker_gib':3, 'validation_gib':2, 'integration_gib':1}
        with (self.etc/'settings.toml').open('a') as f:
            f.write('\n[workflow_disk_capacity]\nenabled=true\nisolated_lab=true\nworker_gib=3\nvalidation_gib=2\nintegration_gib=1\n')
        nonce = 'a'*64
        self.conn.execute('PRAGMA synchronous=FULL')
        with patch.object(common, 'STATE', self.state), patch.object(disk_capacity, 'available_bytes', return_value=40*disk_capacity.GIB):
            self.conn.execute('BEGIN IMMEDIATE')
            self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,idem_key,created_at,meta) VALUES (?,?,?,?,?,?,?,?,?,?)", ('claim-job','alpha','title','goal','[]','mock','ready_for_review',key,1,json.dumps({'origin':'orchestrator','workflow_reservation':nonce})))
            disk_capacity.reserve(self.conn, {'workflow_disk_capacity':policy}, 'alpha', key, nonce, 'claim-job')
            self.conn.execute('COMMIT')
        workflow_recovery.receipts(self.conn)
        report = u.plan(self.current, self.next, self.etc, self.state, release_id(self.next), self.root/'backups')
        self.assertEqual(report['rows']['workflow_accounting_receipts'], 0)
        self.assertEqual(report['status'], 'busy')
        self.assertEqual(report['busy']['workflow_disk_claims'], 1)
        services = Mock()
        with self.assertRaisesRegex(ValueError, 'busy'):
            u.activate(self.current, self.next, self.etc, self.state, release_id(self.current), release_id(self.next), self.root/'backups', services)
        services.stop.assert_not_called()
        self.assertEqual(self.conn.execute('SELECT job,nonce FROM workflow_disk_claims').fetchall(), [('claim-job', nonce)])

    def test_receipt_orphan_is_rejected(self):
        from proctor import project_update as u, workflow_recovery
        workflow_recovery.receipts(self.conn)
        self.conn.execute("INSERT INTO workflow_accounting_receipts VALUES ('alpha','workflow-key','missing',1,'main',?,?)", ('a'*64,'b'*64))
        with self.assertRaisesRegex(ValueError, 'receipt'):
            u.plan(self.current, self.next, self.etc, self.state, release_id(self.next), self.root/'backups')

    def test_optional_schemas_and_package_support_fail_closed(self):
        from proctor import project_update as u, workflow_recovery
        from proctor.ledger_contract import OPTIONAL
        args = self.current, self.next, self.etc, self.state
        def plan():
            return u.plan(*args, release_id(self.next), self.root/'backups')
        workflow_recovery.receipts(self.conn)
        self.assertEqual(plan()['status'], 'compatible')
        self.conn.execute('DELETE FROM jobs')
        with (self.etc/'settings.toml').open('a') as f:
            f.write('\n[workflow_disk_capacity]\nenabled=true\nisolated_lab=true\nworker_gib=3\nvalidation_gib=2\nintegration_gib=1\n')
        self.conn.executescript(OPTIONAL['workflow-capacity-v1'])
        self.assertEqual(plan()['status'], 'compatible')
        self.conn.execute("INSERT INTO workflow_disk_claims VALUES ('alpha','key','nonce','prior',1)")
        with self.assertRaisesRegex(ValueError, 'policy'):
            plan()
        self.conn.execute('DELETE FROM workflow_disk_claims')
        support = self.next/'ledger_support.py'
        support.unlink()
        with self.assertRaisesRegex(ValueError, 'support'):
            plan()
        shutil.copyfile(self.current/'ledger_support.py', support)
        self.conn.execute('DROP TABLE workflow_disk_claims')
        with self.assertRaisesRegex(ValueError, 'schema'):
            plan()
        self.conn.execute('DROP TABLE workflow_disk_policy')
        self.conn.execute('DROP TABLE workflow_accounting_receipts')
        self.conn.execute('CREATE TABLE workflow_accounting_receipts (project TEXT NOT NULL, key TEXT NOT NULL, job TEXT NOT NULL, ts REAL NOT NULL, lane TEXT NOT NULL, payload TEXT NOT NULL, nonce TEXT NOT NULL, PRIMARY KEY(project,key))')
        with self.assertRaisesRegex(ValueError, 'schema'):
            plan()
        self.conn.execute('DROP TABLE workflow_accounting_receipts')
        workflow_recovery.receipts(self.conn)
        self.conn.execute('CREATE INDEX unexpected_receipt_index ON workflow_accounting_receipts(nonce)')
        with self.assertRaisesRegex(ValueError, 'schema'):
            plan()

    def test_optional_receipts_survive_upgrade_and_reverse_after_writes(self):
        from proctor import project_update as u, workflow_recovery, workflow
        import time
        workflow_recovery.receipts(self.conn)
        key_one = workflow.node_key('1'*64, 'one')
        key_two = workflow.node_key('2'*64, 'two')
        def receipt(job, key, nonce):
            ts = int(time.time())
            meta = {'origin':'orchestrator', 'workflow_reservation':nonce, 'workflow_lane':'main', 'role':'backend'}
            goal = 'Add a verified workflow regression'
            accept = ['Regression checks pass']
            self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,idem_key,created_at,meta) VALUES (?,?,?,?,?,?,?,?,?,?)", (job,'alpha','title',goal,json.dumps(accept),'mock','ready_for_review',key,ts,json.dumps(meta)))
            self.conn.execute('INSERT INTO workflow_accounting_receipts VALUES (?,?,?,?,?,?,?)', ('alpha',key,job,ts,'main',workflow_recovery.payload('title',goal,accept,'backend'),nonce))
            state = self.state/'orch/alpha/state.json'
            record = json.loads(state.read_text())
            record['submitted'].append({'job':job,'ts':ts})
            state.write_text(json.dumps(record))
        receipt('workflow-one',key_one,'a'*64)
        old, new = release_id(self.current), release_id(self.next)
        self.conn.execute("UPDATE workflow_accounting_receipts SET nonce=?", ('c'*64,))
        with self.assertRaisesRegex(ValueError, 'receipt'):
            u.plan(self.current, self.next, self.etc, self.state, new, self.root/'backups')
        self.conn.execute("UPDATE workflow_accounting_receipts SET nonce=?", ('a'*64,))
        self.conn.execute("UPDATE jobs SET idem_key='workflow-invalid' WHERE id='workflow-one'")
        self.conn.execute("UPDATE workflow_accounting_receipts SET key='workflow-invalid' WHERE job='workflow-one'")
        with self.assertRaisesRegex(ValueError, 'receipt'):
            u.plan(self.current, self.next, self.etc, self.state, new, self.root/'backups')
        self.conn.execute("UPDATE jobs SET idem_key=? WHERE id='workflow-one'", (key_one,))
        self.conn.execute("UPDATE workflow_accounting_receipts SET key=? WHERE job='workflow-one'", (key_one,))
        self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,idem_key,created_at) VALUES ('duplicate','alpha','title','goal','[]','mock','ready_for_review',?,1)", (key_one,))
        with self.assertRaisesRegex(ValueError, 'receipt'):
            u.plan(self.current, self.next, self.etc, self.state, new, self.root/'backups')
        self.conn.execute("DELETE FROM jobs WHERE id='duplicate'")
        # The writer remains open with committed rows still in the WAL.
        self.assertGreater(Path(str(self.path)+'-wal').stat().st_size, 0)
        self.assertEqual(u.plan(self.current, self.next, self.etc, self.state, new, self.root/'backups')['rows']['workflow_accounting_receipts'], 1)
        self.assertEqual(u.plan(self.current, self.next, self.etc, self.state, new, self.root/'backups')['status'], 'compatible')
        class Services:
            def idle(s): pass
            def stop(s): pass
            def start(s): pass
            def healthy(s): return True
        result = u.activate(self.current, self.next, self.etc, self.state, old, new, self.root/'backups', Services())
        receipt('workflow-two',key_two,'b'*64)
        u.activate(self.current, Path(result['previous']), self.etc, self.state, new, old, self.root/'backups', Services())
        self.assertEqual(self.conn.execute('SELECT job FROM workflow_accounting_receipts ORDER BY job').fetchall(), [('workflow-one',), ('workflow-two',)])
        import subprocess, sys
        live = self.current.parent
        (live/'examples').mkdir()
        script = (ROOT/'examples/first_run.py').read_text().replace("db.connect(root / 'fixture.db')", 'db.connect(Path(' + repr(str(self.path)) + '))')
        (live/'examples/first_run.py').write_text(script)
        shutil.copytree(ROOT/'runner/mock', live/'runner/mock')
        destination = self.root/'checked-receipt.json'
        child = subprocess.run([sys.executable, '-IB', str(live/'examples/first_run.py'), '--receipt', str(destination)],
                               env={'PATH':'/usr/bin:/bin', 'HOME':str(self.root), 'TMPDIR':str(self.root),
                                    'PROCTOR_ETC':str(self.etc), 'PROCTOR_STATE':str(self.state)},
                               text=True, capture_output=True, timeout=60)
        self.assertEqual(child.returncode, 0, child.stderr)
        checked = json.loads(destination.read_text())
        row = self.conn.execute("SELECT status,exit_code,commit_sha FROM checks WHERE job_id=? AND stage='validate-r0'", (checked['job_id'],)).fetchone()
        self.assertEqual(row, ('pass', 0, checked['candidate_sha']))
        self.assertTrue(checked['passed'])

    def test_version_never_creates_a_ledger(self):
        import subprocess,sys
        empty = self.root/'empty'
        result = subprocess.run([sys.executable,'-IB',str(self.next/'cli.py'),'--json','version'],
                                env={'PROCTOR_STATE':str(empty),'PATH':'/usr/bin:/bin'}, text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)['release_sha256'],release_id(self.next))
        self.assertFalse(empty.exists())
