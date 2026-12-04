from aethergrid.domain import job
from aethergrid.store import Store
from test_store import inventory,Clock

def test_bounded_large_job_hold_and_finite_drain(tmp_path):
    clock=Clock()
    s=Store(tmp_path,clock=clock,wall=clock,freshness_ms=100000,hold_wait_ms=1000,hold_ms=1000)
    try:
        inv=inventory();inv["available"]["memory_mib"]=128
        w=s.register(inv,"boot")
        large=s.submit(job(resources={"cpu_slots":1,"memory_mib":512,"scratch_mib":64},priority=10),"large")
        clock.t+=1000
        small=s.submit(job(),"small")
        assert s.claim(w) is None
        clock.t+=1000
        a=s.claim(w);assert a["job"]==small
        s.start(w,a["attempt"],1);m=s.stage(w,a["attempt"],1,"result.json",b"{}");s.complete(w,a["attempt"],1,m)
        inv["available"]["memory_mib"]=1024
        s.heartbeat(w,"boot",inv)
        a=s.claim(w);assert a["job"]==large
        s.start(w,a["attempt"],1);m=s.stage(w,a["attempt"],1,"result.json",b"{}");s.complete(w,a["attempt"],1,m)
        assert s.claim(w) is None
    finally:s.close()

def test_impossible_head_does_not_hold(tmp_path):
    clock=Clock()
    s=Store(tmp_path,clock=clock,wall=clock,hold_wait_ms=1000,hold_ms=1000)
    try:
        w=s.register(inventory(),"boot")
        s.submit(job(resources={"cpu_slots":1,"memory_mib":4096,"scratch_mib":64},priority=100),"impossible")
        clock.t+=1000
        j=s.submit(job(),"eligible")
        assert s.claim(w)["job"]==j
    finally:s.close()
