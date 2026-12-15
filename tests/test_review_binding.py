import unittest
import json
import hashlib
import os
import pwd
import sqlite3
import subprocess
import tempfile
from pathlib import Path
from proctor import db
from unittest.mock import patch
from types import SimpleNamespace
import test_m0_merge
from proctor import orch


class PacketTests(unittest.TestCase):
    setUp = test_m0_merge.MergeSafety.setUp
    def test_refuses_stale_review_and_invalid_metadata(self):
        import json
        git = lambda *a, **k: SimpleNamespace(returncode=0, stdout=b'file\0' if '--name-only' in a else b'diff\n', stderr=b'')
        with patch.object(orch, 'owner_git', side_effect=git):
            for meta in (json.dumps({'role':'dev','review':{'candidate_commit':'b'*40,'verdict':'approve'}}), '{"role":NaN}', '{"review":"bad"}'):
                self.c.execute('UPDATE jobs SET meta=?', (meta,))
                j = self.c.execute('SELECT * FROM jobs').fetchone()
                with self.assertRaises(orch.OrchError):
                    orch.review_packet(self.c, j, self.p, {})

    def test_newer_validation_stage_refuses_packet(self):
        self.c.execute("INSERT INTO checks(job_id,stage,name,command,required,commit_sha,exit_code,status,ts) SELECT job_id,'validate-r2',name,command,required,commit_sha,exit_code,status,ts FROM checks WHERE name='unit'")
        j = self.c.execute('SELECT * FROM jobs').fetchone()
        git = lambda *a, **k: SimpleNamespace(returncode=0, stdout=b'file\0' if '--name-only' in a else b'diff\n', stderr=b'')
        with patch.object(orch, 'owner_git', side_effect=git), self.assertRaises(orch.OrchError):
            orch.review_packet(self.c, j, self.p, {})

    def test_empty_check_inventory_is_incomplete(self):
        self.p['checks'] = []
        self.p['roles']['dev']['checks'] = []
        self.c.execute('DELETE FROM checks')
        j = self.c.execute('SELECT * FROM jobs').fetchone()
        git = lambda *a, **k: SimpleNamespace(returncode=0, stdout=b'file\0' if '--name-only' in a else b'diff\n', stderr=b'')
        with patch.object(orch, 'owner_git', side_effect=git), self.assertRaises(orch.OrchError):
            orch.review_packet(self.c, j, self.p, {})

    def test_missing_diff_and_inconsistent_checks_refuse(self):
        j = self.c.execute('SELECT * FROM jobs').fetchone()
        with patch.object(orch, 'owner_git', return_value=SimpleNamespace(returncode=1, stdout='', stderr='')):
            with self.assertRaises(orch.OrchError):
                orch.review_packet(self.c, j, self.p, {})
        git = lambda *a, **k: SimpleNamespace(returncode=0, stdout=b'file\0' if '--name-only' in a else b'diff\n', stderr=b'')
        self.c.execute("DELETE FROM checks WHERE name='unit'")
        with patch.object(orch, 'owner_git', side_effect=git), self.assertRaises(orch.OrchError):
            orch.review_packet(self.c, j, self.p, {})

    def test_transaction_snapshot_ignores_mid_read_write(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'ledger'
            writer = sqlite3.connect(path, isolation_level=None)
            writer.execute('pragma journal_mode=wal')
            writer.executescript(db.SCHEMA)
            self.c.commit()
            self.c.backup(writer)
            reader = db.connect_readonly(path)
            self.addCleanup(writer.close); self.addCleanup(reader.close)
            emitted = []
            changed = []
            def git(*a, **k):
                if not changed:
                    writer.execute("UPDATE checks SET ts=2 WHERE name='unit'")
                    changed.append(True)
                return SimpleNamespace(returncode=0, stdout=b'file\0' if '--name-only' in a else b'diff\n', stderr=b'')
            with patch.object(orch, 'need_orch', return_value=self.p), patch.object(orch, 'load_settings', return_value={}), patch.object(orch, 'owner_git', side_effect=git), patch.object(orch, 'emit', side_effect=lambda a, obj, text: emitted.append(obj)):
                orch.cmd_review_packet(SimpleNamespace(job='j1214-abc123'), reader)
                orch.cmd_review_packet(SimpleNamespace(job='j1214-abc123'), reader)
            self.assertNotEqual(emitted[0]['checks_digest'], emitted[1]['checks_digest'])

    def test_packet_is_stable_and_binds_policy_and_evidence(self):
        j = self.c.execute('SELECT * FROM jobs').fetchone()
        git = lambda *a, **k: SimpleNamespace(returncode=0, stdout=b'file\0' if '--name-only' in a else b'diff --git a/file b/file\n', stderr=b'')
        with patch.object(orch, 'owner_git', side_effect=git), patch.object(orch, 'load_settings', return_value={}):
            first = orch.review_packet(self.c, j, self.p, {})
            self.assertEqual(first, orch.review_packet(self.c, j, self.p, {}))
            self.p['orchestrator']['push'] = True
            self.assertNotEqual(first['proposal_digest'], orch.review_packet(self.c, j, self.p, {})['proposal_digest'])
            self.p['orchestrator'].pop('push')
            self.c.execute("UPDATE checks SET ts=2 WHERE name='unit'")
            self.assertNotEqual(first['proposal_digest'], orch.review_packet(self.c, j, self.p, {})['proposal_digest'])


class CliReadOnly(unittest.TestCase):
    def test_cli_git_fixture_and_missing_ledger(self):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            repo = root / 'repo'; repo.mkdir()
            def git(*args):
                return subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()
            git('init', '-q')
            git('config', 'user.email', 'fixture@example.invalid')
            git('config', 'user.name', 'Fixture')
            filename = 'file\rtitle.txt'
            (repo / filename).write_bytes(b'base\r\n')
            git('add', '--', filename); git('commit', '-qm', 'base'); base = git('rev-parse', 'HEAD')
            (repo / filename).write_bytes(b'candidate\xff\r\n')
            git('commit', '-qam', 'candidate'); candidate = git('rev-parse', 'HEAD')
            etc = root / 'etc'; state = root / 'state'; tmp = root / 'tmp'
            project = etc / 'projects' / 'demo'; project.mkdir(parents=True)
            (etc / 'settings.toml').write_text('[review]\nenabled = true\n')
            project_file = project / 'project.toml'
            project_file.write_text('id="demo"\n[[checks]]\nname="unit"\ncommand="unit"\nrequired=true\n[source]\npath=' + json.dumps(str(repo)) + '\nowner=' + json.dumps(pwd.getpwuid(os.geteuid()).pw_name) + '\n[orchestrator]\nenabled=true\nmerge="audit"\nreview=true\napproval_paths=[' + json.dumps(filename) + ']\n')
            (state / 'db').mkdir(parents=True); tmp.mkdir()
            ledger = state / 'db' / 'proctor.db'
            c = sqlite3.connect(ledger); c.executescript(db.SCHEMA)
            meta = json.dumps({'review':{'candidate_commit':candidate,'verdict':'approve','model':'other'}})
            c.execute('INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at,round,candidate_commit,base_commit,meta) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)', ('j1214-abc123','demo','t','g','[]','mock','ready_for_review',1,1,candidate,base,meta))
            c.execute('INSERT INTO checks(job_id,stage,name,command,required,commit_sha,exit_code,status,ts) VALUES (?,?,?,?,?,?,?,?,?)', ('j1214-abc123','validate-r1','unit','unit',1,candidate,0,'pass',1)); c.commit(); c.close()
            env = {'HOME':str(root), 'TMPDIR':str(tmp), 'PROCTOR_ETC':str(etc), 'PROCTOR_STATE':str(state), 'PATH':'/usr/bin:/bin'}
            command = ['/usr/bin/python3', '-B', '-m', 'proctor.cli', '--json', 'orch', 'review-packet', 'j1214-abc123']
            before = ledger.read_bytes(); mode = ledger.stat().st_mode
            first = subprocess.run(command, env=env, text=True, capture_output=True)
            self.assertEqual(first.returncode, 0, first.stderr)
            result = json.loads(first.stdout)
            self.assertEqual(result['authority'], 'none')
            self.assertEqual(result['gate_count'], 1)
            raw_diff = subprocess.run(['git', '-C', str(repo), 'diff', '--binary', '--no-ext-diff', '--no-textconv', '--no-renames', base + '..' + candidate], check=True, capture_output=True).stdout
            self.assertEqual(result['diff_digest'], hashlib.sha256(raw_diff).hexdigest())
            paths = json.dumps([filename], sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('ascii')
            self.assertEqual(result['paths_digest'], hashlib.sha256(paths).hexdigest())
            second = subprocess.run(command, env=env, text=True, capture_output=True)
            self.assertEqual(first.stdout, second.stdout)
            pin = result['proposal_digest']
            pinned = command + ['--expected-proposal-digest', pin]
            self.assertEqual(subprocess.run(pinned, env=env, text=True, capture_output=True).stdout, first.stdout)
            for bad in ('a' * 64, 'xyz'):
                refusal = subprocess.run(command + ['--expected-proposal-digest', bad], env=env, text=True, capture_output=True)
                self.assertNotEqual(refusal.returncode, 0)
                self.assertFalse(refusal.stdout)
            self.assertEqual(ledger.read_bytes(), before)
            self.assertEqual(ledger.stat().st_mode, mode)
            c = sqlite3.connect(ledger); self.assertEqual(c.execute('pragma journal_mode').fetchone()[0], 'delete')
            self.assertEqual(c.execute('pragma journal_mode=wal').fetchone()[0], 'wal')
            c.execute('UPDATE checks SET ts=2'); c.commit()
            changed = subprocess.run(command, env=env, text=True, capture_output=True)
            self.assertEqual(changed.returncode, 0, changed.stderr)
            self.assertNotEqual(json.loads(changed.stdout)['checks_digest'], result['checks_digest'])
            self.assertNotEqual(subprocess.run(pinned, env=env, capture_output=True).returncode, 0)
            c.execute('UPDATE checks SET ts=1'); c.commit()
            self.assertEqual(subprocess.run(pinned, env=env, text=True, capture_output=True).stdout, first.stdout)
            c.execute('UPDATE checks SET commit_sha=?', (base,)); c.commit()
            self.assertNotEqual(subprocess.run(command, env=env, capture_output=True).returncode, 0)
            c.execute('UPDATE checks SET commit_sha=?', (candidate,))
            c.execute('UPDATE jobs SET meta=?', (meta.replace(candidate, base),)); c.commit()
            self.assertNotEqual(subprocess.run(command, env=env, capture_output=True).returncode, 0)
            malformed = json.loads(meta); malformed['review']['issues'] = ['not-an-issue']
            c.execute('UPDATE jobs SET meta=?', (json.dumps(malformed),)); c.commit()
            self.assertNotEqual(subprocess.run(command, env=env, capture_output=True).returncode, 0)
            c.execute('UPDATE jobs SET meta=?', (meta,))
            c.execute("UPDATE checks SET ts='invalid'"); c.commit()
            self.assertNotEqual(subprocess.run(command, env=env, capture_output=True).returncode, 0)
            c.execute('UPDATE checks SET ts=1'); c.commit(); c.close()
            original = project_file.read_text()
            project_file.write_text(original.replace('review=true', 'review=false'))
            self.assertEqual(subprocess.run(command, env=env, capture_output=True).returncode, 0)
            self.assertNotEqual(subprocess.run(pinned, env=env, capture_output=True).returncode, 0)
            project_file.write_text(original.replace('command="unit"', 'command="other"'))
            self.assertNotEqual(subprocess.run(command, env=env, capture_output=True).returncode, 0)
            project_file.write_text(original)

            # Prove Git would run both hooks, then require the packet to ignore
            # them, replacement objects and inherited Git redirections.
            marker = root / 'git-hook-ran'
            script = root / 'git-hook.sh'
            script.write_text('#!/bin/sh\n: > "' + str(marker) + '"\n')
            git('config', 'diff.hazard.textconv', 'sh ' + str(script))
            git('config', 'diff.external', 'sh ' + str(script))
            (repo / '.git/info/attributes').write_text('*.txt diff=hazard\n')
            git('diff', '--no-ext-diff', '--textconv', base + '..' + candidate)
            self.assertTrue(marker.exists()); marker.unlink()
            git('diff', '--ext-diff', base + '..' + candidate)
            self.assertTrue(marker.exists()); marker.unlink()
            git('replace', candidate, base)
            self.assertEqual(git('diff', '--no-ext-diff', '--no-textconv', base + '..' + candidate), '')
            hostile = dict(env, GIT_DIR=str(root / 'missing-git'), GIT_WORK_TREE=str(root),
                           GIT_INDEX_FILE=str(root / 'missing-index'), GIT_EXTERNAL_DIFF='sh ' + str(script),
                           GIT_CONFIG_COUNT='1', GIT_CONFIG_KEY_0='diff.noprefix', GIT_CONFIG_VALUE_0='true')
            checked = subprocess.run(pinned, env=hostile, text=True, capture_output=True)
            self.assertEqual(checked.returncode, 0, checked.stderr)
            self.assertEqual(checked.stdout, first.stdout)
            self.assertFalse(marker.exists())
            git('replace', '-d', candidate)

            # A non-UTF-8 -z path must be rejected, not replaced or normalized.
            bad_path = os.fsencode(repo) + b'/invalid-\xff'
            with open(bad_path, 'wb') as f:
                f.write(b'new\n')
            git('add', '-A'); git('commit', '-qm', 'invalid path')
            invalid_candidate = git('rev-parse', 'HEAD')
            c = sqlite3.connect(ledger)
            c.execute('UPDATE checks SET commit_sha=?', (invalid_candidate,))
            c.execute('UPDATE jobs SET candidate_commit=?, meta=?', (invalid_candidate, meta.replace(candidate, invalid_candidate)))
            c.commit(); c.close()
            invalid = subprocess.run(command, env=env, text=True, capture_output=True)
            self.assertNotEqual(invalid.returncode, 0)
            self.assertIn('invalid UTF-8 diff paths', invalid.stderr)
            ledger.unlink()
            refused = subprocess.run(command, env=env, text=True, capture_output=True)
            self.assertNotEqual(refused.returncode, 0)
            self.assertFalse(ledger.exists())
