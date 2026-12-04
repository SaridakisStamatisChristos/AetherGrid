"""Bounded local blob finalization; no untrusted path components."""
import hashlib
import os
from pathlib import Path
import tempfile
from .domain import sha, ContractError

def path(root,h):
    sha(h)
    return Path(root)/"blobs"/"sha256"/h[:2]/h

def verify(root,h,size):
    p=path(root,h)
    if p.is_symlink() or not p.is_file():
        raise ContractError("missing or unsafe blob")
    digest=hashlib.sha256()
    total=0
    with p.open("rb") as f:
        for chunk in iter(lambda:f.read(65536),b""):
            total+=len(chunk)
            if total>size:
                raise ContractError("blob size mismatch")
            digest.update(chunk)
    if total!=size or digest.hexdigest()!=h:
        raise ContractError("blob integrity failure")
    return p

def put(root,data):
    if type(data) is not bytes or len(data)>1048576:
        raise ContractError("blob exceeds local output limit")
    h=hashlib.sha256(data).hexdigest()
    p=path(root,h)
    p.parent.mkdir(parents=True,exist_ok=True)
    for ancestor in (p.parent,p.parent.parent,p.parent.parent.parent):
        if ancestor.is_symlink():
            raise ContractError("unsafe blob directory")
    if p.exists() or p.is_symlink():
        verify(root,h,len(data))
        return h,len(data)
    fd,tmp=tempfile.mkstemp(prefix=".stage-",dir=p.parent)
    try:
        with os.fdopen(fd,"wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        try:
            os.link(tmp,p)
        except FileExistsError:
            verify(root,h,len(data))
        if os.name!="nt":
            d=os.open(p.parent,os.O_RDONLY)
            try:
                os.fsync(d)
            finally:
                os.close(d)
        verify(root,h,len(data))
    finally:
        os.unlink(tmp)
    return h,len(data)

def usage(root):
    """Count all regular CAS files, including unreferenced and temporary bytes."""
    from pathlib import Path
    base=Path(root)/"blobs"
    total=0
    if not base.exists():return 0
    for p in base.rglob("*"):
        if p.is_symlink():raise OSError("symlink in CAS")
        if p.is_file():total+=p.stat().st_size
    return total

def candidates(root,protected,cutoff):
    """Report only canonical, old, unreferenced blob files; no filesystem mutation."""
    import re
    from pathlib import Path
    base=Path(root)/"blobs"/"sha256"
    files=[]
    if base.is_symlink():raise OSError("symlink in CAS")
    if base.exists():
        for prefix in sorted(base.iterdir()):
            if prefix.is_symlink():raise OSError("symlink in CAS")
            if not prefix.is_dir() or not re.fullmatch(r"[a-f0-9]{2}",prefix.name):continue
            for p in sorted(prefix.iterdir()):
                if p.is_symlink():raise OSError("symlink in CAS")
                if not p.is_file() or not re.fullmatch(r"[a-f0-9]{64}",p.name) or p.name[:2]!=prefix.name:continue
                st=p.stat()
                if p.name not in protected and st.st_mtime<=cutoff:
                    files.append({"digest":p.name,"size":st.st_size})
    return {"dry_run":True,"candidates":files[:200],"candidate_count":len(files),"candidate_bytes":sum(x["size"] for x in files),"truncated":len(files)>200}
