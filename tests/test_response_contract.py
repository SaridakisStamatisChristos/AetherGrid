"""Small independent structural checker for locked API response types."""
import hashlib,io,re,uuid
from aethergrid.domain import job
from test_tls_api import live
from test_store import inventory

def check(value,shape,root):
    if "$ref" in shape:return check(value,root["components"]["schemas"][shape["$ref"].split("/")[-1]],root)
    if "anyOf" in shape or "oneOf" in shape:
        valid=0
        for option in shape.get("anyOf",shape.get("oneOf")):
            try:check(value,option,root);valid+=1
            except AssertionError:pass
        assert valid>=1 and ("oneOf" not in shape or valid==1),(value,shape)
        return
    if "const" in shape:assert value==shape["const"]
    if "enum" in shape:assert value in shape["enum"]
    t=shape.get("type")
    if t=="object":
        assert type(value) is dict
        props=shape.get("properties",{})
        assert set(shape.get("required",[]))<=set(value),(value,shape)
        for k,v in value.items():
            if k in props:check(v,props[k],root)
            elif shape.get("additionalProperties") is False:raise AssertionError(k)
            elif type(shape.get("additionalProperties")) is dict:check(v,shape["additionalProperties"],root)
    elif t=="array":
        assert type(value) is list
        for v in value:check(v,shape["items"],root)
    elif t=="integer":assert type(value) is int
    elif t=="number":assert type(value) in (float,int)
    elif t=="boolean":assert type(value) is bool
    elif t=="null":assert value is None
    elif t=="string":
        assert type(value) is str
        if shape.get("pattern"):assert re.fullmatch(shape["pattern"],value)
        if shape.get("format")=="uuid":assert str(uuid.UUID(value))==value

def test_live_response_contract(live):
    factory,admin,store=live;op=factory(admin)
    schema=op.call("/v1/openapi")
    def verify(client,path,template=None,body=None,key=None,status=200):
        value=client.call(path,body,key=key)
        operation=schema["paths"][template or path]["get" if body is None else "post"]
        check(value,operation["responses"][str(status)]["content"]["application/json"]["schema"],schema)
        return value
    for p in ("/healthz","/v1/ready","/v1/metrics","/v1/storage","/v1/jobs","/v1/events","/v1/workers","/v1/profiles","/v1/artifacts","/v1/workflows","/v1/experiments","/v1/storage/gc-plan","/v1/openapi"):verify(op,p)
    pair=verify(op,"/v1/enrollments",body={"ttl_ms":60000})["token"]
    en=verify(factory(pair),"/v1/workers/enroll",body={"inventory":inventory(),"boot":"enroll"},status=201)
    w=factory(en["credential"]);w.boot="contract"
    verify(w,"/v1/workers/me/session/open",body={"boot":w.boot,"inventory":inventory()})
    j=verify(op,"/v1/jobs",body=job(),key="contract")["job"]
    a=verify(w,"/v1/workers/me/claim",body={});p="/v1/attempts/"+a["attempt"]
    verify(w,p+"/start","/v1/attempts/{id}/start",{"generation":1})
    m=verify(w,p+"/uploads/result.json","/v1/attempts/{id}/uploads/{name}",{"generation":1,"base64":"e30="})
    verify(w,p+"/complete","/v1/attempts/{id}/complete",{"generation":1,"manifest":m})
    verify(op,"/v1/jobs/"+j,"/v1/jobs/{id}")
    verify(op,"/v1/jobs/"+j+"/logs","/v1/jobs/{id}/logs")
    verify(op,"/v1/jobs/"+j+"/diagnostics","/v1/jobs/{id}/diagnostics")
    verify(op,"/v1/artifacts")
    verify(op,"/v1/artifacts/"+m["digest"],"/v1/artifacts/{digest}")
    wf=verify(op,"/v1/workflows",body={"nodes":[{"name":"one","spec":job(),"after":[]}]},key="contract-workflow")
    verify(op,"/v1/workflows")
    verify(op,"/v1/workflows/"+wf["id"],"/v1/workflows/{id}")
    verify(op,"/v1/experiments/preview",body={"seed":42,"count":20,"shard_size":10})
    ex=verify(op,"/v1/experiments",body={"seed":42,"count":20,"shard_size":10})
    verify(op,"/v1/experiments/"+ex["manifest"]["id"],"/v1/experiments/{digest}")
    verify(op,"/v1/experiments")
