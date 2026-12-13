#!/usr/bin/python3 -IB
"""Operator-driven, pinned update of a fixed, trusted Linux instance."""
import argparse
import ipaddress
import json
import os
import pwd
import sqlite3
import subprocess
import sys
import time
import tomllib
from pathlib import Path

# Install this tool separately from the package being exchanged.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from proctor.project_update import StorageDeferred, activate, check, ledger_path, payload, plan


def run(*args):
    proc = subprocess.run(args, cwd='/', stdin=subprocess.DEVNULL, timeout=75,
                          capture_output=True, text=True, check=True,
                          env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin', 'LC_ALL':'C'})
    return proc.stdout.strip()


def prop(unit, key):
    return run('systemctl','show','--value','-p',key,unit)


def trusted(p):
    check(p.is_absolute() and p.resolve(strict=True) == p, 'path must be absolute and physical')
    for part in [p, *p.parents]:
        st = part.lstat()
        check(st.st_uid == 0 and not st.st_mode & 0o022, 'not administrator-owned: '+str(part))


class Systemd:
    def __init__(self, legacy):
        name = 'swe-pilot' if legacy else 'proctor'
        self.user = 'swe' if legacy else 'proctor'
        self.other = 'proctor' if legacy else 'swe'
        self.current = Path('/opt') / name / name.replace('-', '_')
        self.etc = Path('/etc') / name
        self.state = Path('/var/lib') / name
        self.ledger = ledger_path(self.current, self.state)
        self.units = [self.user+'-'+role+'.service' for role in ('supervisor','broker')]
        self.previous = None
        self.daemon = None

    def inventory(self):
        ident = run('docker','info','--format','{{.ID}}')
        check(ident and (not self.daemon or self.daemon == ident), 'Docker identity changed')
        self.daemon = ident
        service_id = run('runuser','-u',self.user,'--','env','-i','PATH=/usr/bin:/bin',
                         'HOME='+str(self.state),'docker','info','--format','{{.ID}}')
        check(ident == service_id, 'supervisor Docker identity differs')
        for selector in ('label='+self.user+'.job','name=^/'+self.user+'-'):
            check(not run('docker','ps','-aq','--filter',selector), 'runner remains')

    def identify(self):
        pids = []
        for unit, script, uid in zip(self.units, ('supervisor.py','broker.py'),
                                     (pwd.getpwnam(self.user).pw_uid, 0)):
            check(prop(unit,'ActiveState') == 'active' and prop(unit,'SubState') == 'running', 'service not running')
            pid = int(prop(unit,'MainPID'))
            proc = Path('/proc') / str(pid)
            check(pid > 1 and proc.stat().st_uid == uid, 'service user changed')
            check(os.fsencode(self.current/script) in (proc/'cmdline').read_bytes().split(b'\0'), 'wrong runtime')
            check(any(fd.exists() and fd.samefile(self.ledger) for fd in (proc/'fd').iterdir()), 'wrong ledger')
            pids.append(pid)
        check(any(line.split() == [str(pids[0]),'WRITE',str(self.state/'run/supervisor.lock')]
                  for line in run('lslocks','--noheadings','--output','PID,MODE,PATH').splitlines()),'wrong supervisor lock')
        for suffix in ('-supervisor.service','-broker.service'):
            check(prop(self.other+suffix,'MainPID') == '0','another runtime is active')
        gateway = tomllib.loads((self.etc/'settings.toml').read_text())['gateway']
        addr = ipaddress.IPv4Address(gateway['bind'])
        port = int(gateway['port'])
        check(f'pid={pids[1]},' in run('ss','-Hltpn',f'sport = :{port}'), 'gateway listener mismatch')
        check(not run('ss','-Htnp','state','established',f'sport = :{port}'), 'broker busy')
        check(len(list(Path('/proc',str(pids[1]),'task').iterdir())) == 2, 'broker not idle')
        reply = run('curl','-q','--noproxy','*','-fsS','--max-time','4',f'http://{addr}:{port}/healthz')
        check(json.loads(reply)['error']['message'] == 'ok', 'broker unhealthy')
        return pids

    def writers(self, allowed):
        for process in Path('/proc').glob('[0-9]*'):
            if int(process.name) in {*allowed,os.getpid()}:
                continue
            for fd in (process/'fd').glob('*'):
                try:
                    if not fd.samefile(self.ledger):
                        continue
                    flags = next(l.split()[1] for l in (process/'fdinfo'/fd.name).read_text().splitlines()
                                 if l.startswith('flags:'))
                    check(int(flags,8) & os.O_ACCMODE == os.O_RDONLY, 'another ledger writer')
                except (FileNotFoundError, ProcessLookupError):
                    continue

    def idle(self):
        ids = self.identify()
        check(not self.previous or ids == self.previous,'service generation changed')
        self.previous = ids
        self.writers(ids)
        self.inventory()
        check(not list((self.state/'jobs').glob('*/data-snapshot')) and
              not any(time.time()-p.stat().st_mtime > 7*86400-300 for p in (self.state/'xfer').glob('*.bundle')),
              'broker startup would collect files; wait for regular cleanup')

    def stop(self):
        run('systemctl','stop',*self.units)
        check(all(prop(u,'MainPID') == '0' and not Path('/proc',str(pid)).exists()
                  for u,pid in zip(self.units,self.previous)), 'old services remain')
        self.inventory()
        self.writers([])

    def start(self):
        run('systemctl','start',*reversed(self.units))

    def healthy(self):
        for _ in range(30):
            try:
                ids = self.identify()
                break
            except (ValueError, OSError, subprocess.SubprocessError):
                time.sleep(1)
        else:
            return False
        time.sleep(5)
        check(ids == self.identify() and not set(ids).intersection(self.previous), 'unstable restart')
        self.inventory()
        self.writers(ids)
        for unit in self.units:
            invocation = prop(unit, 'InvocationID')
            logs = run('journalctl','-q','--no-pager','_SYSTEMD_INVOCATION_ID='+invocation).lower()
            check(not any(t in logs for t in ('startup hold','traceback',' error ','warning')), 'startup problem')
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='operation',required=True)
    subs.add_parser('digest').add_argument('package', type=Path)
    for name in ('plan', 'check', 'apply'):
        sub = subs.add_parser(name)
        sub.add_argument('package', type=Path)
        sub.add_argument('--instance', choices=['proctor','swe-pilot'], required=True)
        sub.add_argument('--to-id', required=True, help='reviewed payload SHA-256')
        if name == 'apply':
            sub.add_argument('--from-id', required=True)
            sub.add_argument('--wait', default=0, type=int, help='max seconds to wait for natural idle')
    args=parser.parse_args()
    candidate=args.package.absolute()
    if args.operation == 'digest':
        print(payload(candidate))
        return 0
    host = Systemd(args.instance == 'swe-pilot')
    params = (host.current, candidate, host.etc, host.state)
    if os.geteuid()==0:
        for path in (candidate, host.current):
            trusted(path)
            for module in path.glob('*.py'):
                trusted(module)
    if args.operation in ('plan','check'):
        report=plan(*params,args.to_id)
        if args.operation=='check':
            if report['busy']:
                report['status'] = 'busy'
            elif report['status'] not in ('blocked', 'deferred'):
                host.idle()
                report['verified_pids'] = host.previous
        print(json.dumps(report,indent=2))
        return {'blocked':2,'busy':75,'deferred':75}.get(report['status'],0)
    check(os.geteuid()==0 and sys.flags.isolated, 'use administrator /usr/bin/python3 -IB')
    trusted(Path(__file__).absolute())
    trusted(Path('/var/backups'))
    os.umask(0o077)
    deadline=time.monotonic()+args.wait
    while True:
        report=plan(*params,args.to_id)
        if report['status'] == 'deferred':
            print(json.dumps(report, indent=2))
            return 75
        if report['status']!='busy':
            break
        if time.monotonic() >= deadline:
            print(json.dumps(report))
            return 75
        time.sleep(min(10, max(0,deadline-time.monotonic())))
    try:
        report=activate(*params,args.from_id,args.to_id,Path('/var/backups'),host)
    except StorageDeferred as exc:
        print(json.dumps({'status':'deferred', 'reason':str(exc),
                          'message':'Check the maintenance receipt before retrying.'}, indent=2))
        return 75
    print(json.dumps(report,indent=2))
    return 0


if __name__=='__main__':
    try:
        sys.exit(main())
    except (OSError,ValueError,sqlite3.Error,subprocess.SubprocessError) as exc:
        # A failing child may have private input arguments. Do not echo them.
        reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        sys.exit(f'Update refused or interrupted: {reason}. Check the maintenance receipt before retrying.')
