"""Typed core manifest boundary shared by coordinator and client."""
from typing import TypedDict
from .domain import ContractError,integer,sha,name

class Blob(TypedDict):
    digest:str
    size:int

class Output(Blob):
    name:str

def blob(digest:object,size:object)->Blob:
    if not isinstance(digest,str) or type(size) is not int:
        raise ContractError("invalid blob metadata")
    sha(digest);integer(size,0,1048576)
    return {"digest":digest,"size":size}

def output(value:object)->Output:
    if not isinstance(value,dict) or set(value)!={"name","digest","size"}:
        raise ContractError("invalid output manifest")
    raw=blob(value["digest"],value["size"])
    logical=value["name"]
    if not isinstance(logical,str):raise ContractError("invalid output name")
    name(logical)
    return {"name":logical,"digest":raw["digest"],"size":raw["size"]}
