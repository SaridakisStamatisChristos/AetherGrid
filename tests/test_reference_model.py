"""Independent small state machine; bounded enumeration, not a formal proof."""
from dataclasses import dataclass
from itertools import product
import sqlite3
import pytest
from aethergrid.store import Store
from aethergrid.domain import job,Conflict
from test_store import inventory,Clock

ACTIONS=("claim","start","complete","cancel","ack","expire","fail","restart","retry")
@dataclass(frozen=True)
class Model:
    state:str="QUEUED"
    generation:int=0
    expired:bool=False
    accepted:int=0
    retry_ready:bool=False

    def step(self,action):
        s,g,e,p,r=self.state,self.generation,self.expired,self.accepted,self.retry_ready
        if action=="claim":
            if s=="QUEUED" or s=="RETRY_WAIT" and r:return Model("LEASED",g+1,e,p)
            return self
        if action=="start" and s in ("LEASED","RUNNING"):return Model("RUNNING",g,e,p)
        if action=="complete" and s=="RUNNING":return Model("SUCCEEDED",g,e,1)
        if action=="complete" and s=="SUCCEEDED":return self
        if action=="cancel":
            if s in ("LEASED","RUNNING","CANCEL_REQUESTED"):return Model("CANCEL_REQUESTED",g,e,p)
            if s in ("QUEUED","RETRY_WAIT"):return Model("CANCELED",g,e,p)
        if action=="ack" and s=="CANCEL_REQUESTED":return Model("CANCELED",g,e,p)
        if action in ("expire","restart") and s in ("LEASED","RUNNING","CANCEL_REQUESTED"):
            return Model("CANCELED" if s=="CANCEL_REQUESTED" else "RETRY_WAIT" if g<2 else "FAILED",g,True,p)
        if action=="fail" and s in ("LEASED","RUNNING"):return Model("RETRY_WAIT" if g<2 else "FAILED",g,e,p)
        if action=="retry":
            if s=="RETRY_WAIT":return Model(s,g,e,p,True)
            if s in ("LEASED","RUNNING","CANCEL_REQUESTED"):return self.step("expire")
            return self
        if action=="restart" and s=="RETRY_WAIT":return Model(s,g,e,p,False)
        if action in ("expire","restart"):return self
        return None

def traces():
    # Reach every abstract state within six steps, then challenge all outgoing
    # transitions including forbidden operations. Keep deterministic shortest witnesses.
    seen={Model():()};frontier=[Model()]
    for _ in range(6):
        next_states=[]
        for m in frontier:
            for a in ACTIONS:
                n=m.step(a)
                if n is not None and n not in seen:
                    seen[n]=seen[m]+(a,);next_states.append(n)
        frontier=next_states
    return [trace+(action,) for trace in seen.values() for action in ACTIONS]

