"""Bounded TLS JSON development API. No browser sessions or arbitrary execution."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import ipaddress
import json
import re
import ssl
import sqlite3
import threading
import uuid
from urllib.parse import urlsplit,parse_qs
from .auth import Auth,Unauthorized,Forbidden
from .domain import ContractError,Conflict,canonical,fields
from .tls import server_context
from .sessions import Sessions,COOKIE
from pathlib import Path
import time
from collections import OrderedDict

MAX_BODY=1_500_000

class ApiServer(ThreadingHTTPServer):
    daemon_threads=False
    request_queue_size=16
    def __init__(self,address,store,pki,*,listen_lan=False):
        ip=ipaddress.ip_address(address[0])
        if ip.version!=4 or (not ip.is_loopback and (not listen_lan or not any(ip in ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")))):
            raise ValueError("explicit private IPv4 LAN bind required")
        self.store=store
        self.auth=Auth(store)
        self.sessions=Sessions()
        self.context=server_context(pki)
        self.slots=threading.BoundedSemaphore(16)
        self.rate_lock=threading.Lock()
        self.auth_rates=OrderedDict()
        super().__init__(address,Handler)
        self.host_header=f"{address[0]}:{self.server_port}"

    def get_request(self):
        sock,addr=super().get_request()
        sock.settimeout(3)
        return sock,addr

    def process_request(self,request,client_address):
        if not self.slots.acquire(blocking=False):
            request.close()
            return
        try:
            super().process_request(request,client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self,request,client_address):
        try:
            try:
                request=self.context.wrap_socket(request,server_side=True)
            except (OSError,ssl.SSLError):
                request.close()
                return
            super().process_request_thread(request,client_address)
        finally:
            self.slots.release()

    def allow_auth(self,ip):
        # Bound unauthenticated login/pairing attempts per source with a monotonic window.
        now=int(time.monotonic()//60)
        with self.rate_lock:
            key=(ip,now)
            if key not in self.auth_rates and len(self.auth_rates)>=1024:self.auth_rates.popitem(last=False)
            count=self.auth_rates.get(key,0)
            if count>=30:return False
            self.auth_rates[key]=count+1
            self.auth_rates.move_to_end(key)
            return True

    def handle_error(self,request,client_address):
        # Never dump authorization headers or attacker-controlled request data.
        pass

class BoundedBody:
    """Absolute per-transfer time budget; read1 avoids indefinite buffered reads."""
    def __init__(self,handler,seconds=15):
        self.handler=handler
        self.deadline=time.monotonic()+seconds
    def read(self,n):
        remain=self.deadline-time.monotonic()
        if remain<=0:raise TimeoutError("transfer deadline")
        self.handler.connection.settimeout(min(3,remain))
        return self.handler.rfile.read1(n)

class Handler(BaseHTTPRequestHandler):
    server_version="AetherGrid"
    sys_version=""
    def log_message(self,*args): pass
    def send_json(self,status,payload,cookie=None):
        raw=json.dumps(payload,allow_nan=False,separators=(",",":")).encode()
        self.send_response(status)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store")
        if cookie:self.send_header("Set-Cookie",cookie)
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Connection","close")
        self.end_headers()
        self.wfile.write(raw)
        self.close_connection=True

    def send_blob(self,blob,h,size):
        self.send_response(200)
        for k,v in (("Content-Type","application/octet-stream"),("Content-Length",str(size)),("X-Content-SHA256",h),("Cache-Control","no-store"),("X-Content-Type-Options","nosniff"),("Connection","close")):self.send_header(k,v)
        self.end_headers();self.close_connection=True
        with blob.open("rb") as source:
            for chunk in iter(lambda:source.read(65536),b""):self.wfile.write(chunk)

    def transfer_metadata(self):
        if self.headers.get("Transfer-Encoding") or self.headers.get("Content-Type")!="application/octet-stream":raise ContractError("binary transfer required")
        lengths=self.headers.get_all("Content-Length",[]);digests=self.headers.get_all("X-Content-SHA256",[])
        if len(lengths)!=1 or not lengths[0].isdigit() or len(digests)!=1:raise ContractError("invalid transfer metadata")
        size=int(lengths[0])
        if size>1048576:raise OverflowError()
        return digests[0],size

    def bearer(self):
        v=self.headers.get("Authorization","")
        if not v.startswith("Bearer "):
            raise Unauthorized("bearer credential required")
        return v[7:]

    def actor(self,role):
        cookie=self.headers.get("Cookie")
        if cookie:
            if role!="operator" or self.headers.get("Authorization"):raise Forbidden("invalid browser role")
            self.server.sessions.check(cookie,self.headers.get("X-CSRF-Token"),self.command=="POST")
            return "operator"
        return self.server.auth.authenticate(self.bearer(),role)

    def static(self,path):
        files={"/":("index.html","text/html"),"/app.js":("app.js","text/javascript"),"/style.css":("style.css","text/css")}
        filename,content_type=files[path]
        raw=(Path(__file__).parent/"web"/filename).read_bytes()
        self.send_response(200)
        self.send_header("Content-Type",content_type+"; charset=utf-8")
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers();self.wfile.write(raw)

    def body(self):
        if self.headers.get("Transfer-Encoding") or self.headers.get("Content-Type")!="application/json":
            raise ContractError("JSON content length required")
        lengths=self.headers.get_all("Content-Length",[])
        if len(lengths)!=1 or not lengths[0].isdigit():
            raise ContractError("invalid content length")
        n=int(lengths[0])
        if n>MAX_BODY:
            raise OverflowError()
        body=BoundedBody(self);parts=[];remaining=n
        while remaining:
            chunk=body.read(min(65536,remaining))
            if not chunk:break
            parts.append(chunk);remaining-=len(chunk)
        data=b"".join(parts)
        if len(data)!=n:
            raise ContractError("truncated request")
        def unique(pairs):
            obj={}
            for k,v in pairs:
                if k in obj: raise ContractError("duplicate JSON field")
                obj[k]=v
            return obj
        def invalid(value): raise ContractError("nonfinite JSON")
        return json.loads(data,object_pairs_hook=unique,parse_constant=invalid)

    def do_GET(self): self.run_request(False)
    def do_POST(self): self.run_request(True)

    def run_request(self,post):
        try:
            if self.headers.get_all("Host")!=[self.server.host_header]:
                raise Forbidden("invalid host")
            origin=self.headers.get("Origin")
            cookie=self.headers.get("Cookie")
            expected="https://"+self.server.host_header
            if origin is not None and origin!=expected:raise Forbidden("invalid origin")
            if post and cookie and origin!=expected:raise Forbidden("mutation origin required")
            p=urlsplit(self.path)
            if p.scheme or p.netloc or p.fragment:
                raise ContractError("invalid request target")
            path=p.path
            s=self.server.store
            auth=self.server.auth
            if not post and path in ("/","/app.js","/style.css"):
                return self.static(path)
            if post and path=="/v1/session/login":
                if not self.server.allow_auth(self.client_address[0]):
                    return self.send_json(429,{"code":"RATE_LIMIT","message":"RATE_LIMIT","request_id":str(uuid.uuid4()),"details":{}})
                if origin!=expected:raise Forbidden("login origin required")
                body=fields(self.body(),("credential",))
                auth.authenticate(body["credential"],"operator")
                sid,csrf=self.server.sessions.create()
                return self.send_json(200,{"csrf":csrf},COOKIE+"="+sid+"; Secure; HttpOnly; SameSite=Strict; Path=/; Max-Age=3600")
            if path=="/v1/session" and not post:
                _,csrf=self.server.sessions.resolve(cookie)
                return self.send_json(200,{"csrf":csrf})
            if path=="/v1/session/logout" and post:
                self.actor("operator")
                sid,_=self.server.sessions.resolve(cookie)
                self.server.sessions.revoke(sid)
                return self.send_json(200,{"ok":True},COOKIE+"=; Secure; HttpOnly; SameSite=Strict; Path=/; Max-Age=0")
            if not post and path=="/healthz":
                return self.send_json(200,{"alive":True})
            if post and path=="/v1/workers/enroll":
                if not self.server.allow_auth(self.client_address[0]):
                    return self.send_json(429,{"code":"RATE_LIMIT","message":"RATE_LIMIT","request_id":str(uuid.uuid4()),"details":{}})
                if cookie or origin:raise Forbidden("enrollment requires worker client")
                body=fields(self.body(),("inventory","boot"))
                return self.send_json(201,auth.enroll(self.bearer(),body["inventory"],body["boot"]))
            if path.startswith("/v1/workers/me/") or path.startswith("/v1/attempts/"):
                w=self.actor("worker")
                if not post:
                    match=re.fullmatch(r"/v1/attempts/([0-9a-f-]{36})/inputs/([0-9a-f]{64})",path)
                    if not match:raise KeyError(path)
                    boot=self.headers.get("X-Worker-Boot");g=self.headers.get("X-Attempt-Generation","")
                    if not boot or boot=="idle" or not g.isdigit():raise Forbidden("attempt session required")
                    a,h=match.groups();blob,size=s.input_blob(w,a,int(g),h,boot=boot)
                    return self.send_blob(blob,h,size)
                if path=="/v1/workers/me/session/open":
                    body=self.body()
                    fields(body,("boot","inventory"))
                    return self.send_json(200,s.open_session(w,body["boot"],body["inventory"]))
                boot=self.headers.get("X-Worker-Boot")
                if not boot or boot=="idle":raise Forbidden("worker session required")
                raw_match=re.fullmatch(r"/v1/attempts/([0-9a-f-]{36})/uploads/(result\.json|frames\.zip|result\.bin|result\.mp4)",path)
                if raw_match and self.headers.get("Content-Type")=="application/octet-stream":
                    if self.headers.get("Transfer-Encoding"):raise ContractError("chunked upload unsupported")
                    lengths=self.headers.get_all("Content-Length",[])
                    generations=self.headers.get_all("X-Attempt-Generation",[])
                    digests=self.headers.get_all("X-Content-SHA256",[])
                    if len(lengths)!=1 or not lengths[0].isdigit() or len(generations)!=1 or not generations[0].isdigit() or len(digests)!=1:
                        raise ContractError("missing transfer metadata")
                    size=int(lengths[0])
                    if size>1048576:raise OverflowError()
                    a,logical=raw_match.groups()
                    result=s.stage_stream(w,a,int(generations[0]),logical,BoundedBody(self),digests[0],size,boot=boot)
                    return self.send_json(200,result)
                body=self.body()
                if path=="/v1/workers/me/session/close":
                    fields(body,())
                    s.close_session(w,boot)
                    return self.send_json(200,{"ok":True})
                if path=="/v1/workers/me/claim":
                    fields(body,())
                    return self.send_json(200,s.claim(w,boot=boot))
                if path=="/v1/workers/me/heartbeat":
                    fields(body,("inventory","boot"))
                    if body["boot"]!=boot:raise Forbidden("boot mismatch")
                    s.heartbeat(w,boot,body["inventory"])
                    return self.send_json(200,{"ok":True})
                match=re.fullmatch(r"/v1/attempts/([0-9a-f-]{36})/(start|renew|complete|fail|canceled|log|uploads/(?:result\.json|frames\.zip|result\.bin|result\.mp4))",path)
                if not match: raise KeyError(path)
                a,action=match.groups()
                if action=="complete":
                    fields(body,("generation","manifest"))
                    result=s.complete(w,a,body["generation"],body["manifest"],boot=boot)
                elif action=="log":
                    fields(body,("generation","text"))
                    text=body["text"]
                    if type(text) is str:text=text.replace(self.bearer(),"[redacted]")
                    result=s.record_log(w,a,body["generation"],text,boot=boot)
                elif action=="fail":
                    fields(body,("generation","reason","transient"))
                    result=s.fail(w,a,body["generation"],body["reason"],body["transient"],boot=boot)
                elif action.startswith("uploads/"):
                    import base64,binascii
                    fields(body,("generation","base64"))
                    if type(body["base64"]) is not str: raise ContractError("invalid upload")
                    try: data=base64.b64decode(body["base64"],validate=True)
                    except (ValueError,binascii.Error): raise ContractError("invalid upload")
                    result=s.stage(w,a,body["generation"],action.split("/")[1],data,boot=boot)
                else:
                    fields(body,("generation",))
                    result={"start":s.start,"renew":s.renew,"canceled":s.canceled}[action](w,a,body["generation"],boot=boot)
                return self.send_json(200,result if result is not None else {"ok":True})
            self.actor("operator")
            if post and path in ("/v1/inputs","/v1/artifacts"):
                h,size=self.transfer_metadata()
                return self.send_json(201,s.import_blob(BoundedBody(self),h,size))
            if not post:
                if path=="/v1/ready":
                    with s.connection() as c: c.execute("SELECT 1 FROM schema_migrations").fetchone()
                    result=s.scrub()
                    if not result["ready"]:return self.send_json(503,{"code":"INTEGRITY_FAILURE","message":"referenced artifact missing or corrupt","details":result})
                elif path=="/v1/workers": result=s.list_workers()
                elif path=="/v1/experiments": result=s.list_experiments()
                elif path in ("/v1/workflows","/v1/artifacts"):
                    q=parse_qs(p.query,strict_parsing=True)
                    if set(q)-{"after","limit"} or any(len(v)!=1 for v in q.values()):raise ContractError("invalid pagination")
                    limit=int(q.get("limit",["100"])[0])
                    result=s.list_workflows(int(q.get("after",["0"])[0]),limit) if path.endswith("workflows") else s.list_artifacts(q.get("after",[""])[0],limit)
                elif re.fullmatch(r"/v1/workflows/[0-9a-f-]{36}",path):result=s.workflow_status(path.rsplit("/",1)[1])
                elif re.fullmatch(r"/v1/experiments/[0-9a-f]{64}",path):result=s.get_experiment(path.rsplit("/",1)[1])
                elif path=="/v1/storage": result=s.storage_status()
                elif path=="/v1/metrics": result=s.metrics()
                elif path=="/v1/profiles":
                    from .profiles import manifests
                    result=manifests(s.root)
                elif path=="/v1/openapi":
                    result=json.loads((Path(__file__).parent/"openapi.json").read_bytes())
                elif re.fullmatch(r"/v1/jobs/[0-9a-f-]{36}/logs",path):result=s.job_logs(path.split("/")[3])
                elif re.fullmatch(r"/v1/jobs/[0-9a-f-]{36}/diagnostics",path):result=s.job_diagnostics(path.split("/")[3])
                elif path=="/v1/storage/gc-plan": result=s.gc_plan()
                elif re.fullmatch(r"/v1/artifacts/[0-9a-f]{64}/raw",path):
                    from .cas import verify
                    h=path.split("/")[3]
                    with s.connection() as c:
                        row=c.execute("SELECT size FROM refs WHERE digest=? UNION SELECT size FROM imported_blobs WHERE digest=? LIMIT 1",(h,h)).fetchone()
                    if not row:raise KeyError(h)
                    blob=verify(s.root,h,row["size"])
                    self.send_response(200)
                    self.send_header("Content-Type","application/octet-stream")
                    self.send_header("Content-Length",str(row["size"]))
                    self.send_header("X-Content-SHA256",h)
                    self.send_header("Cache-Control","no-store")
                    self.send_header("X-Content-Type-Options","nosniff")
                    self.send_header("Connection","close")
                    self.end_headers();self.close_connection=True
                    with blob.open("rb") as source:
                        for chunk in iter(lambda:source.read(65536),b""):self.wfile.write(chunk)
                    return
                elif re.fullmatch(r"/v1/artifacts/[0-9a-f]{64}",path):
                    import base64
                    from .cas import verify
                    h=path.rsplit("/",1)[1]
                    with s.connection() as c:
                        row=c.execute("SELECT size FROM refs WHERE digest=? UNION SELECT size FROM imported_blobs WHERE digest=? LIMIT 1",(h,h)).fetchone()
                    if not row: raise KeyError(h)
                    blob=verify(s.root,h,row["size"])
                    result={"digest":h,"size":row["size"],"base64":base64.b64encode(blob.read_bytes()).decode()}
                elif path in ("/v1/jobs","/v1/events"):
                    q=parse_qs(p.query,strict_parsing=True)
                    allowed={"after","limit","state","search"} if path.endswith("jobs") else {"after","limit"}
                    if set(q)-allowed or any(len(v)!=1 for v in q.values()): raise ContractError("invalid pagination")
                    after=int(q.get("after",["0"])[0]); limit=int(q.get("limit",["100"])[0])
                    result=s.list_jobs(after,limit,state=q.get("state",[None])[0],search=q.get("search",[None])[0]) if path.endswith("jobs") else s.events(after,limit)
                elif re.fullmatch(r"/v1/jobs/[0-9a-f-]{36}",path): result=s.get(path.rsplit("/",1)[1])
                else: raise KeyError(path)
                return self.send_json(200,result)
            body=self.body()
            if path=="/v1/enrollments":
                fields(body,("ttl_ms",))
                result={"token":auth.pairing(body["ttl_ms"])}
            elif path=="/v1/storage/gc":
                fields(body,("digests","confirmed"))
                result=s.gc_collect(body["digests"],body["confirmed"])
            elif path=="/v1/jobs":
                result={"job":s.submit(body,self.headers.get("Idempotency-Key",""))}
            elif path=="/v1/experiments/preview":
                result=s.preview_experiment(body)
            elif path=="/v1/experiments":
                result=s.submit_experiment(body)
            elif path=="/v1/workflows":
                fields(body,("nodes",))
                key=self.headers.get("Idempotency-Key","")
                if key.startswith("experiment-"):raise ContractError("reserved experiment key")
                result=s.workflow(body["nodes"],key)
            elif path in ("/v1/scheduler/pause","/v1/scheduler/resume"):
                fields(body,())
                s.pause(path.endswith("pause")); result={"ok":True}
            elif re.fullmatch(r"/v1/jobs/[0-9a-f-]{36}/clone",path):
                fields(body,())
                result={"job":s.clone(path.split("/")[3],self.headers.get("Idempotency-Key",""))}
            elif re.fullmatch(r"/v1/jobs/[0-9a-f-]{36}/cancel",path):
                fields(body,())
                result={"state":s.cancel(path.split("/")[3])}
            elif re.fullmatch(r"/v1/workers/[0-9a-f-]{36}/(drain|resume|revoke|quarantine)",path):
                fields(body,())
                result={"status":s.worker_control(path.split("/")[3],path.split("/")[4])}
            elif re.fullmatch(r"/v1/workers/[0-9a-f-]{36}/reconcile",path):
                fields(body,("confirmed",))
                result={"status":s.reconcile(path.split("/")[3],body["confirmed"])}
            else: raise KeyError(path)
            return self.send_json(200,result)
        except Unauthorized: status,code=401,"UNAUTHORIZED"
        except Forbidden: status,code=403,"FORBIDDEN"
        except Conflict: status,code=409,"CONFLICT"
        except KeyError: status,code=404,"NOT_FOUND"
        except OverflowError: status,code=413,"TOO_LARGE"
        except (ValueError,TypeError,RecursionError): status,code=422,"INVALID_CONTRACT"
        except sqlite3.Error as exc:
            status,code=(413,"STORAGE_FULL") if getattr(exc,"sqlite_errorcode",None)==sqlite3.SQLITE_FULL else (503,"UNAVAILABLE")
        except (OSError,TimeoutError): status,code=503,"UNAVAILABLE"
        except Exception: status,code=500,"INTERNAL"
        self.send_json(status,{"code":code,"message":code,"request_id":str(uuid.uuid4()),"details":{}})
