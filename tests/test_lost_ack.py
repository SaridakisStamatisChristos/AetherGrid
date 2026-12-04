import pytest
from aethergrid.domain import job
from test_tls_api import live
from test_store import inventory

def test_idempotent_start_preserves_original_deadline(live):
    factory,admin,store=live;op=factory(admin)
    pair=op.call("/v1/enrollments",{"ttl_ms":60000})["token"]
    en=factory(pair).call("/v1/workers/enroll",{"inventory":inventory(),"boot":"enroll"})
    w=factory(en["credential"]);w.boot="ack"
    w.call("/v1/workers/me/session/open",{"boot":w.boot,"inventory":inventory()})
    j=op.call("/v1/jobs",job(),key="ack")["job"]
    a=w.call("/v1/workers/me/claim",{});p="/v1/attempts/"+a["attempt"]
    first=w.call(p+"/start",{"generation":1})
    before=store.get(j)["attempts"][0]
    second=w.call(p+"/start",{"generation":1})
    after=store.get(j)["attempts"][0]
    assert 0<second["lease_ms"]<=first["lease_ms"]
    assert before["start_ms"]==after["start_ms"] and before["deadline"]==after["deadline"]
    assert len([e for e in store.events() if e["kind"]=="START"])==1
