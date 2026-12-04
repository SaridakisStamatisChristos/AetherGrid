"""Bounded local blob finalization; no untrusted path components."""
import hashlib
import os
from pathlib import Path
import tempfile
import stat
import io
from .domain import integer
from .domain import sha, ContractError

def path(root,h):
    sha(h)
    return Path(root)/"blobs"/"sha256"/h[:2]/h

def unsafe(p):
    try:
        st=p.lstat()
    except FileNotFoundError:return False
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st,"st_file_attributes",0)&0x400)

def safe_parent(p,create=False):
    for ancestor in reversed((p.parent,p.parent.parent,p.parent.parent.parent)):
        if unsafe(ancestor):raise ContractError("unsafe blob directory")
        if create:ancestor.mkdir(exist_ok=True)
        if not ancestor.is_dir():raise ContractError("missing blob directory")

def verify(root,h,size):
    p=path(root,h)
    safe_parent(p)
    if unsafe(p) or not p.is_file():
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
    if type(data) is not bytes:raise ContractError("invalid blob")
    return put_stream(root,io.BytesIO(data),hashlib.sha256(data).hexdigest(),len(data))

def put_stream(root,source,h,size):
    sha(h);integer(size,0,1048576)
    p=path(root,h)
    safe_parent(p,create=True)
    if unsafe(p):raise ContractError("unsafe blob")
    fd,tmp=tempfile.mkstemp(prefix=".stage-",dir=p.parent)
    try:
        digest=hashlib.sha256()
        remain=size
        with os.fdopen(fd,"wb") as file:
            while remain:
                chunk=source.read(min(65536,remain))
                if not chunk or len(chunk)>remain:raise ContractError("truncated or oversized blob")
                file.write(chunk);digest.update(chunk);remain-=len(chunk)
            if digest.hexdigest()!=h:raise ContractError("blob digest mismatch")
            file.flush();os.fsync(file.fileno())
        try:
            os.link(tmp,p)
        except FileExistsError:
            verify(root,h,size)
        if os.name!="nt":
            d=os.open(p.parent,os.O_RDONLY)
            try:os.fsync(d)
            finally:os.close(d)
        verify(root,h,size)
    finally:
        os.unlink(tmp)
    return h,size

def usage(root):
    """Count all regular CAS files, including unreferenced and temporary bytes."""
    from pathlib import Path
    base=Path(root)/"blobs"
    total=0
    if unsafe(base):raise OSError("unsafe CAS root")
    if not base.exists():return 0
    for p in base.rglob("*"):
        if unsafe(p):raise OSError("symlink in CAS")
        if p.is_file():total+=p.stat().st_size
    return total

def candidates(root,protected,cutoff):
    """Report only canonical, old, unreferenced blob files; no filesystem mutation."""
    import re
    from pathlib import Path
    base=Path(root)/"blobs"/"sha256"
    files=[]
    if unsafe(base):raise OSError("symlink in CAS")
    if base.exists():
        for prefix in sorted(base.iterdir()):
            if unsafe(prefix):raise OSError("symlink in CAS")
            if not prefix.is_dir() or not re.fullmatch(r"[a-f0-9]{2}",prefix.name):continue
            for p in sorted(prefix.iterdir()):
                if unsafe(p):raise OSError("symlink in CAS")
                if not p.is_file() or not re.fullmatch(r"[a-f0-9]{64}",p.name) or p.name[:2]!=prefix.name:continue
                st=p.stat()
                if p.name not in protected and st.st_mtime<=cutoff:
                    files.append({"digest":p.name,"size":st.st_size})
    return {"dry_run":True,"candidates":files[:200],"candidate_count":len(files),"candidate_bytes":sum(x["size"] for x in files),"truncated":len(files)>200}
