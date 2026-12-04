"""Conservative local journal reconciliation, never signal an arbitrary PID."""
import json,os,uuid
from pathlib import Path
import psutil
from .domain import canonical,ContractError
from .private_files import write_private,require_private
from .local_lock import LocalLock

def record_child(path,pid,attempt,generation,boot):
    record={"attempt":attempt,"generation":generation,"boot":boot,"pid":pid,"created":None,
            "worker_pid":os.getpid(),"worker_created":psutil.Process(os.getpid()).create_time()}
    try:record["created"]=psutil.Process(pid).create_time()
    except (psutil.NoSuchProcess,psutil.AccessDenied):pass
    _replace(path,record)

def _replace(path,record):
    tmp=path.with_name(".journal-"+uuid.uuid4().hex)
    try:
        write_private(tmp,canonical(record))
        import time
        for attempt_no in range(3):
            try:os.replace(tmp,path);break
            except PermissionError:
                if attempt_no==2:raise
                time.sleep(.05)
    finally:
        if tmp.exists():tmp.unlink()

def inspect(root):
    p=Path(root)/"active-attempt.json"
    if not p.exists():return {"journal":False,"child":"not-recorded"}
    require_private(p)
    record=json.loads(p.read_bytes())
    pid=record.get("pid");birth=record.get("created")
    state="unknown"
    if type(pid) is int and pid>0 and type(birth) in (float,int):
        try:
            proc=psutil.Process(pid)
            state="recorded-child-alive" if proc.create_time()==birth and proc.status()!=psutil.STATUS_ZOMBIE else "recorded-identity-absent"
        except psutil.NoSuchProcess:state="recorded-identity-absent"
        except psutil.AccessDenied:pass
    return {"journal":True,"attempt":record["attempt"],"generation":record["generation"],"child":state,
            "note":"Absence of the recorded child does not prove all descendants terminated."}

def recover(root,confirmed):
    root=Path(root)
    if confirmed is not True:raise ContractError("explicit owned-tree termination confirmation required")
    with LocalLock(root/"worker.lock"):
        info=inspect(root)
        if not info["journal"]:return {"cleared":False,"reason":"no journal"}
        if info["child"]=="recorded-child-alive":raise ContractError("recorded child still alive; stop owned tree first")
        (root/"active-attempt.json").unlink()
        return {"cleared":True,"operator_attested_termination":True,"attempt":info["attempt"]}

def mark_terminated(path):
    """Call only after successful owned-tree termination and native pipe drain."""
    require_private(path)
    record=json.loads(path.read_bytes())
    record["termination_confirmed"]=True
    _replace(path,record)

def recover_confirmed(path):
    """Caller holds worker lock. Only durable positive proof permits auto-clear."""
    require_private(path)
    record=json.loads(path.read_bytes())
    if record.get("termination_confirmed") is not True:return False
    if inspect(path.parent)["child"]=="recorded-child-alive":return False
    path.unlink()
    return True
