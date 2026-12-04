import pytest
from aethergrid.backup import backup,verify_backup,restore
from aethergrid.store import Store
from aethergrid.auth import Auth,Unauthorized
from aethergrid.domain import job,ContractError
from aethergrid.cas import path
from test_store import inventory

def test_backup_restore_and_corruption(tmp_path):
    s=Store(tmp_path/"data")
    old=Auth(s).initialize()
    w=s.register(inventory(),"boot")
    j=s.submit(job(),"one")
    a=s.claim(w);s.start(w,a["attempt"],1)
    m=s.stage(w,a["attempt"],1,"result.json",b'{"hits":1}')
    s.complete(w,a["attempt"],1,m)
    dst=tmp_path/"backup"
    try:
        assert backup(s,dst)==verify_backup(dst)
        out=tmp_path/"restored"
        new=restore(dst,out)
        t=Store(out)
        try:
            assert t.get(j)["state"]=="SUCCEEDED"
            assert t.scrub()["ready"]
            assert Auth(t).authenticate(new["operator_credential"],"operator")=="operator"
            with pytest.raises(Unauthorized):Auth(t).authenticate(old,"operator")
        finally:t.close()
        path(dst,m["digest"]).write_bytes(b"corruption")
        with pytest.raises(ContractError):verify_backup(dst)
        path(s.root,m["digest"]).unlink()
        assert not s.scrub()["ready"]
    finally:s.close()
