import pytest
from aethergrid.store import Store
from aethergrid.domain import job,ContractError,Conflict
from test_store import inventory,Clock

def test_retry_monotonic_and_restart(tmp_path):
    mono=Clock();wall=Clock()
    s=Store(tmp_path,clock=mono,wall=wall,lease_ms=1000,freshness_ms=100000)
    try:
        w=s.register(inventory(),"boot");j=s.submit(job(),"retry")
        a=s.claim(w);s.fail(w,a["attempt"],1,"IO_TEMPORARY",True)
        wall.t+=10**9
        assert s.claim(w) is None
        wall.t-=2*10**9;mono.t+=1000
        b=s.claim(w);assert b["generation"]==2
        s.fail(w,b["attempt"],2,"IO_TEMPORARY",True)
    finally:s.close()
    s=Store(tmp_path,clock=mono,wall=wall,lease_ms=1000,freshness_ms=100000)
    try:
        w=s.register(inventory(),"new")
        assert s.claim(w) is None
        mono.t+=2000
        assert s.claim(w)["generation"]==3
    finally:s.close()

def test_log_scope_and_bound(tmp_path):
    s=Store(tmp_path)
    try:
        w=s.register(inventory(),"w");other=s.register(inventory(),"other")
        j=s.submit(job(),"log");a=s.claim(w);s.start(w,a["attempt"],1)
        with pytest.raises(Conflict):s.record_log(other,a["attempt"],1,"foreign")
        with pytest.raises(ContractError):s.record_log(w,a["attempt"],1,"x"*8193)
        s.record_log(w,a["attempt"],1,"hello")
        assert s.job_logs(j)[0]["text"]=="hello"
        with pytest.raises(Conflict):s.record_log(w,a["attempt"],1,"changed")
    finally:s.close()
