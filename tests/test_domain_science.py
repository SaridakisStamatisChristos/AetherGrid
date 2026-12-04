import hashlib
import json
from pathlib import Path
import pytest
from aethergrid.domain import job,validate_job,canonical,ContractError
from aethergrid.science import pi,partition,reduce_pi,grid

def test_example():
    spec=json.loads((Path(__file__).resolve().parents[1]/"examples"/"pi-job.json").read_text())
    assert canonical(validate_job(spec))==canonical(spec)

@pytest.mark.parametrize("changes",[
    {"schema_version":True},{"priority":float("nan")},{"resources":{"cpu_slots":True,"memory_mib":128,"scratch_mib":64}},
    {"profile":{"id":"shell","version":"1"}},{"outputs":[{"name":"../result.json","max_bytes":4096}]},
    {"parameters":{"seed":0,"start":2**64-1,"count":2}},{"parameters":{"seed":0,"start":0,"count":0}},
    {"parameters":{"seed":0,"start":0,"count":1,"command":"anything"}},
    {"name":"CON.json"},{"inputs":[{"digest":"bad"}]}
])
def test_bad_jobs(changes):
    with pytest.raises(ContractError):
        job(**changes)

def oracle(seed,n):
    hits=0
    for i in range(n):
        prefix=b"aethergrid-sha256-v1"+bytes([0])+seed.to_bytes(8,"big")+i.to_bytes(8,"big")
        xy=[int(hashlib.sha256(prefix+j.to_bytes(4,"big")).hexdigest()[:16],16) for j in (0,1)]
        hits+=sum(v**2 for v in xy)<2**128
    return hits

def test_partition_oracle():
    for n in range(1,32):
        expected=oracle(42,n)
        for size in range(1,n+2):
            plan=partition(n,size)
            results=[pi({"seed":42,"start":s,"count":e-s}) for s,e in plan]
            assert reduce_pi(42,n,plan,list(reversed(results)))["hits"]==expected
            with pytest.raises(ContractError):
                reduce_pi(42,n,plan,results+results[:1])
            with pytest.raises(ContractError):
                reduce_pi(42,n,plan,results[:-1])

def test_grid():
    assert grid({"start":-3,"count":9,"target":2})=={"index":2,"score":0}
    assert grid({"start":-3,"count":2,"target":9})=={"index":-2,"score":121}
