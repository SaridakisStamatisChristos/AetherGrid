"""Additional independent transaction, scheduling and publication challenges."""
import concurrent.futures
import threading
import pytest
from aethergrid.store import Store
from aethergrid.domain import job,Conflict
from test_store import inventory,Clock

def test_concurrent_submission_and_diamond(tmp_path):
    clock=Clock();s=Store(tmp_path,clock=clock,wall=clock)
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            ids=list(pool.map(lambda _:s.submit(job(),"same-key"),range(24)))
        assert len(set(ids))==1
        with pytest.raises(Conflict):s.submit(job(priority=1),"same-key")
        nodes=[{"name":"a","spec":job(),"after":[]},{"name":"b","spec":job(),"after":["a"]},{"name":"c","spec":job(),"after":["a"]},{"name":"d","spec":job(),"after":["b","c"]}]
        wf=s.workflow(nodes,"diamond")["jobs"]
        w=s.register(inventory(),"boot")
        claimed=[]
        while (a:=s.claim(w)) is not None:
            claimed.append(a["job"]);s.start(w,a["attempt"],a["generation"])
            m=s.stage(w,a["attempt"],a["generation"],"result.json",b"{}")
            s.complete(w,a["attempt"],a["generation"],m)
        assert len(claimed)==5 and len(set(claimed))==5
        assert claimed.index(wf["a"])<claimed.index(wf["b"])<claimed.index(wf["d"])
        assert claimed.index(wf["a"])<claimed.index(wf["c"])<claimed.index(wf["d"])
    finally:s.close()

def test_racing_cancel_and_complete_one_terminal_decision(tmp_path):
    s=Store(tmp_path)
    try:
        w=s.register(inventory(),"boot")
        for i in range(12):
            j=s.submit(job(),f"race-{i}")
            a=s.claim(w);s.start(w,a["attempt"],1)
            m=s.stage(w,a["attempt"],1,"result.json",b"{}")
            barrier=threading.Barrier(2)
            def complete():
                barrier.wait()
                try:s.complete(w,a["attempt"],1,m)
                except Conflict:pass
            def cancel():
                barrier.wait()
                try:s.cancel(j)
                except Conflict:pass
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                x=pool.submit(complete);y=pool.submit(cancel);x.result();y.result()
            row=s.get(j)
            if row["state"]=="CANCEL_REQUESTED":s.canceled(w,a["attempt"],1)
            row=s.get(j)
            assert row["state"] in ("CANCELED","SUCCEEDED")
            assert (row["receipt"] is not None)==(row["state"]=="SUCCEEDED")
            with s.connection() as c:
                assert c.execute("SELECT COUNT(*) FROM refs WHERE job=?",(j,)).fetchone()[0]==int(row["state"]=="SUCCEEDED")
                assert c.execute("SELECT COUNT(*) FROM reservations WHERE attempt=?",(a["attempt"],)).fetchone()[0]==0
    finally:s.close()

def test_canceled_frame_range_cannot_publish(tmp_path):
    s=Store(tmp_path)
    try:
        from aethergrid.profiles import installed_profiles
        inv=inventory();inv["profiles"]=["render_frames:1"];inv["fingerprints"]={"render_frames:1":installed_profiles()["render_frames:1"]}
        w=s.register(inv,"boot")
        j=s.submit(job("render_frames",{"seed":42,"start":0,"count":12}),"render")
        a=s.claim(w);s.start(w,a["attempt"],1)
        m=s.stage(w,a["attempt"],1,"frames.zip",b"partial")
        s.cancel(j)
        with pytest.raises(Conflict):s.complete(w,a["attempt"],1,m)
        s.canceled(w,a["attempt"],1)
        assert s.get(j)["receipt"] is None
        assert not s.list_artifacts()
    finally:s.close()
