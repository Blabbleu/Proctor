"""Exercise the actual sync-to-worker transition with a disposable Git bundle."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock

from proctor.supervisor import Blocked, Supervisor


class WorkflowSyncGuardTests(unittest.TestCase):
    def test_rewind_missing_proof_and_wrong_target_block_before_image_or_worker(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = root / 'source'
            def git(*args):
                return subprocess.run(['git', *map(str, args)], check=True, capture_output=True, text=True).stdout.strip()
            git('init', '-q', '-b', 'main', repo)
            def commit(msg):
                git('-C', repo, '-c', 'user.name=Test', '-c', 'user.email=t@example.invalid', 'commit', '-q', '--allow-empty', '-m', msg)
                return git('-C', repo, 'rev-parse', 'HEAD')
            base, candidate = commit('base'), commit('candidate')
            # Keep the candidate object available even though main no longer contains it.
            git('-C', repo, 'branch', 'held', candidate)
            git('-C', repo, 'update-ref', 'refs/heads/main', base, candidate)
            bundle = root / 'sync.bundle'
            git('-C', repo, 'bundle', 'create', bundle, '--branches')
            sup = Mock(spec=Supervisor)
            sup.request_result.return_value = ({'bundle': str(bundle), 'head': base}, {'status': 'done'})
            sup.mirror.return_value = root / 'mirror.git'
            sup.job_mirror.side_effect = lambda job: Supervisor.job_mirror(sup, job)
            sup.import_mirror.side_effect = lambda job, project, res: Supervisor.import_mirror(sup, job, project, res)
            project = {'id': 'sample', 'base_branch': 'main', 'data': {'copy': [], 'mount_ro': []}}
            key = 'workflow-' + 'f' * 64 + '-child'
            for proof in [None, {'base_branch':'other','project':'sample','key':key,'candidates':[base]},
                          {'base_branch':'main','project':'sample','key':key,'candidates':[candidate]}]:
                with self.subTest(proof=proof):
                    meta = {'sync_req': 1, 'origin': 'orchestrator'}
                    if proof is not None:
                        meta['workflow_base_guard'] = proof
                    job = {'id':'j-test','idem_key':key,'project':'sample','meta':json.dumps(meta)}
                    with self.assertRaisesRegex(Blocked, 'workflow'):
                        Supervisor.step_sync(sup, job, project)
                    sup.upd.assert_not_called()
                    sup.ensure_project_image.assert_not_called()
                    sup.launch_checks.assert_not_called()
