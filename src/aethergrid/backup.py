"""Offline-verifiable consistent database and referenced-blob snapshot.

No deletion or GC is available in this milestone; blobs remain immutable.
Only the DB snapshot is authoritative for selecting referenced bytes.
"""
import hashlib
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from .cas import verify,path
from .domain import ContractError,sha

def filehash(p):
    h=hashlib.sha256()
    with p.open("rb") as file:
        for chunk in iter(lambda:file.read(65536),b""):h.update(chunk)
    return h.hexdigest()

def referenced(db):
    with closing(sqlite3.connect(db)) as c:
        if c.execute("PRAGMA integrity_check").fetchone()[0]!="ok":raise ContractError("database integrity failure")
        if c.execute("PRAGMA foreign_key_check").fetchone() is not None:raise ContractError("invalid database references")
        tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        query="SELECT digest,size FROM refs"
        for table in ("imported_blobs","resolved_inputs"):
            if table in tables:query+=" UNION SELECT digest,size FROM "+table
        return list(c.execute(query+" ORDER BY digest"))

def backup(store,destination):
    with store.blob_lock:
        return _backup(store,destination)

def sync_tree(root):
    # Flush copied data before atomically publishing the directory.
    for p in root.rglob("*"):
        if p.is_file():
            with p.open("r+b") as file:file.flush();os.fsync(file.fileno())
    if os.name!="nt":
        for p in sorted([root,*[x for x in root.rglob("*") if x.is_dir()]],key=lambda x:len(x.parts),reverse=True):
            fd=os.open(p,os.O_RDONLY)
            try:os.fsync(fd)
            finally:os.close(fd)

def publish(stage,dst):
    sync_tree(stage)
    if dst.exists():raise FileExistsError("destination appeared")
    stage.rename(dst)
    if os.name!="nt":
        fd=os.open(dst.parent,os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)

def _backup(store,destination):
    dst=Path(destination).resolve()
    if dst.exists():raise FileExistsError("backup destination exists")
    dst.parent.mkdir(parents=True,exist_ok=True)
    stage=Path(tempfile.mkdtemp(prefix=".grid-backup-",dir=dst.parent))
    try:
        from .private_files import private
        private(stage,directory=True)
        db=stage/"state.sqlite3"
        with store.connection() as src:
            target=sqlite3.connect(db)
            try:src.backup(target)
            finally:target.close()
        for h,size in referenced(db):
            src=verify(store.root,h,size)
            dest=path(stage,h);dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(src,dest)
            verify(stage,h,size)
        manifest={"schema":1,"database_sha256":filehash(db),"blobs":[{"digest":h,"size":size} for h,size in referenced(db)]}
        (stage/"manifest.json").write_text(json.dumps(manifest,sort_keys=True),encoding="utf-8")
        verify_backup(stage)
        publish(stage,dst)
        return manifest
    finally:
        if stage.exists():shutil.rmtree(stage)

def verify_backup(root):
    root=Path(root)
    manifest=json.loads((root/"manifest.json").read_bytes())
    db=root/"state.sqlite3"
    if manifest.get("schema")!=1 or filehash(db)!=manifest.get("database_sha256"):raise ContractError("invalid backup database digest")
    expected=[{"digest":h,"size":size} for h,size in referenced(db)]
    if manifest.get("blobs")!=expected:raise ContractError("backup reference mismatch")
    for entry in expected:verify(root,entry["digest"],entry["size"])
    return manifest

def restore(source,destination,host="127.0.0.1"):
    """Restore in an empty location, explicitly replacing all credential trust."""
    from .store import Store
    from .auth import Auth
    from .tls import create_pki
    src=Path(source).resolve();dst=Path(destination).resolve()
    manifest=verify_backup(src)
    if dst.exists():raise FileExistsError("restore destination exists")
    dst.parent.mkdir(parents=True,exist_ok=True)
    stage=Path(tempfile.mkdtemp(prefix=".grid-restore-",dir=dst.parent))
    try:
        from .private_files import private
        private(stage,directory=True)
        shutil.copyfile(src/"state.sqlite3",stage/"state.sqlite3")
        for entry in manifest["blobs"]:
            h,size=entry["digest"],entry["size"]
            p=path(stage,h);p.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(verify(src,h,size),p)
        store=Store(stage)
        try:
            auth=Auth(store)
            with store.tx() as c:
                c.execute("DELETE FROM operator_credential")
                c.execute("DELETE FROM pair_tokens")
                c.execute("DELETE FROM worker_credentials")
                c.execute("UPDATE workers SET status='REVOKED'")
            credential=auth.initialize()
            if not store.scrub()["ready"]:raise ContractError("restored store integrity failure")
        finally:store.close()
        pin=create_pki(stage/"pki",host)
        publish(stage,dst)
        return {"operator_credential":credential,"fingerprint":pin,"ca":str(dst/"pki"/"ca.pem")}
    finally:
        if stage.exists():shutil.rmtree(stage)
