"""Strict version-one immutable job contracts."""
from __future__ import annotations
import hashlib
import json
import re
import uuid
from typing import Any

class ContractError(ValueError):
    pass

class Conflict(RuntimeError):
    pass

MAX_JSON = 65536
MAX_U64 = (1 << 64) - 1
PROFILE_OUTPUT = {"monte_carlo_pi": "result.json", "grid_search": "result.json", "render_frames": "frames.zip", "file_transform":"result.bin", "pi_reduce":"result.json","adapter_fixture":"result.bin","render_assemble":"result.mp4"}
RESOURCES = ("cpu_slots", "memory_mib", "scratch_mib")
DIGEST = re.compile(r"[0-9a-f]{64}")
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}")
DEVICES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1,10)), *(f"LPT{i}" for i in range(1,10))}

def canonical(value: Any, *, max_bytes: int=MAX_JSON) -> bytes:
    try:
        raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")
    except (ValueError, TypeError, RecursionError) as exc:
        raise ContractError("invalid JSON") from exc
    if len(raw) > max_bytes:
        raise ContractError("JSON too large")
    return raw

def digest(value: Any, *, max_bytes: int=MAX_JSON) -> str:
    return hashlib.sha256(canonical(value,max_bytes=max_bytes)).hexdigest()

def integer(value: Any, low: int, high: int) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ContractError(f"expected integer {low}..{high}")
    return value

def fields(value: Any, names: tuple[str, ...]) -> dict[str, Any]:
    if type(value) is not dict or set(value) != set(names):
        raise ContractError("missing or unexpected fields")
    return value

def name(value: Any) -> str:
    if not isinstance(value, str) or not NAME.fullmatch(value) or value.endswith(".") or value.split(".")[0].upper() in DEVICES:
        raise ContractError("invalid logical name")
    return value

def sha(value: Any) -> str:
    if not isinstance(value, str) or not DIGEST.fullmatch(value):
        raise ContractError("invalid digest")
    return value

def identifier(value: Any) -> str:
    try:
        if str(uuid.UUID(value)) != value:
            raise ValueError()
    except (ValueError, TypeError, AttributeError) as exc:
        raise ContractError("invalid UUID") from exc
    return value

def strings(value, allowed=None, *, maximum=64):
    if type(value) is not list or len(value) > maximum:
        raise ContractError("invalid list")
    for item in value:
        name(item)
        if allowed is not None and item not in allowed:
            raise ContractError("unsupported requirement")
    if len(set(value)) != len(value):
        raise ContractError("duplicate list item")
    return value

def resources(value, *, capacity=False):
    fields(value, RESOURCES)
    for k in RESOURCES:
        integer(value[k], 0 if capacity else 1, 2**31-1)
    return dict(value)

def validate_parameters(profile: str, p: Any) -> dict[str, Any]:
    if profile == "monte_carlo_pi":
        fields(p, ("seed", "start", "count"))
        integer(p["seed"], 0, MAX_U64)
        integer(p["start"], 0, MAX_U64)
        integer(p["count"], 1, 10_000_000)
        if p["start"] + p["count"] > MAX_U64 + 1:
            raise ContractError("index overflow")
    elif profile == "grid_search":
        fields(p, ("start", "count", "target"))
        integer(p["start"], -10**9, 10**9)
        integer(p["count"], 1, 10_000_000)
        integer(p["target"], -10**9, 10**9)
    elif profile == "render_frames":
        fields(p, ("seed","start","count"))
        integer(p["seed"],0,MAX_U64)
        integer(p["start"],0,119)
        integer(p["count"],1,12)
        if p["start"]+p["count"]>120:
            raise ContractError("frame range outside scene")
    elif profile=="render_assemble":
        fields(p,("seed","chunks"))
        integer(p["seed"],0,MAX_U64)
        integer(p["chunks"],10,120)
    elif profile=="adapter_fixture":
        fields(p,("operation",))
        if p["operation"]!="xor_a5":raise ContractError("unapproved fixture operation")
    elif profile=="file_transform":
        fields(p,("operation",))
        if p["operation"] not in ("ascii_upper","reverse"):raise ContractError("unapproved transform")
    elif profile=="pi_reduce":
        fields(p,("seed","count","shard_size"))
        integer(p["seed"],0,MAX_U64)
        integer(p["count"],1,10_000_000)
        integer(p["shard_size"],1,10_000_000)
        if (p["count"]+p["shard_size"]-1)//p["shard_size"]>64:raise ContractError("too many reducer inputs")
    else:
        raise ContractError("unapproved profile")
    return p

