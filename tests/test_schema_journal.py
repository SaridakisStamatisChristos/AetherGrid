import os,sqlite3
import pytest
from aethergrid.store import Store
from aethergrid.domain import job,ContractError,canonical
from aethergrid.cas import path
from aethergrid.journal import record_child,inspect,recover
from aethergrid.private_files import write_private
from test_store import inventory

def test_unknown_future_schema_rejected(tmp_path):
    s=Store(tmp_path)
    with s.tx() as c:c.execute("INSERT INTO schema_migrations VALUES(6)")
    s.close()
    with pytest.raises(ContractError):Store(tmp_path)

def test_startup_scrub_blocks_dispatch(tmp_path):
    s=Store(tmp_path)
    try:
        w=s.register(inventory(),"boot");j=s.submit(job(),"first")
        a=s.claim(w);s.start(w,a["attempt"],1);m=s.stage(w,a["attempt"],1,"result.json",b"{}");s.complete(w,a["attempt"],1,m)
        path(tmp_path,m["digest"]).write_bytes(b"bad")
        s.submit(job(),"second")
    finally:s.close()
    s=Store(tmp_path)
    try:
        w=s.register(inventory(),"new")
        assert not s.startup_integrity["ready"] and s.claim(w) is None
        path(tmp_path,m["digest"]).write_bytes(b"{}")
        assert s.scrub()["ready"] and s.claim(w) is not None
    finally:s.close()

def test_journal_never_clears_live_identity(tmp_path):
    p=tmp_path/"active-attempt.json"
    write_private(p,canonical({"attempt":"test","generation":1,"boot":"test"}))
    record_child(p,os.getpid(),"test",1,"test")
    assert inspect(tmp_path)["child"]=="recorded-child-alive"
    with pytest.raises(ContractError):recover(tmp_path,True)
    p.unlink();write_private(p,canonical({"attempt":"test","generation":1,"boot":"test"}))
    assert inspect(tmp_path)["child"]=="unknown"
    with pytest.raises(ContractError):recover(tmp_path,False)
    assert recover(tmp_path,True)["cleared"]

def test_only_positive_termination_proof_autoclears(tmp_path):
    from aethergrid.journal import mark_terminated,recover_confirmed
    p=tmp_path/"active-attempt.json"
    write_private(p,canonical({"attempt":"test","generation":1,"boot":"test"}))
    assert recover_confirmed(p) is False and p.exists()
    # Positive proof is written by the runner after successful handle/group cleanup.
    mark_terminated(p)
    assert recover_confirmed(p) is True and not p.exists()
