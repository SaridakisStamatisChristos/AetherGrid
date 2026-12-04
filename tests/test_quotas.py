import pytest
from aethergrid.store import Store
from aethergrid.domain import job
from test_store import inventory

def test_queue_quota_and_atomic_workflow(tmp_path):
    s=Store(tmp_path,max_pending_jobs=2)
    try:
        s.submit(job(),"one")
        with pytest.raises(OverflowError):
            s.workflow([{"name":"a","spec":job(),"after":[]},{"name":"b","spec":job(),"after":[]}],"overflow")
        assert len(s.list_jobs())==1
        s.submit(job(),"two")
        with pytest.raises(OverflowError):s.submit(job(),"three")
        s.cancel(s.list_jobs()[0]["id"])
        s.submit(job(),"three")
        assert len(s.list_jobs())==3
    finally:s.close()

def test_quota_includes_orphans_and_dedup(tmp_path):
    from aethergrid.cas import put
    s=Store(tmp_path,storage_quota_bytes=1048576)
    try:
        w=s.register(inventory(),"boot")
        s.submit(job(),"one")
        a=s.claim(w);s.start(w,a["attempt"],1)
        put(tmp_path,b"x"*1048575)
        with pytest.raises(OverflowError):s.stage(w,a["attempt"],1,"result.json",b"{}")
        m=s.stage(w,a["attempt"],1,"result.json",b"x")
        assert s.stage(w,a["attempt"],1,"result.json",b"x")==m
        s.complete(w,a["attempt"],1,m)
        assert s.storage_status()["bytes"]==1048576
    finally:s.close()
