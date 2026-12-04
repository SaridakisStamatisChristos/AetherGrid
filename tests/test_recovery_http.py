import base64
import threading
import pytest
from aethergrid.domain import job
from aethergrid.client import ApiError,Client
from aethergrid.store import Store
from aethergrid.api import ApiServer
from aethergrid.tls import create_pki
from test_store import inventory,Clock

def test_expiry_retry_cross_worker_and_restart(tmp_path):
    clock=Clock()
    pki=tmp_path/"pki";pin=create_pki(pki,"127.0.0.1")
    root=tmp_path/"state"
    s=Store(root,clock=clock,wall=clock,lease_ms=1000,freshness_ms=2000)
    def launch(store):
        server=ApiServer(("127.0.0.1",0),store,pki)
        t=threading.Thread(target=server.serve_forever);t.start()
        def client(token):return Client("127.0.0.1",server.server_port,pki/"ca.pem",pin,token)
        return server,t,client
    server,t,client=launch(s)
    admin=server.auth.initialize()
    def close():
        server.shutdown();server.server_close();t.join();s.close()
    try:
        op=client(admin)
        workers=[]
        for i in range(2):
            pair=op.call("/v1/enrollments",{"ttl_ms":60000})["token"]
            en=client(pair).call("/v1/workers/enroll",{"inventory":inventory(),"boot":"enroll"})
            w=client(en["credential"]);w.boot=f"worker-{i}"
            w.call("/v1/workers/me/session/open",{"boot":w.boot,"inventory":inventory()})
            workers.append((w,en))
        (w1,e1),(w2,e2)=workers
        j=op.call("/v1/jobs",job(),key="recover")["job"]
        a=w1.call("/v1/workers/me/claim",{});p="/v1/attempts/"+a["attempt"]
        w1.call(p+"/start",{"generation":1})
        assert w1.call("/v1/workers/me/claim",{}) is None
        with pytest.raises(ApiError):w2.call(p+"/renew",{"generation":1})
        clock.t+=1000
        s.reap()
        assert op.call("/v1/jobs/"+j)["state"]=="RETRY_WAIT"
        with pytest.raises(ApiError):w1.call(p+"/uploads/result.json",{"generation":1,"base64":"e30="})
        clock.t+=1000
        w2.call("/v1/workers/me/heartbeat",{"boot":w2.boot,"inventory":inventory()})
        b=w2.call("/v1/workers/me/claim",{});assert b["generation"]==2
        q="/v1/attempts/"+b["attempt"]
        w2.call(q+"/start",{"generation":2})
        m=w2.call(q+"/uploads/result.json",{"generation":2,"base64":"e30="})
    finally:close()
    s=Store(root,clock=clock,wall=clock,lease_ms=1000,freshness_ms=2000)
    server,t,client=launch(s)
    try:
        op=client(admin)
        assert op.call("/v1/jobs/"+j)["state"]=="RETRY_WAIT"
        w2=client(e2["credential"]);w2.boot="worker-1"
        with pytest.raises(ApiError):w2.call(q+"/complete",{"generation":2,"manifest":m})
        op.call("/v1/workers/"+e2["worker"]+"/reconcile",{"confirmed":True})
        w2.boot="restart"
        w2.call("/v1/workers/me/session/open",{"boot":w2.boot,"inventory":inventory()})
        clock.t+=2000
        w2.call("/v1/workers/me/heartbeat",{"boot":w2.boot,"inventory":inventory()})
        c=w2.call("/v1/workers/me/claim",{});assert c["generation"]==3
        z="/v1/attempts/"+c["attempt"]
        w2.call(z+"/start",{"generation":3})
        m=w2.call(z+"/uploads/result.json",{"generation":3,"base64":"e30="})
        receipt=w2.call(z+"/complete",{"generation":3,"manifest":m})
        assert receipt==w2.call(z+"/complete",{"generation":3,"manifest":m})
        row=op.call("/v1/jobs/"+j)
        assert row["state"]=="SUCCEEDED" and [a["state"] for a in row["attempts"]]==["EXPIRED","EXPIRED","SUCCEEDED"]
    finally:close()
