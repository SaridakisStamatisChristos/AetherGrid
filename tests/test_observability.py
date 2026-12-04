import pytest
from aethergrid.domain import job,ContractError
from test_tls_api import live
from test_store import inventory

def test_filter_clone_metrics(live):
    factory,admin,store=live;op=factory(admin)
    j=op.call("/v1/jobs",job(name="Alpha"),key="one")["job"]
    op.call("/v1/jobs/"+j+"/cancel",{})
    clone=op.call("/v1/jobs/"+j+"/clone",{},key="one")["job"]
    assert clone!=j and op.call("/v1/jobs/"+j+"/clone",{},key="one")["job"]==clone
    assert [r["id"] for r in op.call("/v1/jobs?state=QUEUED&search=alp")]==[clone]
    assert op.call("/v1/jobs?after=1&limit=1")[0]["id"]==clone
    m=op.call("/v1/metrics");assert m["jobs"]["CANCELED"]==1 and m["jobs"]["QUEUED"]==1
    assert m["sampled_cpu_mean"] is None
    assert op.call("/v1/jobs/"+clone+"/diagnostics")["workers"]==[]

def test_hardware_report_and_malformed_telemetry(tmp_path):
    from aethergrid.hardware import inventory as actual
    from aethergrid.store import Store
    inv=actual(tmp_path,cpu_slots=1,memory_mib=256,scratch_mib=64)
    s=Store(tmp_path/"data")
    try:
        w=s.register(inv,"boot")
        assert s.list_workers()[0]["inventory"]["sensors"]["ram_bytes"]>0
        assert s.metrics()["telemetry_workers"]==1
        inv["sensors"]["cpu_percent"]=True
        with pytest.raises(ContractError):s.heartbeat(w,"boot",inv)
    finally:s.close()

def test_locked_api_contract_and_profiles(live):
    factory,admin,store=live;op=factory(admin)
    schema=op.call("/v1/openapi")
    assert schema["openapi"]=="3.1.0"
    assert schema["paths"]["/v1/jobs"]["post"]["requestBody"]["content"]["application/json"]["schema"]["$ref"]=="#/components/schemas/JobSpec"
    profiles=op.call("/v1/profiles")
    assert len(profiles)==6
    assert all(len(p["fingerprint"])==64 for p in profiles)
