import os,time,io,hashlib
import pytest
from aethergrid.store import Store
from aethergrid.cas import put,path
from aethergrid.domain import job,ContractError
from aethergrid.backup import backup
from test_store import inventory

def test_gc_rechecks_active_and_published_references(tmp_path):
    s=Store(tmp_path)
    try:
        orphan,_=put(tmp_path,b"orphan")
        young,_=put(tmp_path,b"young")
        w=s.register(inventory(),"boot");j=s.submit(job(),"accepted")
        a=s.claim(w);s.start(w,a["attempt"],1);m=s.stage(w,a["attempt"],1,"result.json",b"accepted")
        s.complete(w,a["attempt"],1,m)
        j=s.submit(job(),"active");a=s.claim(w);s.start(w,a["attempt"],1)
        active=s.stage(w,a["attempt"],1,"result.json",b"active")
        data=b"input";h=hashlib.sha256(data).hexdigest();s.import_blob(io.BytesIO(data),h,len(data))
        old=time.time()-90000
        for digest in (orphan,m["digest"],active["digest"],h):os.utime(path(tmp_path,digest),(old,old))
        with pytest.raises(ContractError):s.gc_collect([orphan],False)
        result=s.gc_collect([orphan,young,m["digest"],active["digest"],h],True)
        assert result["deleted"]==[orphan] and set(result["retained"])=={young,m["digest"],active["digest"],h}
        assert not path(tmp_path,orphan).exists()
        s.fail(w,a["attempt"],1,"PERMANENT")
        assert s.gc_collect([active["digest"]],True)["deleted"]==[active["digest"]]
        assert s.scrub()["ready"]
    finally:s.close()

def test_backup_interruption_never_publishes_partial(tmp_path,monkeypatch):
    s=Store(tmp_path/"data")
    try:
        data=b"fixture";s.import_blob(io.BytesIO(data),hashlib.sha256(data).hexdigest(),len(data))
        def fail(*_):raise OSError("injected snapshot interruption")
        monkeypatch.setattr("aethergrid.backup.sync_tree",fail)
        with pytest.raises(OSError):backup(s,tmp_path/"backup")
        assert not (tmp_path/"backup").exists()
        assert not list(tmp_path.glob(".grid-backup-*"))
    finally:s.close()
