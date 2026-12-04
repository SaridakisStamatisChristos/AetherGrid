"""Single-job pull worker for explicitly enrolled, approved CPU workloads."""
import base64
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from .client import Client,ApiError
from .domain import validate_job,canonical,identifier
from .hardware import inventory
from .runner import launch,Guard

def private_write(path,data):
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())

def run_worker(config_path,*,once=False,stop=None):
    config_path=Path(config_path).resolve()
    cfg=json.loads(config_path.read_bytes())
    root=config_path.parent
    journal=root/"active-attempt.json"
    if journal.exists(): raise RuntimeError("unreconciled local attempt; confirm termination before manual recovery")
    if os.name!="nt" and config_path.stat().st_mode & 0o077:
        raise RuntimeError("worker config permissions must be private")
    client=Client(cfg["host"],cfg["port"],cfg["ca"],cfg["pin"],cfg["credential"],timeout=2)
    caps=cfg["caps"]
    def report(): return inventory(root,**caps)
    def heartbeat(): return client.call("/v1/workers/me/heartbeat",{"boot":cfg["boot"],"inventory":report()})
    def stopping(): return stop is not None and stop.is_set()
    while not stopping():
        try:
            heartbeat()
            asked=time.monotonic()
            grant=client.call("/v1/workers/me/claim",{})
        except (OSError,ApiError):
            if once: raise
            time.sleep(.5)
            continue
        if grant is None:
            if once: return False
            time.sleep(.3); continue
        a=identifier(grant["attempt"])
        g=grant["generation"]
        spec=validate_job(grant["spec"])
        endpoint="/v1/attempts/"+a
        def call(action,**extra): return client.call(endpoint+"/"+action,{"generation":g,**extra})
        current=report()
        if any(spec["resources"][k]>current["available"][k] for k in spec["resources"]):
            call("fail",reason="LOCAL_ADMISSION",transient=True)
            if once: return False
            continue
        deadline=asked+grant["lease_ms"]/1000
        if deadline<=time.monotonic(): continue
        with tempfile.TemporaryDirectory(prefix="attempt-",dir=root) as scratch:
            cwd=Path(scratch)
            private_write(cwd/"spec.json",canonical(spec))
            start_sent=time.monotonic()
            call("start")
            deadline=min(deadline,start_sent+spec["timeout_ms"]/1000)
            if deadline<=time.monotonic(): continue
            private_write(journal,canonical({"attempt":a,"generation":g,"boot":cfg["boot"]}))
            child=None; guard=None; canceled=False; completed=False
            try:
                child=launch([sys.executable,"-I","-m","aethergrid.child",str(os.getpid())],cwd)
                guard=Guard(child,deadline,cwd,spec["resources"])
                next_renew=time.monotonic()+min(1.0,grant["lease_ms"]/3000)
                while child.poll() is None and not guard.reason and not stopping():
                    if time.monotonic()>=next_renew:
                        sent=time.monotonic()
                        try:
                            reply=call("renew")
                            if reply["cancel"]:
                                canceled=True; break
                            if not guard.extend(sent+reply["lease_ms"]/1000): break
                            deadline=sent+reply["lease_ms"]/1000
                            heartbeat()
                        except (OSError,ApiError):
                            # Independent watchdog remains authoritative during network failure.
                            pass
                        next_renew=time.monotonic()+.5
                    time.sleep(.03)
                code=child.poll()
                guard.close()
                guard=None; child=None
                # Only clear the journal after local termination is confirmed.
                journal.unlink()
                if canceled:
                    call("canceled")
                elif code==0 and not stopping() and time.monotonic()<deadline:
                    logical=spec["outputs"][0]["name"]
                    out=cwd/logical
                    if out.is_symlink() or not out.is_file() or out.stat().st_size>spec["outputs"][0]["max_bytes"]:
                        call("fail",reason="OUTPUT_CONTRACT",transient=False)
                    else:
                        m=call("uploads/"+logical,base64=base64.b64encode(out.read_bytes()).decode())
                        call("complete",manifest=m)
                        completed=True
                elif not stopping():
                    call("fail",reason="CHILD_FAILED",transient=False)
            except (OSError,ApiError):
                if once: raise
            finally:
                if guard is not None:
                    guard.close()
                elif child is not None:
                    child.finish()
                if journal.exists() and child is not None:
                    journal.unlink()
        if once: return completed
    return False
