import pytest
from aethergrid.store import Store
from aethergrid.domain import job
from test_store import inventory

def test_log_and_retained_job_limits_preserve_terminal_transition(tmp_path):
    s=Store(tmp_path,log_quota_bytes=4,max_total_jobs=2)
    try:
        w=s.register(inventory(),"boot")
        j=s.submit(job(),"one");a=s.claim(w);s.start(w,a["attempt"],1)
        s.record_log(w,a["attempt"],1,"test")
        s.record_log(w,a["attempt"],1,"test")
        m=s.stage(w,a["attempt"],1,"result.json",b"{}");s.complete(w,a["attempt"],1,m)
        j=s.submit(job(),"two");a=s.claim(w);s.start(w,a["attempt"],1)
        with pytest.raises(OverflowError):s.record_log(w,a["attempt"],1,"x")
        m=s.stage(w,a["attempt"],1,"result.json",b"{}");s.complete(w,a["attempt"],1,m)
        with pytest.raises(OverflowError):s.submit(job(),"three")
        assert s.storage_status()["log_bytes"]==4
        assert s.storage_status()["retained_jobs"]==2
        assert s.metrics()["jobs"]["SUCCEEDED"]==2
    finally:s.close()

def test_database_page_limit_and_admission_reserve(tmp_path):
    s=Store(tmp_path,db_quota_bytes=4*1024**2,log_quota_bytes=0)
    try:
        with s.connection() as c:
            assert c.execute("PRAGMA max_page_count").fetchone()[0]*c.execute("PRAGMA page_size").fetchone()[0]<=4*1024**2
        for i in range(200):
            try:s.submit(job(),f"job-{i}")
            except OverflowError:break
        else:pytest.fail("admission reserve not enforced")
        assert 0<len(s.list_jobs())<200
        w=s.register(inventory(),"boot")
        a=s.claim(w);s.start(w,a["attempt"],1)
        m=s.stage(w,a["attempt"],1,"result.json",b"{}")
        s.complete(w,a["attempt"],1,m)
        assert s.get(a["job"])["state"]=="SUCCEEDED"
    finally:s.close()
