"""Pure indexed computations; no submitted code or shell commands."""
import hashlib
import struct
from fractions import Fraction
from typing import Any
from .domain import integer, validate_parameters, ContractError, MAX_U64

RNG_VERSION = "aethergrid-sha256-v1"
DOMAIN = b"aethergrid-sha256-v1\0"

def draw(seed: int, index: int, stream: int) -> int:
    return int.from_bytes(hashlib.sha256(DOMAIN + struct.pack(">QQI", seed,index,stream)).digest()[:8], "big")

def pi(p: dict[str, Any]) -> dict[str, Any]:
    validate_parameters("monte_carlo_pi",p)
    hits = 0
    for i in range(p["start"],p["start"]+p["count"]):
        u,v = draw(p["seed"],i,0),draw(p["seed"],i,1)
        hits += u*u+v*v < 1<<128
    return {"seed":p["seed"],"start":p["start"],"count":p["count"],"hits":hits,"rng":RNG_VERSION}

def grid(p: dict[str, Any]) -> dict[str, int]:
    validate_parameters("grid_search",p)
    i = min(range(p["start"], p["start"]+p["count"]),key=lambda x:((x-p["target"])**2,x))
    return {"index":i,"score":(i-p["target"])**2}

def partition(n: int, size: int) -> list[tuple[int, int]]:
    integer(n,1,10_000_000)
    integer(size,1,10_000_000)
    return [(s,min(n,s+size)) for s in range(0,n,size)]

def reduce_pi(seed: int,n: int,plan: list[tuple[int,int]],results: list[dict[str,Any]]) -> dict[str, Any]:
    integer(seed,0,MAX_U64)
    integer(n,1,10_000_000)
    cursor=0
    for s,e in plan:
        if type(s) is not int or type(e) is not int or s!=cursor or not s<e<=n:
            raise ContractError("invalid partition")
        cursor=e
    if cursor!=n:
        raise ContractError("incomplete partition")
    expected=set(plan)
    seen: set[tuple[int,int]]=set()
    hits=0
    for result in results:
        if set(result)!={"seed","start","count","hits","rng"}:
            raise ContractError("invalid shard result")
        integer(result["seed"],0,MAX_U64)
        s=integer(result["start"],0,n-1)
        count=integer(result["count"],1,n)
        integer(result["hits"],0,count)
        key=(s,s+count)
        if result["seed"]!=seed or result["rng"]!=RNG_VERSION or key not in expected or key in seen:
            raise ContractError("foreign or duplicate shard")
        seen.add(key)
        hits+=result["hits"]
    if seen!=expected:
        raise ContractError("missing shard")
    value=Fraction(4*hits,n)
    return {"count":n,"hits":hits,"numerator":value.numerator,"denominator":value.denominator,
            "decimal":format(float(value),".12f")}

def execute(spec: dict[str, Any]) -> dict[str, Any]:
    return {"monte_carlo_pi":pi,"grid_search":grid}[spec["profile"]["id"]](spec["parameters"])
