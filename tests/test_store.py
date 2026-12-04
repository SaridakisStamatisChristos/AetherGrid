from concurrent.futures import ThreadPoolExecutor
import pytest
from aethergrid.domain import job,Conflict,ContractError
from aethergrid.store import Store
from aethergrid.science import execute
from aethergrid.domain import canonical
from aethergrid.profiles import installed_profiles

class Clock:
    t=1000
    def __call__(self): return self.t

def inventory(slots=1):
    return {"capacity":{"cpu_slots":slots,"memory_mib":1024,"scratch_mib":1024},"available":{"cpu_slots":slots,"memory_mib":1024,"scratch_mib":1024},"os":"linux","arch":"x86_64","tags":[],"profiles":["monte_carlo_pi:1"],"fingerprints":{"monte_carlo_pi:1":installed_profiles()["monte_carlo_pi:1"]}}

@pytest.fixture
def setup(tmp_path):
    clock=Clock()
    s=Store(tmp_path,clock=clock,wall=clock,lease_ms=1000,freshness_ms=2000)
    w=s.register(inventory(),"boot")
    yield s,w,clock
    s.close()

def test_concurrent_idempotency_and_claim(setup):
    s,w,_=setup
    with ThreadPoolExecutor(8) as ex:
        ids=list(ex.map(lambda _:s.submit(job(),"same"),range(24)))
    assert len(set(ids))==1
    with pytest.raises(Conflict):
        s.submit(job(priority=1),"same")
    for i in range(10):
        s.submit(job(),f"job-{i}")
    with ThreadPoolExecutor(8) as ex:
        grants=list(ex.map(lambda _:s.claim(w),range(24)))
    assert sum(x is not None for x in grants)==1

def test_fenced_completion_and_duplicate(setup):
    s,w,_=setup
    j=s.submit(job(),"x")
    a=s.claim(w); g=a["generation"]; aid=a["attempt"]
    s.start(w,aid,g)
    m=s.stage(w,aid,g,"result.json",canonical(execute(a["spec"])))
    with pytest.raises(Conflict):
        s.complete("wrong",aid,g,m)
    receipt=s.complete(w,aid,g,m)
    assert s.complete(w,aid,g,m)==receipt
    assert s.get(j)["state"]=="SUCCEEDED"
    with pytest.raises(Conflict): s.cancel(j)

def test_cancel_before_complete(setup):
    s,w,_=setup
    j=s.submit(job(),"x")
    a=s.claim(w); aid=a["attempt"]; g=a["generation"]
    s.start(w,aid,g)
    m=s.stage(w,aid,g,"result.json",b"{}")
    assert s.cancel(j)=="CANCEL_REQUESTED"
    with pytest.raises(Conflict): s.complete(w,aid,g,m)
    s.canceled(w,aid,g)
    assert s.get(j)["termination_confirmed"]==1

def test_deadline_and_retry(setup):
    s,w,c=setup
    j=s.submit(job(),"x")
    a=s.claim(w)
    s.start(w,a["attempt"],1)
    m=s.stage(w,a["attempt"],1,"result.json",b"{}")
    c.t+=1000
    with pytest.raises(Conflict): s.complete(w,a["attempt"],1,m)
    s.reap()
    assert s.get(j)["state"]=="RETRY_WAIT"
    assert s.claim(w) is None
    other=s.register(inventory(),"other")
    c.t+=1000
    b=s.claim(other)
    assert b["generation"]==2
    with pytest.raises(Conflict): s.start(w,a["attempt"],1)

def test_restart_and_dependency(setup):
    s,w,c=setup
    j=s.submit(job(),"x")
    dep=s.submit(job(dependencies=[j]),"dep")
    assert s.get(dep)["state"]=="BLOCKED"
    a=s.claim(w)
    root=s.root
    s.close()
    c.t-=500
    s2=Store(root,clock=c,wall=c,lease_ms=1000)
    try:
        with pytest.raises(Conflict): s2.start(w,a["attempt"],1)
        assert s2.get(j)["state"]=="RETRY_WAIT"
        s2.cancel(j)
        assert s2.get(dep)["state"]=="FAILED"
    finally: s2.close()

