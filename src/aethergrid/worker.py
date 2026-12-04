"""Single-job pull worker for explicitly enrolled, approved CPU workloads."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import uuid
from .local_lock import LocalLock
from .client import Client,ApiError
from .domain import validate_job,canonical,identifier,name,sha,integer
from .hardware import inventory
from .runner import launch,Guard
from .profiles import installed_profiles

from .private_files import write_private as private_write,require_private

def run_worker(config_path,*,once=False,stop=None):
    config_path=Path(config_path).resolve()
    with LocalLock(config_path.parent/"worker.lock"):
        return _run_worker(config_path,once=once,stop=stop)

def _run_worker(config_path,*,once=False,stop=None):
    require_private(config_path)
    cfg=json.loads(config_path.read_bytes())
    root=config_path.parent
    journal=root/"active-attempt.json"
    if journal.exists():
        from .journal import recover_confirmed
        if not recover_confirmed(journal):
            raise RuntimeError("unreconciled local attempt; confirm termination before manual recovery")
    client=Client(cfg["host"],cfg["port"],cfg["ca"],cfg["pin"],cfg["credential"],timeout=2)
    caps=cfg["caps"]
    def report(): return inventory(root,**caps)
    boot=str(uuid.uuid4())
    client.boot=boot
    client.call("/v1/workers/me/session/open",{"boot":boot,"inventory":report()})
    try:
        return work_loop(client,root,journal,boot,report,once,stop)
    finally:
        if not journal.exists():
            try:client.call("/v1/workers/me/session/close",{})
            except (OSError,ApiError):pass

def work_loop(client,root,journal,boot,report,once,stop):
    def heartbeat(): return client.call("/v1/workers/me/heartbeat",{"boot":boot,"inventory":report()})
    def stopping(): return stop is not None and stop.is_set()
    while not stopping():
        try:
            heartbeat()
            asked=time.monotonic()
            for n in range(3):
                try:
                    grant=client.call("/v1/workers/me/claim",{})
                    break
                except OSError:
                    if n==2:raise
                    time.sleep(.05)
        except (OSError,ApiError) as exc:
            if once or isinstance(exc,ApiError) and exc.status in (401,403,409): raise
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
        def acknowledged(operation,until):
            # Retry only mutations with idempotent semantics and only within the local lease.
            for attempt in range(3):
                if time.monotonic()>=until:raise TimeoutError("acknowledgment deadline")
                try:return operation()
                except OSError:
                    if attempt==2:raise
                except ApiError as exc:
                    if exc.status!=503 or attempt==2:raise
                time.sleep(.05)
        profile_key=spec["profile"]["id"]+":"+spec["profile"]["version"]
        if grant.get("profile_fingerprint")!=installed_profiles(root).get(profile_key):
            call("fail",reason="PROFILE_MISMATCH",transient=False)
            if once:return False
            continue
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
            reply=acknowledged(lambda:call("start"),deadline)
            deadline=min(deadline,start_sent+spec["timeout_ms"]/1000,start_sent+reply["lease_ms"]/1000)
            if deadline<=time.monotonic(): continue
            # Inputs are bound by the accepted dependency receipts, never by paths/URLs.
            inputs=grant["resolved_inputs"]
            expected={item["name"]:item for item in spec["inputs"]}
            if len(inputs)!=len(expected) or {item["name"] for item in inputs}!=set(expected):
                call("fail",reason="INPUT_CONTRACT",transient=False);continue
            if sum(item["size"] for item in inputs)>spec["resources"]["scratch_mib"]*1024**2:
                call("fail",reason="INPUT_CONTRACT",transient=False);continue
            try:
                for item in inputs:
                    logical=name(item["name"]);h=sha(item["digest"]);size=integer(item["size"],0,1048576)
                    declared=expected[logical]
                    if "digest" in declared and (h!=declared["digest"] or size!=declared["size"]):raise ValueError("input mismatch")
                    if stopping() or time.monotonic()>=deadline:raise TimeoutError("input deadline")
                    with (cwd/logical).open("xb") as target:
                        if client.download(h,target,attempt=a,generation=g)!=size:raise ValueError("input size")
            except (OSError,ValueError,ApiError):
                try:call("fail",reason="IO_TEMPORARY",transient=True)
                except (OSError,ApiError):pass
                if once:return False
                continue
            if time.monotonic()>=deadline or stopping():continue
            private_write(journal,canonical({"attempt":a,"generation":g,"boot":boot}))
            child=None; guard=None; canceled=False; completed=False
            try:
                child=launch([sys.executable,"-I","-m","aethergrid.child",str(os.getpid())],cwd)
                guard=Guard(child,deadline,cwd,spec["resources"])
                from .journal import record_child
                record_child(journal,child.pid,a,g,boot)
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
                        except (OSError,ApiError) as exc:
                            # Explicit fencing/revocation ends execution immediately.
                            if isinstance(exc,ApiError) and exc.status in (401,403,409):break
                        next_renew=time.monotonic()+.5
                    time.sleep(.03)
                code=child.poll()
                # Transfer cleanup ownership before closing handles. If close fails,
                # leave the journal intact; never attempt a second close on stale handles.
                closing=guard
                native=child.native
                guard=None; child=None
                closing.close()
                guard_reason=closing.reason
                # Persist proof of confirmed local termination before removing
                # the journal; a crash between these two operations is recoverable.
                from .journal import mark_terminated
                mark_terminated(journal)
                journal.unlink()
                log=cwd/"attempt.log"
                if time.monotonic()<deadline:
                    python_log=log.read_bytes()[:4096] if log.is_file() and not log.is_symlink() and log.stat().st_size<=8192 else b""
                    data=python_log+bytes(native.data)
                    text=data.decode("utf-8",errors="replace").replace(client.credential,"[redacted]")
                    text=text.encode("utf-8")[:8192].decode("utf-8",errors="ignore")
                    try:call("log",text=text)
                    except (OSError,ApiError):pass
                if canceled:
                    call("canceled")
                elif code==0 and not guard_reason and not stopping() and time.monotonic()<deadline:
                    logical=spec["outputs"][0]["name"]
                    out=cwd/logical
                    if out.is_symlink() or not out.is_file() or out.stat().st_size>spec["outputs"][0]["max_bytes"]:
                        call("fail",reason="OUTPUT_CONTRACT",transient=False)
                    else:
                        with out.open("rb") as source:
                            h=hashlib.file_digest(source,"sha256").hexdigest()
                            def upload():
                                source.seek(0)
                                return client.upload(endpoint+"/uploads/"+logical,source,g,h,out.stat().st_size)
                            m=acknowledged(upload,deadline)
                        acknowledged(lambda:call("complete",manifest=m),deadline)
                        completed=True
                elif stopping():
                    call("fail",reason="WORKER_STOPPED",transient=True)
                else:
                    call("fail",reason=guard_reason or "CHILD_FAILED",transient=False)
            except (OSError,ApiError) as exc:
                if once or isinstance(exc,ApiError) and exc.status in (401,403,409): raise
            finally:
                if guard is not None:
                    guard.close()
                elif child is not None:
                    child.finish()
                if journal.exists() and child is not None:
                    journal.unlink()
        if once: return completed
    return False