@pytest.mark.parametrize("trace",traces(),ids=lambda x:"-".join(x))
def test_lifecycle_reference(tmp_path,trace):
    clock=Clock();s=Store(tmp_path,clock=clock,wall=clock,lease_ms=1000,freshness_ms=100000)
    w=s.register(inventory(),"boot");j=s.submit(job(max_attempts=2),"model")
    attempt=None;manifest=None;m=Model()
    try:
        for action in trace:
            expected=m.step(action)
            try:
                if action=="claim":
                    if m.state=="RETRY_WAIT" and m.retry_ready:w=s.register(inventory(),"replacement")
                    got=s.claim(w)
                    if got:attempt=got;manifest=None
                elif action=="start":
                    if attempt is None:raise Conflict("no attempt")
                    s.start(w,attempt["attempt"],attempt["generation"])
                    if m.state=="LEASED":manifest=s.stage(w,attempt["attempt"],attempt["generation"],"result.json",b"{}")
                elif action=="complete":
                    if attempt is None or manifest is None:raise Conflict("no staged output")
                    s.complete(w,attempt["attempt"],attempt["generation"],manifest)
                elif action=="cancel":s.cancel(j)
                elif action=="ack":
                    if attempt is None:raise Conflict("no attempt")
                    s.canceled(w,attempt["attempt"],attempt["generation"])
                elif action=="fail":
                    if attempt is None:raise Conflict("no attempt")
                    s.fail(w,attempt["attempt"],attempt["generation"],"IO_TEMPORARY",True)
                elif action=="expire":
                    if m.state in ("LEASED","RUNNING","CANCEL_REQUESTED"):clock.t+=1000
                    s.reap()
                elif action=="retry":
                    clock.t+=2000;s.reap()
                elif action=="restart":
                    s.close();s=Store(tmp_path,clock=clock,wall=clock,lease_ms=1000,freshness_ms=100000)
                    if m.state=="QUEUED":w=s.register(inventory(),"restart")
                assert expected is not None,("illegal accepted",trace,action,m)
                m=expected
            except Conflict:
                assert expected is None,("unexpected conflict",trace,action,m)
            row=s.get(j)
            assert (row["state"],row["generation"],int(row["receipt"] is not None))==(m.state,m.generation,m.accepted),(trace,action)
            with s.connection() as c:
                count=c.execute("SELECT COUNT(*) FROM reservations").fetchone()[0]
                refs=c.execute("SELECT COUNT(*) FROM refs WHERE job=?",(j,)).fetchone()[0]
            assert count==int(m.state in ("LEASED","RUNNING","CANCEL_REQUESTED"))
            assert refs==m.accepted
            if m.state=="CANCELED":assert row["termination_confirmed"]==int(not m.expired)
    finally:s.close()

@pytest.mark.parametrize("table",["jobs","dependencies","events","idempotency"])
def test_submit_transaction_fault(tmp_path,table):
    s=Store(tmp_path)
    try:
        p=s.submit(job(),"parent")
        with s.tx() as c:
            c.execute("CREATE TRIGGER reject_insert BEFORE INSERT ON "+table+" BEGIN SELECT RAISE(ABORT,'injected failure'); END")
        before=s.events()
        with pytest.raises(sqlite3.IntegrityError):s.submit(job(dependencies=[p]),"fault")
        assert len(s.list_jobs())==1 and s.events()==before
        with s.tx() as c:c.execute("DROP TRIGGER reject_insert")
        assert s.submit(job(dependencies=[p]),"fault")!=p
    finally:s.close()

@pytest.mark.parametrize("table",["attempts","reservations","events"])
def test_claim_transaction_fault(tmp_path,table):
    s=Store(tmp_path)
    try:
        w=s.register(inventory(),"boot");j=s.submit(job(),"job")
        with s.tx() as c:c.execute("CREATE TRIGGER reject_insert BEFORE INSERT ON "+table+" BEGIN SELECT RAISE(ABORT,'injected failure'); END")
        before=s.events()
        with pytest.raises(sqlite3.IntegrityError):s.claim(w)
        assert s.get(j)["state"]=="QUEUED" and s.get(j)["attempts"]==[] and s.events()==before
        assert s.list_workers()[0]["reserved"]["cpu_slots"]==0
    finally:s.close()

@pytest.mark.parametrize("table",["refs","events"])
def test_complete_transaction_fault(tmp_path,table):
    s=Store(tmp_path)
    try:
        w=s.register(inventory(),"boot");j=s.submit(job(),"job");a=s.claim(w);s.start(w,a["attempt"],1)
        m=s.stage(w,a["attempt"],1,"result.json",b"{}")
        with s.tx() as c:c.execute("CREATE TRIGGER reject_insert BEFORE INSERT ON "+table+" BEGIN SELECT RAISE(ABORT,'injected failure'); END")
        before=s.events()
        with pytest.raises(sqlite3.IntegrityError):s.complete(w,a["attempt"],1,m)
        assert s.get(j)["state"]=="RUNNING" and s.get(j)["receipt"] is None and s.events()==before
        with s.connection() as c:assert c.execute("SELECT COUNT(*) FROM refs").fetchone()[0]==0
        assert s.list_workers()[0]["reserved"]["cpu_slots"]==1
    finally:s.close()
