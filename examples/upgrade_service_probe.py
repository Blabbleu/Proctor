"""Private offline process probe for upgrade_rehearsal; not a service launcher."""
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

if len(sys.argv) not in (4, 5) or (len(sys.argv) == 5 and sys.argv[4] != '--empty-inventory'):
    raise SystemExit('unsafe rehearsal invocation')
root, role, marker = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
empty_inventory = len(sys.argv) == 5
env = {'PATH': '/usr/bin:/bin', 'HOME': str(root / 'home'), 'TMPDIR': str(root / 'tmp'),
       'PROCTOR_ETC': str(root / 'etc'), 'PROCTOR_STATE': str(root / 'state'),
       'GIT_CONFIG_NOSYSTEM': '1', 'GIT_TERMINAL_PROMPT': '0', 'LANG': 'C.UTF-8'}
if (os.geteuid() == 0 or not root.is_absolute() or root.resolve() != root
        or not root.name.startswith('proctor-upgrade-rehearsal-')
        or root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077
        or role not in ('supervisor', 'broker') or marker.parent != root
        or dict(os.environ) != env
        or any((root / name).is_symlink() or not (root / name).is_dir()
               for name in ('home', 'tmp', 'etc', 'state', 'live'))
        or any(p.is_symlink() for name in ('etc', 'state', 'live')
               for p in (root / name).rglob('*'))):
    raise SystemExit('unsafe rehearsal invocation')

# Deny socket construction and process execution before importing runtime code.
# Audit hooks also cover direct _socket and os execution APIs in trusted code.
def forbidden(*args, **kwargs):
    raise PermissionError('offline rehearsal transport forbidden')
def audit(event, args):
    if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system', 'os.posix_spawn',
                                               'os.exec', 'os.spawn', 'os.fork', 'os.forkpty'):
        forbidden()
sys.addaudithook(audit)
subprocess.Popen = forbidden
transport_blocked = []
for name, event in (('socket', 'socket.__new__'), ('subprocess', 'subprocess.Popen')):
    try:
        sys.audit(event)
    except PermissionError:
        transport_blocked.append(name)
    else:
        raise RuntimeError('offline transport guard unavailable: ' + name)
sys.path.insert(0, str(root / 'live'))
import proctor
from proctor import broker, commands, db, supervisor
from proctor.release import release_id
if set(proctor.__path__) != {str(root / 'live/proctor')}:
    raise SystemExit('package mismatch: ' + repr(list(proctor.__path__)))
if any(Path(m.__file__) != root / 'live/proctor' / (m.__name__.split('.')[-1] + '.py')
       for m in (broker, commands, db, supervisor)):
    raise SystemExit('module mismatch')
module = supervisor if role == 'supervisor' else broker
if Path(module.__file__) != root / 'live/proctor' / (role + '.py'):
    raise SystemExit('module mismatch')

connect = db.connect
def observed_connect(*args, **kwargs):
    conn = connect(*args, **kwargs)
    ledger = root / 'state/db/proctor.db'
    st = ledger.stat()
    # Check an actually open descriptor, not just the configured path.
    if not any(os.path.exists(p) and os.stat(p).st_ino == st.st_ino
               and os.stat(p).st_dev == st.st_dev for p in Path('/proc/self/fd').iterdir()):
        raise RuntimeError('ledger descriptor missing')
    marker.write_text(json.dumps({'pid': os.getpid(), 'module': module.__file__,
                                  'module_sha256': hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest(),
                                  'commands_sha256': hashlib.sha256(Path(commands.__file__).read_bytes()).hexdigest(),
                                  'release_sha256': release_id(root / 'live/proctor'),
                                  'package_files_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                                           for p in sorted((root / 'live/proctor').glob('*.py'))},
                                  'transport_blocked': transport_blocked,
                                  'ledger': [st.st_dev, st.st_ino]}))
    return conn
db.connect = observed_connect
if role == 'supervisor':
    if empty_inventory:
        # Substitute only the exact Docker inventory transport, not recovery or
        # readiness. Every other transport request stays blocked.
        def isolated_inventory(*args, **kwargs):
            if args != ('ps', '-a', '--filter', 'label=proctor.job', '--format', '{{.Names}}') or kwargs != {'timeout': 15}:
                forbidden()
            with marker.with_suffix('.inventory').open('a') as evidence:
                evidence.write('empty private lab inventory lookup\n')
            return subprocess.CompletedProcess(args, 0, stdout='', stderr='')
        supervisor.docker = isolated_inventory
    supervisor.main()
else:
    # The ordinary loop runs with an idle private ledger; no request or
    # notification handler may dispatch external work in this probe.
    broker.HANDLERS = {name: forbidden for name in broker.HANDLERS}
    broker.send_outbox = lambda conn: None
    broker.broker_loop(db.connect)
