"""Verified HTTPS client. Credentials are sent only after CA, SAN and pin validation."""
import http.client
import json
import ipaddress
from .tls import client_context,check_peer

class ApiError(RuntimeError):
    def __init__(self,status,code):
        super().__init__(f"HTTP {status}: {code}")
        self.status=status

class Client:
    def __init__(self,host,port,ca,pin,credential,timeout=2):
        ipaddress.IPv4Address(host)
        self.host=host
        self.port=port
        self.context=client_context(ca)
        self.pin=pin
        self.credential=credential
        self.timeout=timeout
        self.boot=None

    def call(self,path,body=None,*,key=None):
        if not path.startswith("/v1/") and path!="/healthz":
            raise ValueError("unsupported path")
        conn=http.client.HTTPSConnection(self.host,self.port,timeout=self.timeout,context=self.context)
        try:
            conn.connect()
            check_peer(conn.sock,self.pin)
            headers={"Authorization":"Bearer "+self.credential}
            if self.boot is not None:headers["X-Worker-Boot"]=self.boot
            if key is not None: headers["Idempotency-Key"]=key
            if body is not None: headers["Content-Type"]="application/json"
            conn.request("GET" if body is None else "POST",path,body=None if body is None else json.dumps(body,allow_nan=False),headers=headers)
            response=conn.getresponse()
            raw=response.read(4_000_001)
            if len(raw)>4_000_000: raise ValueError("response limit")
            data=json.loads(raw)
            if response.status>=400:
                raise ApiError(response.status,data.get("code","ERROR"))
            return data
        finally:
            conn.close()

    def upload(self,path,source,generation,digest,size):
        from .domain import sha,integer
        sha(digest);integer(size,0,1048576)
        if path!="/v1/inputs":
            integer(generation,1,2**31-1)
            if not path.startswith("/v1/attempts/") or self.boot is None:raise ValueError("worker session required")
        conn=http.client.HTTPSConnection(self.host,self.port,timeout=self.timeout,context=self.context)
        try:
            conn.connect();check_peer(conn.sock,self.pin)
            headers={"Authorization":"Bearer "+self.credential,"Content-Type":"application/octet-stream","Content-Length":str(size),"X-Content-SHA256":digest}
            if path!="/v1/inputs":headers.update({"X-Worker-Boot":self.boot,"X-Attempt-Generation":str(generation)})
            conn.request("POST",path,body=source,headers=headers)
            response=conn.getresponse();raw=response.read(65537)
            if len(raw)>65536:raise ValueError("response limit")
            data=json.loads(raw)
            if response.status>=400:raise ApiError(response.status,data.get("code","ERROR"))
            return data
        finally:conn.close()

    def download(self,digest,sink,*,attempt=None,generation=None):
        """Stream a bounded result and independently validate the complete payload."""
        import hashlib
        from .domain import sha,ContractError
        sha(digest)
        conn=http.client.HTTPSConnection(self.host,self.port,timeout=self.timeout,context=self.context)
        try:
            conn.connect();check_peer(conn.sock,self.pin)
            headers={"Authorization":"Bearer "+self.credential}
            target="/v1/artifacts/"+digest+"/raw"
            if attempt is not None:
                from .domain import identifier,integer
                identifier(attempt);integer(generation,1,2**31-1)
                if self.boot is None:raise ValueError("worker session required")
                target="/v1/attempts/"+attempt+"/inputs/"+digest
                headers.update({"X-Worker-Boot":self.boot,"X-Attempt-Generation":str(generation)})
            conn.request("GET",target,headers=headers)
            response=conn.getresponse()
            if response.status>=400:
                raw=response.read(65536)
                raise ApiError(response.status,json.loads(raw).get("code","ERROR"))
            size=response.getheader("Content-Length","")
            if not size.isdigit() or int(size)>1048576 or response.getheader("X-Content-SHA256")!=digest:
                raise ContractError("invalid download metadata")
            remaining=int(size);h=hashlib.sha256()
            while remaining:
                chunk=response.read(min(65536,remaining))
                if not chunk:raise ContractError("truncated download")
                sink.write(chunk);h.update(chunk);remaining-=len(chunk)
            if h.hexdigest()!=digest:raise ContractError("download digest mismatch")
            return int(size)
        finally:conn.close()
