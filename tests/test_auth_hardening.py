import pytest
import ssl
from aethergrid.client import Client,ApiError
from aethergrid.domain import job
from test_tls_api import live
from test_store import inventory

def test_expired_pairing(live):
    factory,admin,store=live
    op=factory(admin)
    pair=op.call("/v1/enrollments",{"ttl_ms":1000})["token"]
    with store.tx() as c:c.execute("UPDATE pair_tokens SET expires=0")
    with pytest.raises(ApiError) as ex:factory(pair).call("/v1/workers/enroll",{"inventory":inventory(),"boot":"enroll"})
    assert ex.value.status==401

def test_unauthenticated_pair_rate_limit(live):
    factory,admin,store=live
    invalid=factory("x"*43)
    statuses=[]
    for i in range(32):
        with pytest.raises(ApiError) as ex:invalid.call("/v1/workers/enroll",{"inventory":inventory(),"boot":"enroll"})
        statuses.append(ex.value.status)
    assert 429 in statuses and all(x in (401,429) for x in statuses)
    assert store.list_workers()==[]

def test_retry_classification(live):
    factory,admin,store=live
    op=factory(admin)
    pair=op.call("/v1/enrollments",{"ttl_ms":60000})["token"]
    en=factory(pair).call("/v1/workers/enroll",{"inventory":inventory(),"boot":"enroll"})
    w=factory(en["credential"]);w.boot="active"
    w.call("/v1/workers/me/session/open",{"boot":w.boot,"inventory":inventory()})
    j=op.call("/v1/jobs",job(),key="retry")["job"]
    a=w.call("/v1/workers/me/claim",{});p="/v1/attempts/"+a["attempt"]
    w.call(p+"/start",{"generation":1})
    with pytest.raises(ApiError) as ex:w.call(p+"/fail",{"generation":1,"reason":"CHILD_FAILED","transient":True})
    assert ex.value.status==422
    assert op.call("/v1/jobs/"+j)["state"]=="RUNNING"
    w.call(p+"/fail",{"generation":1,"reason":"WORKER_STOPPED","transient":True})
    assert op.call("/v1/jobs/"+j)["state"]=="RETRY_WAIT"