def test_corrupt_blob(setup):
    from aethergrid.cas import path
    s,w,_=setup
    j=s.submit(job(),"x"); a=s.claim(w)
    s.start(w,a["attempt"],1)
    m=s.stage(w,a["attempt"],1,"result.json",b"{}")
    path(s.root,m["digest"]).write_bytes(b"xx")
    with pytest.raises(ContractError): s.complete(w,a["attempt"],1,m)
    assert s.get(j)["state"]=="RUNNING"

def test_cancel_complete_race(setup):
    s,w,_=setup
    j=s.submit(job(),"x"); a=s.claim(w)
    s.start(w,a["attempt"],1)
    m=s.stage(w,a["attempt"],1,"result.json",b"{}")
    def attempt(fn):
        try: return fn()
        except Conflict: return "conflict"
    with ThreadPoolExecutor(2) as ex:
        one=ex.submit(attempt,lambda:s.cancel(j))
        two=ex.submit(attempt,lambda:s.complete(w,a["attempt"],1,m))
        results=[one.result(),two.result()]
    assert results.count("conflict")==1
    assert s.get(j)["state"] in ("SUCCEEDED","CANCEL_REQUESTED")

def test_timeout_at_start(setup):
    s,w,c=setup
    j=s.submit(job(timeout_ms=100),"short")
    a=s.claim(w)
    s.start(w,a["attempt"],1)
    c.t+=100
    with pytest.raises(Conflict):
        s.stage(w,a["attempt"],1,"result.json",b"{}")
    s.reap()
    assert s.get(j)["state"]=="RETRY_WAIT"

def test_cancel_after_expired_attempt_is_not_confirmed(setup):
    s,w,c=setup
    j=s.submit(job(),"retry")
    a=s.claim(w)
    s.start(w,a["attempt"],1)
    c.t+=1000
    s.reap()
    s.cancel(j)
    assert s.get(j)["termination_confirmed"]==0

def test_atomic_workflow_and_diamond(setup):
    s,w,_=setup
    def node(n,after): return {"name":n,"spec":job(name=n),"after":after}
    with pytest.raises(ContractError):
        s.workflow([node("a",["b"]),node("b",["a"])],"cycle")
    assert s.list_jobs()==[]
    nodes=[node("d",["b","c"]),node("c",["a"]),node("b",["a"]),node("a",[])]
    wf=s.workflow(nodes,"diamond")
    assert s.workflow(nodes,"diamond")==wf
    for label in ("a","b","c","d"):
        a=s.claim(w)
        assert a["job"]==wf["jobs"][label]
        s.start(w,a["attempt"],1)
        m=s.stage(w,a["attempt"],1,"result.json",b"{}")
        s.complete(w,a["attempt"],1,m)
    assert all(x["state"]=="SUCCEEDED" for x in s.list_jobs())
    assert s.claim(w) is None

def test_worker_controls(setup):
    s,w,_=setup
    j=s.submit(job(),"x")
    assert s.worker_control(w,"drain")=="DRAIN"
    assert s.claim(w) is None
    s.worker_control(w,"resume")
    a=s.claim(w)
    s.worker_control(w,"revoke")
    assert s.claim(w) is None
    with pytest.raises(Conflict): s.start(w,a["attempt"],1)
    assert s.get(j)["state"]=="RETRY_WAIT"

def test_priority_and_incompatible(setup):
    s,w,_=setup
    s.submit(job(requirements={"os":["windows"],"arch":[],"tags":[]},priority=100),"incompatible")
    s.submit(job(priority=-10),"low")
    j=s.submit(job(priority=20),"high")
    assert s.claim(w)["job"]==j
