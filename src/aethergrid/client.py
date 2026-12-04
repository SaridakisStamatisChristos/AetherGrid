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
