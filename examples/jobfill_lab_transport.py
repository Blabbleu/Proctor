"""Local process substitute for Docker in the offline pair demonstration.

Derived from the candidate lifecycle lab transport. It runs the repository's
runner scripts, but provides no container, UID, mount or network isolation.
Only fixed trusted fixture inputs may be used with it.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import signal
import stat
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SKILL_BYTES = b'Offline fixture instruction: normalize whitespace.\n'
SKILL_SHA256 = '9dd6723f4e354bfb30ba119e030821739be7cbaa72a75e365bbf8ce0c45362cf'


def fixture_export(source, clean, excludes, role):
    """Export only the exact two-file fixture, never a general rsync substitute."""
    source, clean, excludes = map(Path, (source, clean, excludes))
    if role not in ('title', 'company') or excludes.read_text() != '/.proctor-*\n':
        raise ValueError('unexpected fixture export policy')
    if {p.name for p in source.iterdir()} != {'.git', 'title.py', 'company.py'}:
        raise ValueError('unexpected fixture workspace entries')
    if {p.name for p in clean.iterdir()} != {'.git', 'title.py', 'company.py'}:
        raise ValueError('unexpected fixture base entries')
    base = b'def normalize(value):\n    return value\n'
    output = b'def normalize(value):\n    return " ".join(value.split())\n'
    for name in ('title', 'company'):
        src, dst = source / (name + '.py'), clean / (name + '.py')
        if (not stat.S_ISREG(src.lstat().st_mode) or not stat.S_ISREG(dst.lstat().st_mode)
                or src.read_bytes() != (output if name == role else base) or dst.read_bytes() != base):
            raise ValueError('unexpected fixture file')
    (clean / (role + '.py')).write_bytes(output)


class LocalTransport:
    def __init__(self, root, roles, outputs):
        self.root, self.roles, self.outputs = root, roles, outputs
        self.created, self.children, self.starts, self.invocations, self.inspections = {}, {}, [], [], []
        self.detached_groups = set()
        self.skill = root / 'fixture-skill.txt'
        self.skill.write_bytes(SKILL_BYTES)
        self.skill.chmod(0o400)
        self.fail_joined = False
        self.joined_job = None
        self.rsync = os.environ.get('PROCTOR_PAIR_TEST_RSYNC')
        if self.rsync is not None:
            binary = Path(self.rsync)
            if (not binary.is_absolute() or not binary.is_file() or not os.access(binary, os.X_OK)
                    or hashlib.sha256(binary.read_bytes()).hexdigest() != '43f5a68c1ecfe295022fd2b413f4388e9b331c0bd708b6b39867d901b22b908d'):
                raise ValueError('unexpected lab rsync binary')

    def close(self):
        for child in self.children.values():
            if child.poll() is None:
                if child.pid in self.detached_groups:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                else:
                    child.terminate()
        for child in self.children.values():
            try:
                child.wait(timeout=3)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=3)
            if child.stdin is not None:
                child.stdin.close()

    @staticmethod
    def options(spec):
        mounts = {v[1]: v[0] for v in (spec[i+1].split(':') for i, a in enumerate(spec[:-1]) if a == '-v')}
        env = dict(spec[i+1].split('=', 1) for i, a in enumerate(spec[:-1]) if a == '-e')
        labels = dict(spec[i+1].split('=', 1) for i, a in enumerate(spec[:-1]) if a == '--label')
        return mounts, env, labels

    def runner(self, mounts, env, name, role=None):
        directory = self.root / ('transport-' + name)
        directory.mkdir(mode=0o700)
        work = directory / 'check-work'
        work.mkdir()
        paths = dict(mounts)
        paths.setdefault('/work', str(work))
        paths.setdefault('/job/data', str(directory / 'no-data'))
        paths.setdefault('/job/ro', str(directory / 'no-ro'))
        runner, checks = directory / 'run.sh', directory / 'checks.py'
        for path in [*paths.values(), str(runner), str(checks), str(ROOT)]:
            if not re.fullmatch(r'/[A-Za-z0-9_./-]+', path):
                raise ValueError('unsafe translated fixture path')
        text = (ROOT / 'runner/run.sh').read_text()
        transfer = '  rsync -a --delete --no-specials --no-devices "${excludes[@]}" /w/ "$clean/" || exit 52'
        if self.rsync is not None:
            replacement = '  "$PAIR_RSYNC" -a --delete --no-specials --no-devices "${excludes[@]}" /w/ "$clean/" || exit 52'
        else:
            if role is not None and role not in ('title', 'company'):
                raise ValueError('unexpected fixture role')
            replacement = '  PAIR_FIXTURE_EXPORT'
        if text.count(transfer) != 1:
            raise ValueError('runner export command changed')
        text = text.replace(transfer, replacement)
        paths.update({'/opt/proctor/run.sh': str(runner), '/opt/proctor/checks.py': str(checks),
                      '/opt/proctor/gitconfig': str(ROOT / 'runner/gitconfig')})
        pattern = re.compile('|'.join(re.escape(x) for x in sorted(paths, key=len, reverse=True)))
        text = pattern.sub(lambda m: paths[m.group()], text)
        if self.rsync is None:
            text = text.replace('PAIR_FIXTURE_EXPORT',
                '/usr/bin/python3 -B ' + str(Path(__file__).resolve())
                + ' fixture-export ' + paths['/w'] + '/ "$clean/" '
                + paths['/job/in'] + '/export-exclude.txt ' + (role or 'none') + ' || exit 52') if role else text
        runner.write_text(text)
        checks.write_text((ROOT / 'runner/checks.py').read_text().replace('cwd="/work"', 'cwd=' + repr(paths['/work'])))
        process_env = {'PATH': '/usr/bin:/bin', 'HOME': str(directory), 'GIT_CONFIG_NOSYSTEM': '1'}
        if self.rsync is not None:
            process_env['PAIR_RSYNC'] = self.rsync
        process_env.update({k: v for k, v in env.items() if k != 'HOME' and not k.startswith('GIT_')})
        return runner, process_env, work

    def __call__(self, *args, **kwargs):
        def result(out='', rc=0):
            return subprocess.CompletedProcess(args, rc, out, '')
        if args[:2] == ('image', 'inspect') or args[0] == 'rm':
            return result()
        if args[0] == 'create':
            cid = format(len(self.created) + 1, '064x')
            self.created[cid] = args
            return result(cid)
        if args[0] == 'run' and args[-1] == 'clone':
            mounts, env, _ = self.options(args)
            for cmd in (['git', 'clone', '-q', '--no-hardlinks', '--no-checkout', mounts['/mirror'], mounts['/work']],
                        ['git', '-C', mounts['/work'], 'checkout', '-q', '-b', env['PROCTOR_BRANCH'], env['PROCTOR_COMMIT']]):
                subprocess.run(cmd, check=True, capture_output=True, timeout=20)
            return result()
        if args[0] == 'run' and args[-1] == 'export':
            mounts, env, labels = self.options(args)
            runner, procenv, _ = self.runner(mounts, env, labels['proctor.job'] + '-export', self.roles[labels['proctor.job']])
            proc = subprocess.run(['/bin/bash', str(runner), 'export'], env=procenv, text=True, capture_output=True, timeout=30)
            self.invocations.append(('export', labels['proctor.job'], env['PROCTOR_BASE'], proc.returncode))
            return subprocess.CompletedProcess(args, proc.returncode, proc.stdout, proc.stderr)
        if args[0] == 'inspect':
            cid = args[-1]
            self.inspections.append(cid)
            spec = self.created[cid]
            _, _, labels = self.options(spec)
            child = self.children[cid]
            code = child.poll()
            running = code is None
            state = {'Status': 'running' if running else 'exited', 'Running': running, 'Paused': False,
                     'Restarting': False, 'Dead': False, 'Pid': child.pid if running else 0,
                     'ExitCode': 0 if running else (137 if code < 0 else code)}
            name = spec[spec.index('--name') + 1]
            return result('\t'.join((cid, '/' + name, json.dumps(state), json.dumps(labels))))
        if args[0] == 'kill':
            self.children[args[1]].kill()
            return result()
        if args[0] == 'wait':
            code = self.children[args[1]].wait(timeout=3)
            return result(str(137 if code < 0 else code))
        if args[0] == 'start':
            cid = args[1]
            if cid in self.children:
                raise ValueError('duplicate start')
            mounts, env, labels = self.options(self.created[cid])
            phase, jid = labels['proctor.phase'], labels['proctor.job']
            if phase == 'baseline' or phase.startswith('validate-'):
                runner, procenv, work = self.runner(mounts, env, cid)
                if self.fail_joined and jid == self.joined_job:
                    (Path(procenv['HOME']) / 'fail-check').touch()
                child = subprocess.Popen(['/bin/bash', str(runner), 'checks'], env=procenv, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.invocations.append((phase, jid, env['PROCTOR_COMMIT'], str(work)))
            elif phase == 'worker-r0':
                role = self.roles[jid]
                out = mounts['/job/out']
                if role not in ('title', 'company'):
                    raise ValueError('unexpected fixed worker role')
                argv = [str(ROOT / 'examples/jobfill_fixture_worker.py'), role, out, str(self.skill)]
                if '/opt/proctor/mock/mock.sh' in mounts:
                    spec = self.created[cid]
                    for dest in ('/job/in', '/opt/proctor/mock/mock.sh', '/opt/proctor/mock/original.sh', '/opt/proctor/mock/skill-verifier.py'):
                        if dest not in mounts or mounts[dest] + ':' + dest + ':ro' not in spec:
                            raise ValueError('missing read-only mock skill mount')
                    detached = '/job/fixture-control' in mounts
                    expected_original = (Path(mounts['/job/in']) / 'jobfill-original.sh' if detached
                                         else ROOT / 'runner/mock/mock.sh')
                    expected_verifier = (Path(mounts['/job/in']) / 'mock_skill_worker.py' if detached
                                         else ROOT / 'proctor/mock_skill_worker.py')
                    if (Path(mounts['/opt/proctor/mock/skill-verifier.py']).resolve() != expected_verifier
                            or expected_verifier.read_bytes() != (ROOT / 'proctor/mock_skill_worker.py').read_bytes()
                            or Path(mounts['/opt/proctor/mock/original.sh']).resolve() != expected_original):
                        raise ValueError('unexpected mock skill executable')
                    wrapper = Path(mounts['/opt/proctor/mock/mock.sh']).read_text()
                    match = re.fullmatch(r'#!/bin/bash\npython3 /opt/proctor/mock/skill-verifier.py ([0-9a-f]{64}) < /job/in/skill-payload.json > /job/out/skill-evidence.json \|\| exit 78\nexec bash /opt/proctor/mock/original.sh\n', wrapper)
                    if not match:
                        raise ValueError('unexpected mock skill wrapper')
                    # Execute the actual mounted verifier and bound pin before
                    # the fixed fixture worker; translate only mount paths.
                    translated = self.root / ('worker-wrapper-' + cid + '.sh')
                    verify = wrapper.removesuffix('exec bash /opt/proctor/mock/original.sh\n')
                    verify = verify.replace('/opt/proctor/mock/skill-verifier.py',
                                            shlex.quote(mounts['/opt/proctor/mock/skill-verifier.py']))
                    verify = verify.replace('/job/in/skill-payload.json',
                                            shlex.quote(str(Path(mounts['/job/in']) / 'skill-payload.json')))
                    verify = verify.replace('/job/out/skill-evidence.json',
                                            shlex.quote(str(Path(out) / 'skill-evidence.json')))
                    if detached:
                        for dest, filename in (('/opt/proctor/jobfill/jobfill_fixture_runner.sh', 'jobfill_fixture_runner.sh'),
                                               ('/opt/proctor/jobfill/jobfill_fixture_worker.py', 'jobfill_fixture_worker.py')):
                            snapshot = Path(mounts['/job/in']) / filename
                            if (dest not in mounts or mounts[dest] + ':' + dest + ':ro' not in spec
                                    or Path(mounts[dest]).resolve() != snapshot
                                    or snapshot.read_bytes() != (ROOT / 'examples' / filename).read_bytes()):
                                raise ValueError('unexpected detached fixture mount')
                        if mounts['/job/fixture-control'] + ':/job/fixture-control:ro' not in spec:
                            raise ValueError('fixture control must be read-only')
                        original = Path(mounts['/opt/proctor/mock/original.sh']).read_text()
                        for source, target in (('/opt/proctor/jobfill/jobfill_fixture_runner.sh', mounts['/opt/proctor/jobfill/jobfill_fixture_runner.sh']),
                                               ('/job/fixture-control', mounts['/job/fixture-control']),
                                               ('/job/out', out), ('/job/in', mounts['/job/in'])):
                            original = original.replace(source, shlex.quote(target))
                        translated_original = self.root / ('worker-original-' + cid + '.sh')
                        translated_original.write_text(original)
                        translated.write_text(verify + 'exec bash ' + shlex.quote(str(translated_original)) + '\n')
                        child = subprocess.Popen(['/bin/bash', '-c', 'exec bash "$1" > "$2/worker.jsonl" 2> "$2/worker.stderr"',
                                                  'fixture', str(translated), out], cwd=mounts['/work'],
                                                 env={'PATH': '/usr/bin:/bin', 'PROCTOR_ATTEMPT': env['PROCTOR_ATTEMPT']},
                                                 stdin=subprocess.DEVNULL, start_new_session=True)
                        self.detached_groups.add(child.pid)
                    else:
                        translated.write_text(verify + 'exec "$@"\n')
                        argv = ['/bin/bash', str(translated), *argv]
                if '/job/fixture-control' not in mounts:
                    child = subprocess.Popen(argv,
                                             cwd=mounts['/work'], env={'PATH': '/usr/bin:/bin'}, stdin=subprocess.PIPE,
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                raise ValueError('unexpected phase ' + phase)
            self.children[cid] = child
            self.starts.append(cid)
            return result(cid)
        raise ValueError('unexpected Docker command: ' + repr(args))


if __name__ == '__main__':
    if len(sys.argv) != 6 or sys.argv[1] != 'fixture-export':
        raise SystemExit('unsupported invocation')
    fixture_export(*sys.argv[2:])
