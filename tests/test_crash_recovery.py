"""Real coordinator process termination and explicit graceful worker stop."""
import io,json,hashlib,subprocess,sys,threading,time
from pathlib import Path
import psutil
from aethergrid.store import Store
from aethergrid.auth import Auth
from aethergrid.tls import create_pki
from aethergrid.client import Client,ApiError
from aethergrid.domain import job
from aethergrid.worker import run_worker
from test_tls_api import live
from test_release_faults import config
from test_store import inventory
import pytest

def test_killed_coordinator_preserves_only_committed_result(tmp_path):
    root=tmp_path/"data";pki=tmp_path/"pki";pin=create_pki(pki,"127.0.0.1")
    s=Store(root);admin=Auth(s).initialize();s.close()
    code="import sys,os,json,psutil; from aethergrid.store import Store; from aethergrid.api import ApiServer; s=Store(sys.argv[1]); api=ApiServer(('127.0.0.1',0),s,sys.argv[2]); print(json.dumps({'pid':os.getpid(),'created':psutil.Process().create_time(),'port':api.server_port}),flush=True); api.serve_forever()"
    proc=subprocess.Popen([sys.executable,"-I","-c",code,str(root),str(pki)],stdout=subprocess.PIPE,text=True)
    identity=None
    try:
        # Bounded read avoids an unbounded test if child startup fails.
        import queue
        q=queue.Queue();reader=threading.Thread(target=lambda:q.put(proc.stdout.readline()),daemon=True);reader.start()
        record=json.loads(q.get(timeout=15));identity=psutil.Process(record["pid"])
        assert identity.create_time()==record["created"]
        op=Client("127.0.0.1",record["port"],pki/"ca.pem",pin,admin)
        pair=op.call("/v1/enrollments",{"ttl_ms":60000})["token"]
        inv=inventory()
        en=Client(op.host,op.port,pki/"ca.pem",pin,pair).call("/v1/workers/enroll",{"inventory":inv,"boot":"enroll"})
        w=Client(op.host,op.port,pki/"ca.pem",pin,en["credential"]);w.boot="worker"
        w.call("/v1/workers/me/session/open",{"boot":w.boot,"inventory":inv})
        first=op.call("/v1/jobs",job(),key="accepted")["job"]
        a=w.call("/v1/workers/me/claim",{});p="/v1/attempts/"+a["attempt"]
        w.call(p+"/start",{"generation":1});m=w.call(p+"/uploads/result.json",{"generation":1,"base64":"e30="})
        accepted=w.call(p+"/complete",{"generation":1,"manifest":m})
        second=op.call("/v1/jobs",job(),key="staged")["job"]
        b=w.call("/v1/workers/me/claim",{});p="/v1/attempts/"+b["attempt"]
        w.call(p+"/start",{"generation":1});staged=w.call(p+"/uploads/result.json",{"generation":1,"base64":"W10="})
        identity.kill();identity.wait(timeout=10)
        proc.wait(timeout=10)
    finally:
        if identity and identity.is_running():
            try:identity.kill();identity.wait(timeout=5)
            except psutil.NoSuchProcess:pass
        if proc.poll() is None:proc.kill();proc.wait(timeout=5)
        if proc.stdout:proc.stdout.close()
    s=Store(root)
    try:
        assert s.get(first)["receipt"]==accepted
        assert s.get(second)["receipt"] is None and s.get(second)["state"]=="RETRY_WAIT"
        assert s.list_workers()[0]["status"]=="QUARANTINED"
        from aethergrid.domain import Conflict
        with pytest.raises(Conflict):s.complete(en["worker"],b["attempt"],1,staged)
        assert s.scrub()["ready"]
    finally:s.close()

def test_graceful_stop_releases_owned_attempt(live,tmp_path):
    factory,admin,store=live;op=factory(admin)
    cfg=config(op,factory,tmp_path/"graceful",tmp_path/"pki"/"ca.pem")
    j=op.call("/v1/jobs",job(parameters={"seed":42,"start":0,"count":10000000}),key="graceful")["job"]
    stop=threading.Event();errors=[]
    def run():
        try:run_worker(cfg,stop=stop)
        except Exception as exc:errors.append(type(exc).__name__)
    thread=threading.Thread(target=run);thread.start()
    journal=cfg.parent/"active-attempt.json"
    try:
        end=time.monotonic()+15
        record={}
        while time.monotonic()<end:
            try:record=json.loads(journal.read_bytes())
            except (FileNotFoundError,json.JSONDecodeError):pass
            if record.get("created") is not None:break
            time.sleep(.03)
        assert record.get("created") is not None
        child=psutil.Process(record["pid"]);birth=record["created"]
        stop.set();thread.join(timeout=10)
        assert not thread.is_alive() and not errors
        assert not journal.exists()
        row=op.call("/v1/jobs/"+j)
        assert row["state"]=="RETRY_WAIT" and row["reason"]=="WORKER_STOPPED"
        assert store.list_workers()[0]["boot"]=="idle"
        try:alive=child.is_running() and child.create_time()==birth and child.status()!=psutil.STATUS_ZOMBIE
        except psutil.NoSuchProcess:alive=False
        assert not alive
    finally:
        stop.set();thread.join(timeout=10)