def validate_job(value: Any) -> dict[str, Any]:
    canonical(value)
    fields(value, ("schema_version","name","profile","parameters","resources","requirements","inputs","outputs","priority","timeout_ms","max_attempts","retry_policy","dependencies"))
    integer(value["schema_version"], 1, 1)
    name(value["name"])
    p = fields(value["profile"], ("id","version"))
    if p["version"] != "1" or not isinstance(p["id"], str) or p["id"] not in PROFILE_OUTPUT:
        raise ContractError("unapproved profile version")
    validate_parameters(p["id"], value["parameters"])
    resources(value["resources"])
    req = fields(value["requirements"], ("os","arch","tags"))
    strings(req["os"], {"windows","linux"})
    strings(req["arch"], {"x86_64","aarch64","x86"})
    strings(req["tags"])
    deps = value["dependencies"]
    if type(deps) is not list or len(deps) > 256:
        raise ContractError("invalid dependencies")
    for dep in deps:
        identifier(dep)
    if len(set(deps)) != len(deps):
        raise ContractError("duplicate dependency")
    inputs=value["inputs"]
    if type(inputs) is not list or len(inputs)>(120 if p["id"]=="render_assemble" else 64):raise ContractError("invalid input list")
    names=[]
    for item in inputs:
        if type(item) is not dict:raise ContractError("invalid input")
        names.append(name(item.get("name")))
        if set(item)=={"name","digest","size"}:
            sha(item["digest"]);integer(item["size"],0,1048576)
        elif set(item)=={"name","job","output"}:
            identifier(item["job"]);name(item["output"])
            if item["job"] not in value["dependencies"]:raise ContractError("input requires dependency")
        else:raise ContractError("invalid input reference")
    if len(set(n.lower() for n in names))!=len(names):raise ContractError("duplicate input name")
    if p["id"] in ("file_transform","adapter_fixture"):
        if names!=["input.bin"]:raise ContractError("transform requires input.bin")
    elif p["id"]=="render_assemble":
        if names!=[f"chunk-{i}.zip" for i in range(value["parameters"]["chunks"])]:raise ContractError("assembler requires ordered frame chunks")
    elif p["id"]=="pi_reduce":
        n=(value["parameters"]["count"]+value["parameters"]["shard_size"]-1)//value["parameters"]["shard_size"]
        if names!=[f"shard-{i}.json" for i in range(n)]:raise ContractError("reducer requires ordered shards")
    elif inputs:raise ContractError("profile accepts no inputs")
    out = value["outputs"]
    if type(out) is not list or len(out) != 1:
        raise ContractError("exactly one declared output required")
    fields(out[0], ("name","max_bytes"))
    if name(out[0]["name"]) != PROFILE_OUTPUT[p["id"]]:
        raise ContractError("incorrect output contract")
    integer(out[0]["max_bytes"], 256, 1_048_576)
    integer(value["priority"], -100, 100)
    integer(value["timeout_ms"], 100, 86_400_000)
    integer(value["max_attempts"], 1, 10)
    if value["retry_policy"] not in ("pure","none"):
        raise ContractError("invalid retry policy")
    return json.loads(canonical(value))

def job(profile: str="monte_carlo_pi", parameters: dict[str, Any] | None=None, **changes: Any) -> dict[str, Any]:
    if not isinstance(profile,str) or profile not in PROFILE_OUTPUT:raise ContractError("unapproved profile")
    base: dict[str, Any] = dict(schema_version=1, name=profile, profile={"id":profile,"version":"1"},
        parameters=parameters if parameters is not None else {"seed":42,"start":0,"count":100},
        resources={"cpu_slots":1,"memory_mib":128,"scratch_mib":64},
        requirements={"os":[],"arch":[],"tags":[]}, inputs=[],
        outputs=[{"name":PROFILE_OUTPUT[profile],"max_bytes":1048576 if profile in ("file_transform","render_frames","adapter_fixture","render_assemble") else 4096}], priority=0,
        timeout_ms=60000,max_attempts=3,retry_policy="pure",dependencies=[])
    base.update(changes)
    return validate_job(base)
