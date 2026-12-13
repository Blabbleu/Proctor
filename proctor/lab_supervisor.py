"""Explicitly constructed isolated lab supervisor; never selected by the CLI.

The caller owns the separate ledger, private root, trusted identity map and
project loader, and must exclude concurrent writers. This is not a sandbox or
an authorization to use production sources, broker, services or providers.
"""
import json
import math
import os
import re
import sqlite3
from types import MappingProxyType

from proctor import db, private_git_lab
from proctor.common import now, read_regular_bytes
from proctor.supervisor import Blocked, Supervisor


class LabSupervisor(Supervisor):
    def __init__(self, conn, side_ledger, root, identities, project_loader):
        if conn is side_ledger:
            raise ValueError('lab side ledger must be separate')
        main_paths = {r[2] for r in conn.execute('PRAGMA database_list') if r[2]}
        side_paths = {r[2] for r in side_ledger.execute('PRAGMA database_list') if r[2]}
        main_files = {(os.stat(p).st_dev, os.stat(p).st_ino) for p in main_paths}
        side_files = {(os.stat(p).st_dev, os.stat(p).st_ino) for p in side_paths}
        if main_files & side_files:
            raise ValueError('lab side ledger must be separate')
        if not callable(project_loader):
            raise ValueError('trusted project loader required')
        copied = json.loads(json.dumps(identities))
        if not isinstance(copied, dict):
            raise ValueError('trusted job identities required')
        for jid, identity in copied.items():
            private_git_lab._identity(identity)
            if jid != identity['job']:
                raise ValueError('job identity mismatch')
        self.conn = conn
        self.side_ledger = side_ledger
        self.root = root
        self.identities = MappingProxyType({k: MappingProxyType(v) for k, v in copied.items()})
        self.project_loader = project_loader

    def mirror(self, pid):
        raise Blocked('blocked_environment', 'lab jobs cannot access shared mirrors')

    def _identity(self, job, project=None, allow_unset=False):
        try:
            identity = dict(self.identities[job['id']])
            current = db.job(self.conn, job['id'])
            if current is None:
                raise ValueError('missing authoritative job')
            for key in ('id', 'project', 'base_branch', 'base_commit', 'idem_key'):
                if job[key] != current[key]:
                    raise ValueError('stale job')
            branch_unset = allow_unset and current['state'] == 'queued' and current['base_branch'] is None
            if (current['project'] != identity['project']
                    or (current['base_branch'] != identity['branch'] and not branch_unset)
                    or (current['base_commit'] != identity['base'] and not (allow_unset and current['base_commit'] is None))):
                raise ValueError('job identity drift')
            trusted = self.project_loader(identity['project'])
            for p in (trusted,) if project is None else (trusted, project):
                if (p['id'] != identity['project'] or p['base_branch'] != identity['branch']
                        or p['source']['path'] != identity['source']):
                    raise ValueError('project identity drift')
            return identity
        except (KeyError, IndexError, TypeError, ValueError, sqlite3.Error) as exc:
            raise Blocked('blocked_environment', 'lab identity missing or changed') from exc

    def job_mirror(self, job):
        identity = self._identity(job)
        try:
            return private_git_lab.resolve(self.side_ledger, self.root, identity)
        except private_git_lab.PrivateGitError as exc:
            raise Blocked('blocked_environment', 'lab private store unavailable') from exc

    def import_mirror(self, job, project, res):
        identity = self._identity(job, project, allow_unset=True)
        if res.get('head') != identity['base']:
            raise Blocked('blocked_environment', 'lab reported base changed')
        try:
            mirror = private_git_lab.import_bundle(self.side_ledger, self.root, res['bundle'], identity)
        except (private_git_lab.PrivateGitError, KeyError, TypeError) as exc:
            raise Blocked('blocked_environment', 'lab private import failed') from exc
        return mirror, identity['base']

    def step_sync(self, job, project):
        self._identity(job, project, allow_unset=True)
        return super().step_sync(job, project)

    def ensure_project_image(self, job, project):
        self._identity(job, project)
        self.job_mirror(job)
        return super().ensure_project_image(job, project)

    def launch_checks(self, job, project, stage, commit):
        self._identity(job, project)
        self.job_mirror(job)
        return super().launch_checks(job, project, stage, commit)

    def collect_checks(self, job, stage, commit):
        """Validate the entire lab report and trusted log inventory before writes.

        A lab run fails closed even on pre-existing or optional failures. A
        replay after partial lifecycle completion is held, not duplicated.
        """
        def reject(message):
            raise Blocked('blocked_environment', 'lab check evidence: ' + message)

        def unique_pairs(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError('duplicate JSON key')
                result[key] = value
            return result

        if (not re.fullmatch(r'baseline|validate-r[0-9]+', stage)
                or not isinstance(commit, str)
                or not re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', commit)):
            reject('invalid phase or commit')
        if self.conn.execute('SELECT 1 FROM checks WHERE job_id=? AND stage=? LIMIT 1',
                             (job['id'], stage)).fetchone():
            reject('phase already collected')
        out = self.jdir(job['id']) / 'out' / stage
        try:
            project = self.project_loader(job['project'])
            specs = project['checks']
            names = [c['name'] for c in specs]
            if (not isinstance(specs, list) or len(set(names)) != len(names)
                    or not all(isinstance(n, str) and re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,30}', n) for n in names)):
                raise ValueError('invalid registered checks')
            report = json.loads(read_regular_bytes(out / 'checks.json', 2_000_000).decode('utf-8'),
                                object_pairs_hook=unique_pairs,
                                parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite JSON')))
            if (not isinstance(report, dict) or report.get('commit') != commit
                    or report.get('prepare_ok') is not True
                    or not isinstance(report.get('prepare'), list)
                    or not isinstance(report.get('checks'), list)
                    or len(report['prepare']) != len(project['prepare'])
                    or len(report['checks']) != len(specs)):
                raise ValueError('incomplete report or wrong commit')
            def successful(item):
                duration = item.get('seconds')
                return (type(item.get('exit')) is int and item['exit'] == 0
                        and item.get('status') == 'pass'
                        and type(duration) in (int, float) and math.isfinite(duration) and duration >= 0)
            for index, (step, expected) in enumerate(zip(report['prepare'], project['prepare'])):
                if (not isinstance(step, dict) or step.get('command') != expected
                        or step.get('log') != f'prepare-{index}.log' or not successful(step)):
                    raise ValueError('prepare failed or differs from registry')
            for item, spec in zip(report['checks'], specs):
                name = spec['name']
                if (not isinstance(item, dict) or item.get('name') != name
                        or item.get('command') != spec['command']
                        or type(item.get('required')) is not bool
                        or item['required'] != spec.get('required', True)
                        or item.get('log') != 'logs/' + name + '.log'
                        or not successful(item)):
                    raise ValueError('check failed or differs from registry')
            # Never construct a path from report fields. Read all logs safely
            # before creating artifacts or writing even a single passing row.
            for index in range(len(project['prepare'])):
                read_regular_bytes(out / 'logs' / f'prepare-{index}.log', 1_000_000, tail=True)
            logs = [read_regular_bytes(out / 'logs' / (name + '.log'), 1_000_000, tail=True)
                    .decode('utf-8', 'replace') for name in names]
        except (OSError, ValueError, TypeError, KeyError, UnicodeError, OverflowError) as exc:
            raise Blocked('blocked_environment', 'lab check evidence invalid or incomplete') from exc

        art = self.mkdir(self.jdir(job['id']) / 'artifacts' / 'checks' / stage)
        self.conn.execute('SAVEPOINT lab_checks')
        try:
            for item, name, text in zip(report['checks'], names, logs):
                dst = art / (name + '.log')
                fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                with os.fdopen(fd, 'w', encoding='utf-8') as f:
                    f.write(text)
                self.conn.execute('INSERT INTO checks(job_id,stage,name,command,required,commit_sha,exit_code,duration,status,log_path,ts) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                                  (job['id'], stage, name, item['command'], int(item['required']), commit,
                                   item['exit'], item['seconds'], item['status'], str(dst), now()))
                item['tail'] = text[-4000:]
            self.conn.execute('RELEASE SAVEPOINT lab_checks')
        except Exception:
            self.conn.execute('ROLLBACK TO SAVEPOINT lab_checks')
            self.conn.execute('RELEASE SAVEPOINT lab_checks')
            raise
        report['rows'] = list(report['checks'])
        return report

    def after_baseline(self, job, project, exit_code):
        if type(exit_code) is not int or exit_code != 0:
            raise Blocked('blocked_environment', 'lab baseline runner did not exit successfully')
        return super().after_baseline(job, project, exit_code)

    def after_validate(self, job, project, exit_code):
        if type(exit_code) is not int or exit_code != 0:
            raise Blocked('blocked_environment', 'lab validator did not exit successfully')
        return super().after_validate(job, project, exit_code)

    def step_publish(self, job, project):
        self._identity(job, project)
        self.job_mirror(job)
        return super().step_publish(job, project)

    def advance(self, job):
        # A restart must not advance a later phase without its private store.
        if job['step'] != 'sync':
            self.job_mirror(job)
        return super().advance(job)

    def launch_worker(self, job, project, prompt, resume):
        self._identity(job, project)
        self.job_mirror(job)
        return super().launch_worker(job, project, prompt, resume)
