import hashlib,io,json,threading,subprocess,sys,time,uuid
import pytest
from aethergrid.domain import job,canonical,ContractError
from aethergrid.store import Store
from aethergrid.client import ApiError
from aethergrid.worker import private_write
from aethergrid.hardware import inventory
from aethergrid.backup import backup,verify_backup,restore
from fractions import Fraction
import struct
from test_tls_api import live

def test_actual_data_workflows(live,tmp_path):
    factory,admin,store=live;op=factory(admin)
    raw=b"Abc\x00\xffz";h=hashlib.sha256(raw).hexdigest()
    imported=op.upload("/v1/inputs",io.BytesIO(raw),None,h,len(raw))
    assert imported=={"digest":h,"size":len(raw)}
    transform=job("file_transform",{"operation":"ascii_upper"},inputs=[{"name":"input.bin",**imported}])
    first=op.call("/v1/jobs",transform,key="transform")["job"]
    second=op.call("/v1/jobs",job("file_transform",{"operation":"reverse"},dependencies=[first],inputs=[{"name":"input.bin","job":first,"output":"result.bin"}]),key="reverse")["job"]
    ex=op.call("/v1/experiments",{"seed":7,"count":123,"shard_size":31})
    assert ex==op.call("/v1/experiments",{"seed":7,"count":123,"shard_size":31})
    root=tmp_path/"worker data";root.mkdir()
    caps={"cpu_slots":1,"memory_mib":256,"scratch_mib":64}
    pair=op.call("/v1/enrollments",{"ttl_ms":60000})["token"]
    en=factory(pair).call("/v1/workers/enroll",{"inventory":inventory(root,**caps),"boot":"enroll"})
    cfg=root/"worker.json"
    private_write(cfg,canonical({"host":op.host,"port":op.port,"ca":str(tmp_path/"pki"/"ca.pem"),"pin":op.pin,"credential":en["credential"],"boot":"enroll","worker":en["worker"],"caps":caps}))
    # The live fixture owns the CA in its data path. Reuse its exact trust root.
    if not (tmp_path/"pki"/"ca.pem").exists():raise AssertionError("fixture CA missing")
    proc=subprocess.Popen([sys.executable,"-m","aethergrid.cli","worker","run","--config",str(cfg)])
    try:
        until=time.monotonic()+40
        while time.monotonic()<until:
            a=op.call("/v1/jobs/"+second);b=op.call("/v1/experiments/"+ex["manifest"]["id"])
            if a["state"] in ("FAILED","CANCELED") or b["state"] in ("FAILED","CANCELED"):pytest.fail("workflow failed")
            if a["state"]==b["state"]=="SUCCEEDED":break
            assert proc.poll() is None
            time.sleep(.1)
        assert a["state"]==b["state"]=="SUCCEEDED"
        sink=io.BytesIO();op.download(a["receipt"]["output"]["digest"],sink)
        assert sink.getvalue()==raw.upper()[::-1]
        assert a["receipt"]["inputs"][0]["digest"]==op.call("/v1/jobs/"+first)["receipt"]["output"]["digest"]
        sink=io.BytesIO();op.download(b["jobs"]["reduce"]["receipt"]["output"]["digest"],sink)
        expected=0
        for index in range(123):
            x,y=[int.from_bytes(hashlib.sha256(b"aethergrid-sha256-v1\0"+struct.pack(">QQI",7,index,k)).digest()[:8],"big") for k in (0,1)]
            expected+=x*x+y*y<2**128
        result=json.loads(sink.getvalue())
        assert result["hits"]==expected
        assert Fraction(result["numerator"],result["denominator"])==Fraction(4*expected,123)
        assert op.call("/v1/experiments",{"seed":7,"count":123,"shard_size":31})==b
    finally:
        if proc.poll() is None:proc.kill();proc.wait(timeout=10)

def test_import_backup_and_unknown_input(tmp_path):
    s=Store(tmp_path/"data")
    try:
        raw=b"input";h=hashlib.sha256(raw).hexdigest()
        spec=job("file_transform",{"operation":"reverse"},inputs=[{"name":"input.bin","digest":h,"size":len(raw)}])
        with pytest.raises(ContractError):s.submit(spec,"missing")
        s.import_blob(io.BytesIO(raw),h,len(raw))
        j=s.submit(spec,"present")
        manifest=backup(s,tmp_path/"backup")
        assert {"digest":h,"size":len(raw)} in manifest["blobs"]
        assert verify_backup(tmp_path/"backup")==manifest
        from aethergrid.cas import verify
        restored=restore(tmp_path/"backup",tmp_path/"restored")
        assert verify(tmp_path/"restored",h,len(raw)).read_bytes()==raw
    finally:s.close()
