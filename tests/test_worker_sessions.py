import pytest
from aethergrid.domain import job,Conflict
from aethergrid.local_lock import LocalLock
from aethergrid.client import ApiError
from test_tls_api import live
from test_store import inventory

def test_local_duplicate_lock(tmp_path):
    p=tmp_path/"worker.lock"
    with LocalLock(p):
        with pytest.raises(OSError):
            with LocalLock(p):pass
    with LocalLock(p):pass

def test_live_session_fences_clone_and_reconciles(live):
    factory,admin,store=live
    op=factory(admin)
    pair=op.call("/v1/enrollments",{"ttl_ms":60000})["token"]
    en=factory(pair).call("/v1/workers/enroll",{"inventory":inventory(),"boot":"enroll"})
    first=factory(en["credential"]);first.boot="first"
    clone=factory(en["credential"]);clone.boot="clone"
    first.call("/v1/workers/me/session/open",{"boot":first.boot,"inventory":inventory()})
    with pytest.raises(ApiError) as ex:clone.call("/v1/workers/me/session/open",{"boot":clone.boot,"inventory":inventory()})
    assert ex.value.status==409
    j=op.call("/v1/jobs",job(),key="session-job")["job"]
    with pytest.raises(ApiError) as ex:clone.call("/v1/workers/me/claim",{})
    assert ex.value.status==409
    a=first.call("/v1/workers/me/claim",{})
    path="/v1/attempts/"+a["attempt"]
    with pytest.raises(ApiError):clone.call(path+"/start",{"generation":1})
    first.call(path+"/start",{"generation":1})
    for action,payload in [("renew",{}),("fail",{"reason":"CLONE","transient":False}),("uploads/result.json",{"base64":"e30="}),("complete",{"manifest":{"name":"result.json","digest":"0"*64,"size":2}})]:
        with pytest.raises(ApiError) as ex:clone.call(path+"/"+action,{"generation":1,**payload})
        assert ex.value.status==409
    assert op.call("/v1/jobs/"+j)["state"]=="RUNNING"
    with pytest.raises(ApiError):first.call("/v1/workers/me/session/close",{})
    op.call("/v1/workers/"+en["worker"]+"/quarantine",{})
    with pytest.raises(ApiError):first.call(path+"/renew",{"generation":1})
    assert op.call("/v1/jobs/"+j)["state"]=="RETRY_WAIT"
    with pytest.raises(ApiError):op.call("/v1/workers/"+en["worker"]+"/reconcile",{"confirmed":False})
    op.call("/v1/workers/"+en["worker"]+"/reconcile",{"confirmed":True})
    clone.call("/v1/workers/me/session/open",{"boot":clone.boot,"inventory":inventory()})
    with pytest.raises(ApiError):first.call("/v1/workers/me/claim",{})
    clone.call("/v1/workers/me/session/close",{})
    first.call("/v1/workers/me/session/open",{"boot":first.boot,"inventory":inventory()})
    first.call("/v1/workers/me/session/close",{})
