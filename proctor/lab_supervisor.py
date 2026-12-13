"""Explicitly constructed isolated lab supervisor; never selected by the CLI.

The caller owns the separate ledger, private root, trusted identity map and
project loader, and must exclude concurrent writers. This is not a sandbox or
an authorization to use production sources, broker, services or providers.
"""
import json
import os
import sqlite3
from types import MappingProxyType

from proctor import db, private_git_lab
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
