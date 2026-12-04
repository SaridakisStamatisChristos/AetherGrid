"""Real TLS transport failures and restart reuse, using disposable local fixtures."""
import hashlib,io,json,ssl,socket,subprocess,sys,threading,uuid,time
from pathlib import Path
import pytest
from aethergrid.api import ApiServer,Handler
from aethergrid.client import Client,ApiError
from aethergrid.domain import job,canonical
from aethergrid.hardware import inventory
from aethergrid.store import Store
from aethergrid.tls import create_pki,client_context
from aethergrid.worker import private_write
from test_tls_api import live

def config(op,factory,root,ca):
    root.mkdir()
    caps={"cpu_slots":1,"memory_mib":256,"scratch_mib":64}
    pair=op.call("/v1/enrollments",{"ttl_ms":60000})["token"]
    en=factory(pair).call("/v1/workers/enroll",{"inventory":inventory(root,**caps),"boot":"enroll"})
    p=root/"worker.json"
    private_write(p,canonical({"host":op.host,"port":op.port,"ca":str(ca),"pin":op.pin,"credential":en["credential"],"boot":"enroll","worker":en["worker"],"caps":caps}))
    return p

def test_actual_lost_start_and_complete_replies(live,tmp_path,monkeypatch):
    factory,admin,store=live;op=factory(admin);ca=tmp_path/"pki"/"ca.pem"
    cfg=config(op,factory,tmp_path/"node",ca)
    j=op.call("/v1/jobs",job(),key="lost-real")["job"]
    original=Handler.send_json;lost=set()
    def drop(self,status,payload,cookie=None):
        for suffix in ("/claim","/start","/complete"):
            if (self.path.startswith("/v1/attempts/") or self.path=="/v1/workers/me/claim") and self.path.endswith(suffix) and status==200 and suffix not in lost:
                lost.add(suffix)
                self.close_connection=True
                self.connection.shutdown(socket.SHUT_RDWR)
                return
        return original(self,status,payload,cookie)
    monkeypatch.setattr(Handler,"send_json",drop)
    proc=subprocess.run([sys.executable,"-m","aethergrid.cli","worker","run","--once","--config",str(cfg)],timeout=35)
    assert proc.returncode==0 and lost=={"/claim","/start","/complete"}
    row=op.call("/v1/jobs/"+j)
    assert row["state"]=="SUCCEEDED" and len(row["attempts"])==1
    assert len([e for e in store.events() if e["entity"]==j and e["kind"]=="COMPLETE"])==1
    assert len([e for e in store.events() if e["entity"]==j and e["kind"]=="START"])==1

def test_wrong_san_fails_before_application_request(live,tmp_path):
    factory,admin,store=live;op=factory(admin)
    context=client_context(tmp_path/"pki"/"ca.pem")
    with socket.create_connection((op.host,op.port),timeout=3) as raw:
        with pytest.raises(ssl.SSLCertVerificationError):
            context.wrap_socket(raw,server_hostname="127.0.0.2")

def test_completed_shard_reused_after_coordinator_restart(tmp_path):
    root=tmp_path/"coordinator";pki=tmp_path/"pki";pin=create_pki(pki,"127.0.0.1")
    spec={"seed":19,"count":199,"shard_size":100}
    store=Store(root);server=None;thread=None
    def launch(s):
        server=ApiServer(("127.0.0.1",0),s,pki)
        thread=threading.Thread(target=server.serve_forever);thread.start()
        def factory(t):return Client("127.0.0.1",server.server_port,pki/"ca.pem",pin,t)
        return server,thread,factory
    def close(server,thread,s):
        server.shutdown();server.server_close();thread.join();s.close()
    server,thread,factory=launch(store);admin=server.auth.initialize()
    try:
        op=factory(admin);ex=op.call("/v1/experiments",spec)
        cfg=config(op,factory,tmp_path/"worker é one",pki/"ca.pem")
        assert subprocess.run([sys.executable,"-m","aethergrid.cli","worker","run","--once","--config",str(cfg)],timeout=30).returncode==0
        ex=op.call("/v1/experiments/"+ex["manifest"]["id"])
        accepted=[(k,v) for k,v in ex["jobs"].items() if v["state"]=="SUCCEEDED"]
        assert len(accepted)==1
        label,previous=accepted[0];identity=ex["manifest"]["id"]
    finally:close(server,thread,store)
    store=Store(root);server,thread,factory=launch(store)
    proc=None
    try:
        op=factory(admin);ex=op.call("/v1/experiments",spec)
        assert ex["manifest"]["id"]==identity and ex["jobs"][label]==previous
        cfg=config(op,factory,tmp_path/"worker é two",pki/"ca.pem")
        proc=subprocess.Popen([sys.executable,"-m","aethergrid.cli","worker","run","--config",str(cfg)])
        end=time.monotonic()+30
        while time.monotonic()<end:
            ex=op.call("/v1/experiments/"+identity)
            if ex["state"] in ("SUCCEEDED","FAILED","CANCELED"):break
            time.sleep(.1)
        assert ex["state"]=="SUCCEEDED" and ex["jobs"][label]==previous
        assert len(store.get(previous["id"])["attempts"])==1
    finally:
        if proc and proc.poll() is None:proc.terminate();proc.wait(timeout=10)
        close(server,thread,store)
