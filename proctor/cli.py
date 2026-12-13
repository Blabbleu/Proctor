"""Stable command entry. Keep dispatch and all feature code in commands.py."""
import contextlib
import fcntl
import importlib
import os
import sys
from pathlib import Path

_PACKAGE = Path(__file__).absolute().parent
_SLOT = _PACKAGE.parent
_MODULE_CODE = sys._getframe().f_code
_initial = _PACKAGE.stat()
_GENERATION = (_initial.st_dev, _initial.st_ino)


@contextlib.contextmanager
def _admission():
    # Both directory generations have the same parent. No ledger, planner or
    # runtime imports until we have the shared side of the updater's lock.
    fd = os.open(_SLOT, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_SH)
        st = _PACKAGE.stat()
        if (st.st_dev, st.st_ino) != _GENERATION:
            raise SystemExit('stale CLI generation; restart the command')
        if compile((_PACKAGE / 'cli.py').read_bytes(), __file__, 'exec', dont_inherit=True) != _MODULE_CODE:
            raise SystemExit('stale CLI payload; restart the command')
        yield
    finally:
        os.close(fd)


with _admission():
    sys.path.insert(0, str(_SLOT))
    _commands = importlib.import_module(_PACKAGE.name + '.commands')
    if not _commands.__file__ or Path(_commands.__file__).resolve() != (_PACKAGE / 'commands.py').resolve():
        raise SystemExit('command package mismatch')


def main():
    with _admission():
        return _commands.dispatch()


# The scheduler and local samples use these entry points inside a transaction.
def cmd_submit(*args, **kwargs):
    with _admission():
        return _commands.cmd_submit(*args, **kwargs)


def cmd_retry(*args, **kwargs):
    with _admission():
        return _commands.cmd_retry(*args, **kwargs)


_WORKFLOW_AUTH = getattr(_commands, '_WORKFLOW_AUTH', None)

if __name__ == '__main__':
    main()
