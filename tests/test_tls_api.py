import ssl
import threading
import pytest
from aethergrid.store import Store
from aethergrid.api import ApiServer
from aethergrid.tls import create_pki
from aethergrid.client import Client,ApiError
from aethergrid.domain import job
from test_store import inventory

@pytest.fixture
def live(tmp_path):
    pki=tmp_path/"pki"
    pin=create_pki(pki,"127.0.0.1")
    s=Store(tmp_path/"data")
    server=ApiServer(("127.0.0.1",0),s,pki)
    admin=server.auth.initialize()
    thread=threading.Thread(target=server.serve_forever)
    thread.start()
    def client(t,p=pin): return Client("127.0.0.1",server.server_port,pki/"ca.pem",p,t)
    try: yield client,admin,s
    finally:
        server.shutdown(); server.server_close(); thread.join(); s.close()

def test_tls_roles_and_replay(live):
    client,admin,s=live
    op=client(admin)
    with pytest.raises(ssl.SSLError): client(admin,"0"*64).call("/v1/jobs")
    pair=op.call("/v1/enrollments",{"ttl_ms":60000})["token"]
    body={"inventory":inventory(),"boot":"boot"}
    worker=client(pair).call("/v1/workers/enroll",body)
    with pytest.raises(ApiError) as exc: client(pair).call("/v1/workers/enroll",body)
    assert exc.value.status==401
    w=client(worker["credential"])
    w.boot="test-boot"
    w.call("/v1/workers/me/session/open",{"boot":w.boot,"inventory":inventory()})
    with pytest.raises(ApiError) as exc: w.call("/v1/jobs")
    assert exc.value.status==403
    j=op.call("/v1/jobs",job(),key="pi")["job"]
    a=w.call("/v1/workers/me/claim",{})
    assert a["job"]==j
    op.call("/v1/workers/"+worker["worker"]+"/revoke",{})
    with pytest.raises(ApiError) as exc: w.call("/v1/workers/me/claim",{})
    assert exc.value.status==401
