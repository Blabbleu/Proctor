import copy
import hashlib
import json
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from proctor import common, db, portable_skills, skill_pin, workflow, workflow_recovery, disk_capacity

ROOT = Path(__file__).resolve().parents[1]

class PairAuthorityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.repo = root / 'repo'; self.repo.mkdir()
        self.git('init', '-q', '-b', 'main')
        self.git('config', 'user.name', 'Fixture')
        self.git('config', 'user.email', 'fixture@example.invalid')
        for name in ('left.txt', 'right.txt'):
            (self.repo / name).write_text(name)
        self.git('add', '.'); self.git('commit', '-qm', 'base')
        self.base = self.git('rev-parse', 'HEAD')
        self.etc = root / 'etc'; shutil.copytree(ROOT / 'config', self.etc)
        self.project_file = self.etc / 'projects/example/project.toml'
        p = self.project_file.read_text().replace('/srv/projects/example', str(self.repo))
        p += '\n[roles.left]\nbrief="orchestrator.md"\npaths=["left.txt"]\nmodel="gpt-6.1-terra"\n'
        p += '[roles.right]\nbrief="orchestrator.md"\npaths=["right.txt"]\nmodel="gpt-6.1-terra"\n'
        p = p.replace('models = []', 'models = ["gpt-6.1-terra"]')
        p = p.replace('default = "mock"', 'default = "codex"').replace('allowed = ["mock"]', 'allowed = ["codex"]').replace('[orchestrator]\nenabled = false', '[orchestrator]\nenabled = true')
        self.project_file.write_text(p)
        settings = self.etc / 'settings.toml'
        settings.write_text(settings.read_text().replace('[prices]', '[prices]\n"gpt-6.1-terra" = { input = 1, output = 1 }'))
        self.patch = mock.patch.object(common, 'ETC', self.etc); self.patch.start(); self.addCleanup(self.patch.stop)
        _, raw = portable_skills.verify_bundle(skill_pin.CORE_ROOT)
        self.definition = {'project':'example', 'skill_manifest_sha256':portable_skills.digest(raw), 'nodes':[
          {'id':r,'role':r,'title':r,'goal':'Implement the fixture safely', 'accept':['Fixture tests pass'], 'depends_on':[]} for r in ('left','right')]}
        self.state_dir = root / 'state'; (self.state_dir / 'db').mkdir(parents=True)
        state_patch = mock.patch.object(common, 'STATE', self.state_dir); state_patch.start(); self.addCleanup(state_patch.stop)
        settings.write_text(settings.read_text() + '\n[workflow_disk_capacity]\nenabled=true\nisolated_lab=true\nworker_gib=3\nvalidation_gib=2\nintegration_gib=1\n')
        self.conn = sqlite3.connect(self.state_dir / 'db/proctor.db', isolation_level=None); self.conn.row_factory = sqlite3.Row; db.init(self.conn); self.addCleanup(self.conn.close)

    def git(self, *args):
        return subprocess.check_output(['git','-C',str(self.repo),*args], text=True).strip()

    def authority(self):
        from proctor.pair_authority import PairAuthority
        return PairAuthority(self.definition, 'example', self.base, ('left','right'), run_id='run-1', nonce='nonce-1', issued_at=100, expires_at=200)

    def overlapping_prices(self):
        settings = self.etc / 'settings.toml'
        broad = '"gpt-*" = { input = 1, output = 1, cache_read = 1, cache_write = 1 }'
        narrow = '"gpt-6.*" = { input = 2, output = 2, cache_read = 2, cache_write = 2 }'
        original = settings.read_text()
        for old in ('"gpt-6.1-terra" = { input = 1, output = 1 }',
                    '"gpt-6.1-terra" = { input = 1, output = 1, cache_read = 1, cache_write = 1 }'):
            original = original.replace(old, broad + '\n' + narrow)
        swapped = original.replace(broad + '\n' + narrow, narrow + '\n' + broad)
        self.assertNotEqual(original, swapped)
        settings.write_text(original)
        return settings, original, swapped

    def test_overlapping_price_order_binds_existing_and_rebuilt_authority(self):
        from proctor.pair_authority import _canonical
        settings, original, swapped = self.overlapping_prices()
        before = common.load_settings()
        authority = self.authority()
        pin = authority.proposal_digest()
        settings.write_text(swapped)
        after = common.load_settings()
        self.assertEqual(_canonical(before), _canonical(after))
        self.assertNotEqual(common.price_for(before, 'gpt-6.1-terra'), common.price_for(after, 'gpt-6.1-terra'))
        rebuilt = self.authority()
        self.assertNotEqual(pin, rebuilt.proposal_digest())
        with self.subTest(which='existing'), self.assertRaises(ValueError):
            authority.verify_prequeue(self.conn, now=150, approved_binding_sha256=pin)
        with self.subTest(which='rebuilt'), self.assertRaises(ValueError):
            rebuilt.verify_prequeue(self.conn, now=150, approved_binding_sha256=pin)
        settings.write_text(original)
        self.assertEqual(authority.verify_prequeue(self.conn, now=150, approved_binding_sha256=pin), pin)
        self.assertEqual(self.authority().verify_prequeue(self.conn, now=150, approved_binding_sha256=pin), pin)

    def test_version_two_approval_is_invalidated(self):
        from proctor.pair_authority import _canonical
        authority = self.authority()
        document = json.loads(authority._binding_document)
        self.assertEqual(document['version'], 3)
        document['version'] = 2
        document['settings'] = document['settings']['values']
        old_pin = hashlib.sha256(_canonical(document).encode()).hexdigest()
        self.assertNotEqual(old_pin, authority.proposal_digest())
        with self.assertRaises(ValueError):
            authority.verify_prequeue(self.conn, now=150, approved_binding_sha256=old_pin)
        with self.assertRaises(ValueError):
            self.authority().verify_prequeue(self.conn, now=150, approved_binding_sha256=old_pin)

    def test_price_reordering_during_snapshot_rejected(self):
        settings, original, swapped = self.overlapping_prices()
        load_project = common.load_project
        def load_then_reorder(project_id):
            project = load_project(project_id)
            settings.write_text(swapped)
            return project
        try:
            with mock.patch.object(common, 'load_project', side_effect=load_then_reorder):
                with self.assertRaises(ValueError): self.authority()
        finally:
            settings.write_text(original)

    def test_prequeue_is_deterministic_and_rejects_drift(self):
        authority = self.authority()
        first = authority.verify_prequeue(self.conn, now=150, approved_binding_sha256=authority.proposal_digest())
        self.assertEqual(len(first), 64)
        self.assertEqual(first, authority.verify_prequeue(self.conn, now=150, approved_binding_sha256=authority.proposal_digest()))
        with self.assertRaises(ValueError): authority.verify_prequeue(self.conn, now=200, approved_binding_sha256=authority.proposal_digest())
        brief = self.etc / 'projects/example/orchestrator.md'
        brief.write_text(brief.read_text() + ' changed')
        with self.assertRaises(ValueError): authority.verify_prequeue(self.conn, now=150, approved_binding_sha256=authority.proposal_digest())

    def test_rejects_unsafe_policy_and_nonliteral_grants(self):
        for old, new in [('remote_push = false','remote_push = true'), ('paths=["right.txt"]','paths=["left.txt"]'), ('model="gpt-6.1-terra"','model="other"')]:
            old_text = self.project_file.read_text()
            self.project_file.write_text(old_text.replace(old, new))
            with self.subTest(new=new), self.assertRaises(ValueError): self.authority()
            self.project_file.write_text(old_text)

    def test_rejects_any_existing_nonterminal_and_moved_head(self):
        authority = self.authority()
        self.conn.execute("INSERT INTO jobs(id,project,title,goal,acceptance,harness,model,state,created_at) VALUES ('j1','example','t','g','[]','codex','gpt-6.1-terra','queued',1)")
        with self.assertRaises(ValueError): authority.verify_prequeue(self.conn, now=150, approved_binding_sha256=authority.proposal_digest())
        self.conn.execute('DELETE FROM jobs')
        self.git('commit','--allow-empty','-qm','drift')
        with self.assertRaises(ValueError): authority.verify_prequeue(self.conn, now=150, approved_binding_sha256=authority.proposal_digest())

    def test_internal_workflow_drift_rejected(self):
        authority = self.authority()
        authority._definition['nodes'][0]['goal'] = 'Different valid fixture goal'
        with self.assertRaises(ValueError): authority.verify_prequeue(self.conn, now=150, approved_binding_sha256=authority.proposal_digest())

    def test_approved_pin_required_and_reconstruction_rejects_changed_policy(self):
        authority = self.authority()
        pin = authority.proposal_digest()
        for bad in ('0'*64, pin.upper(), pin + 'x', None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                authority.verify_prequeue(self.conn, now=150, approved_binding_sha256=bad)
        brief = self.etc / 'projects/example/orchestrator.md'
        original = brief.read_bytes()
        brief.write_bytes(original + b'changed')
        rebuilt = self.authority()
        with self.assertRaises(ValueError): rebuilt.verify_prequeue(self.conn, now=150, approved_binding_sha256=pin)
        brief.write_bytes(original)
        settings = self.etc / 'settings.toml'
        settings.write_text(settings.read_text() + '\n[extra_fixture]\nvalue=1\n')
        rebuilt = self.authority()
        with self.assertRaises(ValueError): rebuilt.verify_prequeue(self.conn, now=150, approved_binding_sha256=pin)

    def test_rejects_unsafe_admission_settings_and_symlink_brief(self):
        original = self.project_file.read_text()
        for old, new in [('allowed = ["codex"]','allowed = ["mock"]'), ('default = "codex"','default = "mock"'), ('[orchestrator]\nenabled = true','[orchestrator]\nenabled = false'), ('model="gpt-6.1-terra"','model="gpt-6.1-terra"\nfallback_model="gpt-6.1-terra"'), ('[source]', '[data]\ncopy=["secret"]\n[source]')]:
            self.project_file.write_text(original.replace(old,new))
            with self.subTest(new=new), self.assertRaises(ValueError): self.authority()
        self.project_file.write_text(original)
        brief = self.etc / 'projects/example/orchestrator.md'
        data = brief.read_bytes(); brief.unlink()
        target = brief.with_name('real.md'); target.write_bytes(data); brief.symlink_to(target)
        with self.assertRaises((ValueError, OSError)): self.authority()

    def test_rejects_inflight_tokens_requests_and_claims(self):
        authority = self.authority(); pin = authority.proposal_digest()
        for sql in ["INSERT INTO tokens(hash,job_id,attempt_id,created_at) VALUES ('x','other','a',1)", "INSERT INTO requests(kind,payload,created_at) VALUES ('sync','{}',1)", "CREATE TABLE workflow_disk_claims(project TEXT,key TEXT,nonce TEXT,job TEXT,bytes INTEGER)"]:
            self.conn.execute('SAVEPOINT x'); self.conn.execute(sql)
            if sql.startswith('CREATE'): self.conn.execute("INSERT INTO workflow_disk_claims VALUES ('x','x','x','x',1)")
            with self.subTest(sql=sql), self.assertRaises(ValueError): authority.verify_prequeue(self.conn, now=150, approved_binding_sha256=pin)
            self.conn.execute('ROLLBACK TO x'); self.conn.execute('RELEASE x')

    def test_queued_requires_transaction_and_real_receipts(self):
        authority = self.authority(); pin = authority.proposal_digest()
        with self.assertRaises(ValueError): authority.verify_queued(self.conn, now=150, approved_binding_sha256=pin, jobs=('j1','j2'), state={'submitted': []})
        self.conn.execute('BEGIN IMMEDIATE')
        try:
            with self.assertRaises(ValueError): authority.verify_queued(self.conn, now=150, approved_binding_sha256=pin, jobs=('j1','j2'), state={'submitted': []})
        finally: self.conn.rollback()

    def test_run_id_is_ascii_bounded(self):
        from proctor.pair_authority import PairAuthority
        for run in ('', 'a'*129, 'nø', '\n', '-bad', '_bad', '.bad', 'a/b', 'a b'):
            with self.subTest(run=run), self.assertRaises(ValueError):
                PairAuthority(self.definition, 'example', self.base, ('left','right'), run_id=run, nonce='nonce', issued_at=100, expires_at=200)

    def test_queued_synthetic_evidence_and_tampering(self):
        # Synthetic rows exercise verification only; these are not submitted jobs.
        authority = self.authority(); pin = authority.proposal_digest()
        self.conn.execute('CREATE TABLE workflow_disk_policy (id INTEGER PRIMARY KEY CHECK (id=1), policy TEXT NOT NULL)')
        self.conn.execute('CREATE TABLE workflow_disk_claims (project TEXT NOT NULL, key TEXT NOT NULL, nonce TEXT NOT NULL, job TEXT NOT NULL UNIQUE, bytes INTEGER NOT NULL CHECK (bytes > 0), PRIMARY KEY(project,key))')
        policy = disk_capacity.policy(common.load_settings())
        self.conn.execute('INSERT INTO workflow_disk_policy VALUES (1,?)', (policy,))
        workflow_recovery.receipts(self.conn)
        state = {'submitted': []}
        for idx, node in enumerate(self.definition['nodes']):
            jid = 'j'+str(idx); nonce = str(idx+1)*64; key = workflow.node_key(workflow.definition_hash(self.definition), node['id'])
            meta = json.dumps({'origin':'orchestrator','workflow_reservation':nonce,'workflow_lane':'main','role':node['role'], 'workflow_skill_manifest_sha256':self.definition['skill_manifest_sha256'], 'workflow_base_guard': {'key': key, 'project': 'example', 'base_branch': 'main', 'candidates': []}})
            self.conn.execute('INSERT INTO jobs(id,project,title,goal,acceptance,harness,model,state,idem_key,created_at,meta) VALUES (?,?,?,?,?,?,?,?,?,?,?)', (jid,'example',node['title'],node['goal'],json.dumps(node['accept']),'codex','gpt-6.1-terra','queued',key,120,meta))
            self.conn.execute('INSERT INTO workflow_accounting_receipts VALUES (?,?,?,?,?,?,?)', ('example',key,jid,120,'main',workflow_recovery.payload(node['title'],node['goal'],node['accept'],node['role']),nonce))
            self.conn.execute('INSERT INTO workflow_disk_claims VALUES (?,?,?,?,?)', ('example',key,nonce,jid,6*disk_capacity.GIB))
            state['submitted'].append({'job':jid, 'ts':120})
        jobs=('j0','j1')
        self.conn.execute('BEGIN IMMEDIATE')
        try:
            def verify(): return authority.verify_queued(self.conn, now=150, approved_binding_sha256=pin, jobs=jobs, state=state)
            self.assertEqual(verify(), pin)
            for sql in ["UPDATE jobs SET cancel_requested=1 WHERE id='j0'", "UPDATE jobs SET cancel_requested='bad' WHERE id='j0'", "UPDATE jobs SET created_at=99 WHERE id='j0'", "UPDATE jobs SET created_at=151 WHERE id='j0'", "UPDATE jobs SET created_at=1e999 WHERE id='j0'", "UPDATE jobs SET created_at='bad' WHERE id='j0'", "UPDATE workflow_accounting_receipts SET ts=99 WHERE job='j0'", "UPDATE workflow_accounting_receipts SET ts=151 WHERE job='j0'", "UPDATE workflow_accounting_receipts SET ts=1e999 WHERE job='j0'", "UPDATE workflow_accounting_receipts SET ts='bad' WHERE job='j0'", "UPDATE jobs SET model='bad' WHERE id='j0'", "UPDATE jobs SET harness='mock' WHERE id='j0'", "UPDATE jobs SET meta='{}' WHERE id='j0'", "DELETE FROM workflow_accounting_receipts WHERE job='j0'", "DELETE FROM workflow_disk_claims WHERE job='j0'", "INSERT INTO requests(kind,job_id,payload,created_at) VALUES ('cancel','j0','{}',1)", "INSERT INTO tokens(hash,job_id,attempt_id,created_at) VALUES ('x','j0','a',1)", "INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at) VALUES ('j2','example','t','g','[]','codex','queued',1)"]:
                self.conn.execute('SAVEPOINT bad'); self.conn.execute(sql)
                with self.subTest(sql=sql), self.assertRaises(ValueError): verify()
                self.conn.execute('ROLLBACK TO bad'); self.conn.execute('RELEASE bad')
            self.conn.execute('SAVEPOINT timecheck')
            self.conn.execute("UPDATE jobs SET created_at=100 WHERE id='j0'")
            self.conn.execute("UPDATE workflow_accounting_receipts SET ts=100 WHERE job='j0'")
            state['submitted'][0]['ts'] = 100
            self.assertEqual(verify(), pin)
            self.conn.execute("UPDATE workflow_accounting_receipts SET ts=99 WHERE job='j0'")
            state['submitted'][0]['ts'] = 99
            with self.assertRaises(ValueError): verify()
            state['submitted'][0]['ts'] = 120
            self.conn.execute('ROLLBACK TO timecheck'); self.conn.execute('RELEASE timecheck')
            with self.assertRaises(ValueError): authority.verify_queued(self.conn, now=150, approved_binding_sha256=pin, jobs=jobs[::-1], state=state)
            with self.assertRaises(ValueError): authority.verify_queued(self.conn, now=150, approved_binding_sha256=pin, jobs=jobs, state={'submitted': []})
        finally: self.conn.rollback()

    def test_rejects_orphaned_claims_and_unknown_requests(self):
        authority = self.authority(); pin = authority.proposal_digest()
        cases = ["INSERT INTO requests(kind,payload,status,created_at) VALUES ('sync','{}','unknown',1)",
                 "INSERT INTO detached_launches(attempt_id,daemon_id) VALUES ('orphan','d')",
                 "INSERT INTO attempts(id,job_id,seq,round,kind,started_at,status) VALUES ('orphan','missing',1,0,'initial',1,'running')",
                 "INSERT INTO jobs(id,project,title,goal,acceptance,harness,state,created_at,cancel_requested) VALUES ('old','example','t','g','[]','codex','failed',1,1)"]
        for sql in cases:
            self.conn.execute('SAVEPOINT x'); self.conn.execute(sql)
            with self.subTest(sql=sql), self.assertRaises(ValueError): authority.verify_prequeue(self.conn, now=150, approved_binding_sha256=pin)
            self.conn.execute('ROLLBACK TO x'); self.conn.execute('RELEASE x')

    def test_old_approval_fails_after_reconstruction_with_config_changes(self):
        approved = self.authority().proposal_digest()
        original = self.project_file.read_text()
        changes = [('allowed = ["codex"]', 'allowed = ["mock"]'),
                   ('default = "codex"', 'default = "mock"'),
                   ('model="gpt-6.1-terra"', 'model="gpt-6.1-terra"\nfallback_model="gpt-6.1-terra"'),
                   ('[source]', '[data]\nmount_ro=["data"]\n[source]'),
                   ('remote_push = false', 'remote_push = true'),
                   ('[orchestrator]\nenabled = true', '[orchestrator]\nenabled = false'),
                   ('name = "Example project"', 'name = "Changed but safe"')]
        for old, new in changes:
            self.assertIn(old, original)
            self.project_file.write_text(original.replace(old, new))
            with self.subTest(new=new), self.assertRaises(ValueError):
                self.authority().verify_prequeue(self.conn, now=150, approved_binding_sha256=approved)
        self.project_file.write_text(original)
        self.assertEqual(self.authority().verify_prequeue(self.conn, now=150, approved_binding_sha256=approved), approved)

    def test_proposal_changes_for_approval_identity(self):
        from proctor.pair_authority import PairAuthority
        baseline = self.authority().proposal_digest()
        args = dict(run_id='run-1', nonce='nonce-1', issued_at=100, expires_at=200)
        for key, value in [('run_id','run-2'), ('nonce','nonce-2'), ('issued_at',101), ('expires_at',201)]:
            changed = dict(args); changed[key] = value
            other = PairAuthority(self.definition, 'example', self.base, ('left','right'), **changed)
            self.assertNotEqual(other.proposal_digest(), baseline)
            with self.assertRaises(ValueError): other.verify_prequeue(self.conn, now=150, approved_binding_sha256=baseline)

    def test_invalid_revocation_and_ambiguous_cancellation_fail_closed(self):
        authority = self.authority(); pin = authority.proposal_digest()
        for flag in (-1, 2, 'bad'):
            self.conn.execute('SAVEPOINT x')
            self.conn.execute('INSERT INTO tokens(hash,job_id,attempt_id,created_at,revoked) VALUES (?,?,?,?,?)', ('x','old','a',1,flag))
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                authority.verify_prequeue(self.conn, now=150, approved_binding_sha256=pin)
            self.conn.execute('ROLLBACK TO x'); self.conn.execute('RELEASE x')
        self.conn.execute('SAVEPOINT x')
        self.conn.execute('ALTER TABLE tokens RENAME TO original_tokens')
        self.conn.execute('CREATE TABLE tokens(revoked)')
        self.conn.execute('INSERT INTO tokens VALUES (NULL)')
        with self.assertRaises(ValueError): authority.verify_prequeue(self.conn, now=150, approved_binding_sha256=pin)
        self.conn.execute('ROLLBACK TO x'); self.conn.execute('RELEASE x')
        self.conn.execute('SAVEPOINT x')
        self.conn.execute('ALTER TABLE jobs RENAME TO original_jobs')
        self.conn.execute('CREATE TABLE jobs(id TEXT, state TEXT, cancel_requested, phase_container TEXT, current_attempt TEXT)')
        self.conn.execute("INSERT INTO jobs VALUES ('old','failed',NULL,NULL,NULL)")
        with self.assertRaises(ValueError): authority.verify_prequeue(self.conn, now=150, approved_binding_sha256=pin)
        self.conn.execute('ROLLBACK TO x'); self.conn.execute('RELEASE x')
