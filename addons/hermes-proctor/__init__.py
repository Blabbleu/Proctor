"""Read a narrowly scoped, operator-provided Proctor sample receipt."""
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

MAX_BYTES = 4096


class ReceiptError(Exception):
    """The receipt is absent, unreadable, or invalid."""


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate key')
        result[key] = value
    return result


def read_receipt(home):
    """Read one bounded regular file without following the receipt path's links."""
    if not all(hasattr(os, flag) for flag in ('O_NOFOLLOW', 'O_DIRECTORY', 'O_NONBLOCK')):
        raise ReceiptError('secure file access is unavailable on this platform')
    fds = []
    try:
        directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        fd = os.open(os.fspath(home), directory_flags)
        fds.append(fd)
        for name in ('plugin-data', 'proctor'):
            fd = os.open(name, directory_flags, dir_fd=fd)
            fds.append(fd)
        fd = os.open('receipt.json', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        fds.append(fd)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
            raise ValueError('not a bounded regular file')
        data = b''
        while len(data) <= MAX_BYTES:
            chunk = os.read(fd, MAX_BYTES + 1 - len(data))
            if not chunk:
                break
            data += chunk
        if len(data) > MAX_BYTES:
            raise ValueError('file too large')
        value = json.loads(data.decode('utf-8'), object_pairs_hook=_pairs)
        if (not isinstance(value, dict) or set(value) != {'schema', 'project', 'job_id', 'candidate_sha', 'check', 'passed'}
                or type(value['schema']) is not int or value['schema'] != 1
                or value['project'] != 'proctor-sample' or value['check'] != 'sample'
                or value['passed'] is not True
                or not isinstance(value['job_id'], str)
                or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}', value['job_id'])
                or not isinstance(value['candidate_sha'], str)
                or not re.fullmatch(r'[0-9a-fA-F]{40}', value['candidate_sha'])):
            raise ValueError('invalid schema')
        return value
    except (OSError, ValueError, UnicodeError, TypeError, RecursionError) as exc:
        raise ReceiptError('receipt missing, unreadable, or invalid') from exc
    finally:
        for fd in reversed(fds):
            os.close(fd)


def demo():
    """Run the bundled worker and an independent check in disposable storage."""
    git = '/usr/bin/git'
    if not os.path.isfile(git) or not os.access(git, os.X_OK):
        raise RuntimeError('demo requires trusted Git at /usr/bin/git')
    bundle = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix='hermes-proctor-') as temp:
        base = Path(temp)
        repo, hooks, template, home = (base / name for name in ('repo', 'hooks', 'template', 'home'))
        for directory in (repo, hooks, template, home):
            directory.mkdir(mode=0o700)
        # Deliberately replace, rather than filter, the inherited environment.
        env = {'PATH': '/usr/bin:/bin', 'HOME': str(home), 'XDG_CONFIG_HOME': str(home),
               'LC_ALL': 'C', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null',
               'GIT_CONFIG_SYSTEM': '/dev/null', 'GIT_ATTR_NOSYSTEM': '1',
               'GIT_TERMINAL_PROMPT': '0', 'GIT_CONFIG_COUNT': '0',
               'GIT_AUTHOR_NAME': 'Proctor Sample', 'GIT_AUTHOR_EMAIL': 'sample@localhost',
               'GIT_COMMITTER_NAME': 'Proctor Sample', 'GIT_COMMITTER_EMAIL': 'sample@localhost'}
        git_base = [git, '-c', 'core.hooksPath=' + str(hooks), '-c', 'commit.gpgSign=false',
                    '-c', 'core.fsmonitor=false', '--no-replace-objects']
        def run(command):
            return subprocess.run(command, cwd=repo, env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=15).stdout
        try:
            run(git_base + ['init', '--quiet', '--template=' + str(template)])
            run([sys.executable, '-I', str(bundle / 'sample_worker.py')])
            run(git_base + ['add', '--', 'candidate.txt'])
            run(git_base + ['commit', '--quiet', '-m', 'Local sample candidate'])
            commit = run(git_base + ['rev-parse', '--verify', 'HEAD']).decode('ascii').strip()
            if not re.fullmatch(r'[0-9a-f]{40}', commit):
                raise ValueError('unexpected Git object format')
            check = run([sys.executable, '-I', str(bundle / 'sample_check.py'), git, commit, str(hooks)])
            if check != b'PASS: independent committed-content check\n':
                raise ValueError('unexpected check output')
        except (OSError, subprocess.SubprocessError, ValueError, UnicodeError) as exc:
            raise RuntimeError('local sample failed; no supervisor receipt was created') from exc
        print('LOCAL SAMPLE — not a supervisor receipt or an arbitrary-code sandbox')
        print('Candidate commit: ' + commit)
        print(check.decode('ascii').strip())
        print('Temporary repository removed after this command.')
        return commit


def setup_cli(parser):
    sub = parser.add_subparsers(dest='proctor_action', required=True)
    sub.add_parser('status', help='Read the operator-provided sample receipt')
    sub.add_parser('demo', help='Run the fixed, disposable local sample')


def run_cli(args):
    if args.proctor_action == 'demo':
        try:
            demo()
        except RuntimeError as exc:
            print(str(exc), file=sys.stderr)
            raise SystemExit(1)
        return
    from hermes_cli.config import get_hermes_home
    show_status(get_hermes_home())


def show_status(home):
    try:
        receipt = read_receipt(home)
    except ReceiptError as exc:
        print('No valid supervisor sample receipt: ' + str(exc))
        raise SystemExit(1)
    print('Operator-provided supervisor sample receipt (not independently verified):')
    print(json.dumps(receipt, sort_keys=True))


def register(ctx):
    ctx.register_cli_command('proctor', 'Run the local sample or read a Proctor receipt', setup_cli, run_cli)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='Proctor local sample and receipt viewer')
    parser.add_argument('action', choices=('demo', 'status'))
    args = parser.parse_args()
    if args.action == 'demo':
        run_cli(argparse.Namespace(proctor_action='demo'))
    else:
        show_status(Path(os.environ.get('HERMES_HOME') or Path.home() / '.hermes'))
