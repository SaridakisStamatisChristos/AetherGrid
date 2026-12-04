import os,time
from aethergrid.store import Store
from aethergrid.cas import put,path
from aethergrid.domain import job
from test_store import inventory

def test_gc_preserves_accepted_and_active(tmp_path):
    s=Store(tmp_path)
    try:
        w=s.register(inventory(),"boot")
        s.submit(job(),"accepted")
        a=s.claim(w);s.start(w,a["attempt"],1)
        m=s.stage(w,a["attempt"],1,"result.json",b"accepted")
        s.complete(w,a["attempt"],1,m)
        s.submit(job(),"active")
        a=s.claim(w);s.start(w,a["attempt"],1)
        active=s.stage(w,a["attempt"],1,"result.json",b"active")
        orphan,_=put(tmp_path,b"orphan")
        young,_=put(tmp_path,b"young")
        old=time.time()-90000
        for h in (m["digest"],active["digest"],orphan):os.utime(path(tmp_path,h),(old,old))
        plan=s.gc_plan()
        assert plan["dry_run"] and plan["candidates"]==[{"digest":orphan,"size":6}]
        assert path(tmp_path,orphan).exists() and path(tmp_path,young).exists()
        s.fail(w,a["attempt"],1,"PERMANENT")
        assert {x["digest"] for x in s.gc_plan()["candidates"]}=={orphan,active["digest"]}
        assert path(tmp_path,m["digest"]).exists()
    finally:s.close()
