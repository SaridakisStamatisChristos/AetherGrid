"""Canonical experiment plan and stable logical shard identities."""
from .domain import canonical,digest,integer,fields,job,ContractError
from .science import partition,RNG_VERSION

def plan_pi(spec):
    fields(spec,("seed","count","shard_size"))
    integer(spec["seed"],0,2**64-1)
    n=integer(spec["count"],1,10_000_000)
    size=integer(spec["shard_size"],1,10_000_000)
    if (n+size-1)//size>64:raise ContractError("maximum 64 shards per experiment")
    identity=digest({"schema":1,"kind":"pi","spec":spec,"rng":RNG_VERSION})
    plan=partition(n,size)
    shards=[{"name":"s-"+digest({"experiment":identity,"range":[a,b]})[:40],"start":a,"end":b} for a,b in plan]
    nodes=[{"name":s["name"],"spec":job(parameters={"seed":spec["seed"],"start":s["start"],"count":s["end"]-s["start"]}),"after":[]} for s in shards]
    # The validated job uses UUID references. The workflow API binds these local
    # names to durable UUIDs in the same transaction that inserts the DAG.
    import uuid
    deps=[str(uuid.uuid4()) for _ in shards]
    reducer=job("pi_reduce",spec,dependencies=deps,inputs=[{"name":f"shard-{i}.json","job":dep,"output":"result.json"} for i,dep in enumerate(deps)])
    reducer["dependencies"]=[]
    reducer["inputs"]=[{"name":f"shard-{i}.json","node":s["name"],"output":"result.json"} for i,s in enumerate(shards)]
    nodes.append({"name":"reduce","spec":reducer,"after":[s["name"] for s in shards]})
    manifest={"schema":1,"id":identity,"spec":spec,"rng":RNG_VERSION,"shards":shards,"reducer":"pi_reduce:1"}
    canonical(manifest)
    return manifest,nodes
