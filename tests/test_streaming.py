import hashlib,io
import pytest
from aethergrid.domain import job,ContractError
from aethergrid.cas import put_stream,path
from aethergrid.client import ApiError
from test_tls_api import live
from test_store import inventory

def test_stream_integrity_and_cleanup(tmp_path):
    raw=b"x"*100000;h=hashlib.sha256(raw).hexdigest()
    for data,size in [(raw[:-1],len(raw)),(b"z"*len(raw),len(raw))]:
        with pytest.raises(ContractError):put_stream(tmp_path,io.BytesIO(data),h,size)
        assert not path(tmp_path,h).exists()
        assert not list(tmp_path.rglob(".stage-*"))
    assert put_stream(tmp_path,io.BytesIO(raw),h,len(raw))==(h,len(raw))

def test_actual_https_binary_upload(live):
    factory,admin,store=live;op=factory(admin)
    pair=op.call("/v1/enrollments",{"ttl_ms":60000})["token"]
    en=factory(pair).call("/v1/workers/enroll",{"inventory":inventory(),"boot":"enroll"})
    w=factory(en["credential"]);w.boot="stream"
    w.call("/v1/workers/me/session/open",{"boot":w.boot,"inventory":inventory()})
    j=op.call("/v1/jobs",job(),key="stream")["job"]
    a=w.call("/v1/workers/me/claim",{});p="/v1/attempts/"+a["attempt"]
    w.call(p+"/start",{"generation":1})
    raw=b'{"hits":42}';h=hashlib.sha256(raw).hexdigest()
    with pytest.raises(ApiError) as ex:w.upload(p+"/uploads/result.json",io.BytesIO(raw),1,"0"*64,len(raw))
    assert ex.value.status==422
    m=w.upload(p+"/uploads/result.json",io.BytesIO(raw),1,h,len(raw))
    assert w.upload(p+"/uploads/result.json",io.BytesIO(raw),1,h,len(raw))==m
    with pytest.raises(ApiError):w.upload(p+"/uploads/result.json",io.BytesIO(b"x"*len(raw)),1,h,len(raw))
    w.call(p+"/complete",{"generation":1,"manifest":m})
    assert op.call("/v1/jobs/"+j)["state"]=="SUCCEEDED"
    out=io.BytesIO()
    assert op.download(h,out)==len(raw) and out.getvalue()==raw
    with pytest.raises(ApiError) as ex:w.download(h,io.BytesIO())
    assert ex.value.status==403

def test_enospc_before_publication(tmp_path,monkeypatch):
    import errno,os
    raw=b"x"*1000;h=hashlib.sha256(raw).hexdigest()
    def fail(_):raise OSError(errno.ENOSPC,"injected fsync failure")
    monkeypatch.setattr(os,"fsync",fail)
    with pytest.raises(OSError):put_stream(tmp_path,io.BytesIO(raw),h,len(raw))
    assert not path(tmp_path,h).exists()
    assert not list(tmp_path.rglob(".stage-*"))
