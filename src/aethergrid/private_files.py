"""Restrict secrets before writing them. Windows uses a protected DACL.

The local account and SYSTEM are trusted; this is not protection against
privileged local administrators or a compromised account.
"""
import os
from pathlib import Path
import stat

def private(path,directory=False):
    p=Path(path)
    st=p.lstat()
    if stat.S_ISLNK(st.st_mode) or bool(getattr(st,"st_file_attributes",0)&0x400):
        raise PermissionError("unsafe private path")
    if os.name!="nt":
        p.chmod(0o700 if directory else 0o600)
        return
    from .winacl import protect
    protect(p,directory)

def require_private(path):
    p=Path(path)
    st=p.lstat()
    if not stat.S_ISREG(st.st_mode) or bool(getattr(st,"st_file_attributes",0)&0x400):
        raise PermissionError("unsafe private file")
    if os.name!="nt":
        if p.stat().st_mode & 0o077:raise PermissionError("private permissions required")
        return
    from .winacl import verify
    verify(p)

def write_private(path,data):
    p=Path(path)
    with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as file:
        private(p)
        require_private(p)
        file.write(data)
        file.flush();os.fsync(file.fileno())
