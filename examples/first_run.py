#!/usr/bin/env python3
"""Run a fixed, local-only mock supervisor fixture; not a production sandbox."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from proctor import db, supervisor


def command(*args, cwd=None, env=None):
    return subprocess.run(args, cwd=cwd, env=env, check=True, capture_output=True, text=True, timeout=30).stdout


def run_fixture(root, scenario='good'):
    # The fixture contains only fixed, trusted mock code; no operator project is read.
    if scenario not in ('good', 'bad'):
        raise ValueError('unsupported fixture scenario')
    supervisor.STATE = root
    check_command = shlex.join([sys.executable, '-I', '-c', "import runpy; d=runpy.run_path('tests/test_proctor_mock.py'); d['test_proctor_mock_regression']()"])
    env = {'PATH': '/usr/bin:/bin', 'HOME': str(root), 'LANG': 'C.UTF-8', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_TERMINAL_PROMPT': '0'}
    repo = root / 'source'
    repo.mkdir()
    command('git', 'init', '-q', str(repo), env=env)
    (repo / 'README').write_text('Disposable sample\n')
    command('git', 'add', 'README', cwd=repo, env=env)
    command('git', '-c', 'user.name=Sample', '-c', 'user.email=sample@localhost', 'commit', '-qm', 'base', cwd=repo, env=env)
    base = command('git', 'rev-parse', 'HEAD', cwd=repo, env=env).strip()
    mirror = root / 'mirror.git'
    command('git', 'clone', '-q', '--bare', str(repo), str(mirror), env=env)
    work = root / 'work'
    command('git', 'clone', '-q', str(mirror), str(work), env=env)
    jid = 'sample-' + uuid.uuid4().hex
    jobdir = root / 'jobs' / jid
    out = jobdir / 'out' / 'worker-r0'
    out.mkdir(parents=True)
    (jobdir / 'artifacts').mkdir()
    conn = db.connect(root / 'fixture.db')
    db.init(conn)
    conn.execute("INSERT INTO jobs(id, project, title, goal, acceptance, harness, state, created_at, base_commit, meta, notify) VALUES (?,?,?,?,?,?,?,?,?,?,0)",
                 (jid, 'proctor-sample', 'Mock fixture', 'Add a sample regression', '[]', 'mock', 'implementing', supervisor.now(), base, '{"baseline":{"sample":"pass"}}'))

    class FixtureSupervisor(supervisor.Supervisor):
        def jdir(self, job_id):
            return jobdir

        def mirror(self, pid):
            return mirror

        def export(self, job, tag):
            # Do not trust the worker's index or Git metadata, even in this fixed fixture.
            clean = root / 'export'
            command('git', 'clone', '-q', str(mirror), str(clean), env=env)
            shutil.copytree(work / 'tests', clean / 'tests')
            command('git', 'add', '-A', cwd=clean, env=env)
            patch = jobdir / 'artifacts' / (tag + '.patch')
            patch.write_text(command('git', 'diff', '--cached', '--binary', '--full-index', base, cwd=clean, env=env))
            return patch

        def launch_checks(self, job, project, stage, commit):
            # Pin the trusted configured policy before the check process runs.
            if commit != job["candidate_commit"]:
                raise RuntimeError("check commit mismatch")
            self.checks_spec(job, project, stage)
            aid, _ = self.new_attempt(job, stage)
            # Separate checkout and process, after the candidate was frozen.
            checkout = root / 'check'
            command('git', 'clone', '-q', '--no-checkout', str(mirror), str(checkout), env=env)
            command('git', 'checkout', '-q', '--detach', commit, cwd=checkout, env=env)
            actual = command('git', 'rev-parse', 'HEAD', cwd=checkout, env=env).strip()
            if actual != commit:
                raise RuntimeError('check checkout differs from candidate')
            check = subprocess.run(['bash', '-c', project['checks'][0]['command']], cwd=checkout, env=env, capture_output=True, text=True, timeout=30)
            outdir = jobdir / 'out' / stage
            (outdir / 'logs').mkdir(parents=True, exist_ok=True)
            (outdir / 'logs/sample.log').write_text(check.stdout + check.stderr)
            report = {'commit': actual, 'prepare': [], 'prepare_ok': True, 'checks': [{'name': 'sample', 'command': check_command, 'required': True, 'exit': check.returncode, 'seconds': 0, 'status': 'pass' if check.returncode == 0 else 'fail', 'log': 'logs/sample.log'}]}
            (outdir / 'checks.json').write_text(json.dumps(report))
            self.end_attempt(aid, 'ok', 0)

    s = object.__new__(FixtureSupervisor)
    s.conn = conn
    try:
        aid, _ = s.new_attempt(db.job(conn, jid), 'initial')
        worker_env = dict(env, PROCTOR_MOCK=scenario, PROCTOR_ROUND='0', PROCTOR_REPORT=str(out / 'report.json'), PROCTOR_CHECKPOINT=str(out / 'checkpoint.log'))
        worker = subprocess.run(['bash', str(ROOT / 'runner/mock/mock.sh')], cwd=work, env=worker_env, capture_output=True, text=True, timeout=30)
        (out / 'worker.jsonl').write_text(worker.stdout)
        (out / 'worker.stderr').write_text(worker.stderr)
        s.end_attempt(aid, 'ok' if worker.returncode == 0 else 'exit', worker.returncode)
        if worker.returncode != 0:
            raise RuntimeError('mock worker failed')
        project = {'prepare': [], 'checks': [{'name': 'sample', 'command': check_command, 'required': True}], 'limits': {'max_patch_kb': 1024, 'repair_rounds': 0}, 'protected_paths': [], 'roles': {}}
        s.after_worker(db.job(conn, jid), project, worker.returncode)
        job = db.job(conn, jid)
        if job['state'] != 'validating' or not re.fullmatch('[0-9a-f]{40}', job['candidate_commit'] or ''):
            raise RuntimeError('candidate not frozen')
        s.after_validate(job, project, 0)
        job = db.job(conn, jid)
        rows = conn.execute("SELECT * FROM checks WHERE job_id=? AND stage='validate-r0'", (jid,)).fetchall()
        if job['state'] != 'publishing' or len(rows) != 1 or rows[0]['name'] != 'sample' or rows[0]['status'] != 'pass' or rows[0]['exit_code'] != 0 or rows[0]['commit_sha'] != job['candidate_commit']:
            raise RuntimeError('independent candidate check did not pass')
        return {'schema': 1, 'project': 'proctor-sample', 'job_id': jid, 'candidate_sha': job['candidate_commit'], 'check': 'sample', 'passed': True}
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--receipt', required=True, type=Path, help='new receipt file; existing files are never overwritten')
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error('run as an ordinary user, not root')
    if args.receipt.exists() or args.receipt.is_symlink():
        parser.error('receipt destination already exists')
    with tempfile.TemporaryDirectory(prefix='proctor-first-run-') as tmp:
        receipt = run_fixture(Path(tmp))
    # O_EXCL rejects races and symlinks, and is deliberately the first write outside the fixture.
    fd = os.open(args.receipt, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(receipt, f, sort_keys=True)
        f.write('\n')
    print(json.dumps(receipt, sort_keys=True))


if __name__ == '__main__':
    main()
