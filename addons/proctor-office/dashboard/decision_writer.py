"""Fixed, stdlib-only child. Its parent holds the project's orchestrator lock.
Runs as the service account. No shell, caller-supplied paths, or credential environment.
"""
import json
import os
import secrets
import stat
import sys


def main():
    d=int(sys.argv[1]); data=json.load(sys.stdin); entry=data['entry'].encode(); name='decisions.md'
    with os.fdopen(os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=d),'rb') as f:
        st=os.fstat(f.fileno()); assert stat.S_ISREG(st.st_mode) and st.st_uid==os.geteuid() and st.st_nlink==1
        old=f.read(512001); assert len(old)<=512000 and not st.st_mode & 0o007
    temp='.desktop-decision-'+secrets.token_hex(12)
    fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600,dir_fd=d)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),st.st_uid,st.st_gid);os.fchmod(f.fileno(),stat.S_IMODE(st.st_mode));f.write(old+entry);f.flush();os.fsync(f.fileno())
        os.replace(temp,name,src_dir_fd=d,dst_dir_fd=d);os.fsync(d)
    finally:
        try:os.unlink(temp,dir_fd=d)
        except FileNotFoundError:pass

if __name__=='__main__':main()
