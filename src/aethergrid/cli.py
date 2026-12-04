"""Operator and worker CLI; never accept credentials as command arguments."""
import argparse
import base64
import getpass
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import threading
import time
import uuid
from urllib.parse import urlsplit
from .domain import validate_job,sha,canonical,integer
from .science import execute,partition,reduce_pi

def connection(args):
    from .client import Client
    token=os.environ.get("AETHERGRID_TOKEN") or getpass.getpass("Operator credential: ")
    return Client(args.host,args.port,args.ca,args.fingerprint,token)

def net(p):
    p.add_argument("--host",default="127.0.0.1")
    p.add_argument("--port",type=int,default=8745)
    p.add_argument("--ca",required=True)
    p.add_argument("--fingerprint",required=True)

def print_json(obj):
    print(json.dumps(obj,indent=2,sort_keys=True,allow_nan=False))

def read(path):
    return json.loads(Path(path).read_bytes())

def fetch(client,digest):
    sha(digest)
    record=client.call("/v1/artifacts/"+digest)
    data=base64.b64decode(record["base64"],validate=True)
    if len(data)!=record["size"] or record["digest"]!=digest or hashlib.sha256(data).hexdigest()!=digest:
        raise ValueError("artifact integrity failure")
    return data

def main():
    parser=argparse.ArgumentParser(prog="aethergrid")
    cmd=parser.add_subparsers(dest="cmd",required=True)
    cmd.add_parser("doctor")
    profile=cmd.add_parser("profile").add_subparsers(dest="action",required=True)
    p=profile.add_parser("approve-fixture");p.add_argument("--data-dir",required=True)
    p=profile.add_parser("list");p.add_argument("--data-dir",required=True)
    local=cmd.add_parser("compute-local")
    local.add_argument("spec")
    co=cmd.add_parser("coordinator").add_subparsers(dest="action",required=True)
    init=co.add_parser("init")
    init.add_argument("--data-dir",required=True)
    init.add_argument("--host",default="127.0.0.1")
    serve=co.add_parser("serve")
    serve.add_argument("--data-dir",required=True)
    serve.add_argument("--host",default="127.0.0.1")
    serve.add_argument("--port",type=int,default=8745)
    serve.add_argument("--listen-lan",action="store_true")
    serve.add_argument("--storage-quota-bytes",type=int,default=2**30)
    serve.add_argument("--max-pending-jobs",type=int,default=10000)
    serve.add_argument("--db-quota-bytes",type=int,default=512*1024**2)
    serve.add_argument("--log-quota-bytes",type=int,default=64*1024**2)
    serve.add_argument("--max-total-jobs",type=int,default=100000)
    serve.add_argument("--hold-wait-ms",type=int,default=30000)
    serve.add_argument("--hold-ms",type=int,default=10000)
    enroll=cmd.add_parser("enroll").add_subparsers(dest="action",required=True).add_parser("create")
    net(enroll);enroll.add_argument("--ttl",default="10m")
    worker=cmd.add_parser("worker").add_subparsers(dest="action",required=True)
    pair=worker.add_parser("pair")
    pair.add_argument("--url",required=True)
    pair.add_argument("--fingerprint",required=True)
    pair.add_argument("--ca",required=True)
    pair.add_argument("--config",default="worker-data/worker.json")
    for flag in ("cpu-slots","memory-mib","scratch-mib"): pair.add_argument("--"+flag,type=int)
    run=worker.add_parser("run")
    run.add_argument("--config",default="worker-data/worker.json")
    run.add_argument("--once",action="store_true")
    p=worker.add_parser("inspect-journal");p.add_argument("--config",default="worker-data/worker.json")
    p=worker.add_parser("recover-local");p.add_argument("--config",default="worker-data/worker.json");p.add_argument("--confirm-terminated",action="store_true",required=True)
    for action in ("drain","resume","revoke","quarantine","reconcile"):
        p=worker.add_parser(action);net(p);p.add_argument("worker_id")
        if action=="reconcile":p.add_argument("--confirm-terminated",action="store_true",required=True)
    workers=cmd.add_parser("workers").add_subparsers(dest="action",required=True).add_parser("list");net(workers)
    jobs=cmd.add_parser("job").add_subparsers(dest="action",required=True)
    p=jobs.add_parser("submit");net(p);p.add_argument("spec");p.add_argument("--key",default=None)
    p=jobs.add_parser("list");net(p);p.add_argument("--after",type=int,default=0);p.add_argument("--limit",type=int,default=100);p.add_argument("--state");p.add_argument("--search")
    for action in ("status","cancel","wait","clone","diagnostics","logs"):
        p=jobs.add_parser(action);net(p);p.add_argument("job_id")
        if action=="wait":p.add_argument("--timeout",type=float,default=120)
        if action=="clone":p.add_argument("--key",required=True)
    workflow=cmd.add_parser("workflow").add_subparsers(dest="action",required=True)
    p=workflow.add_parser("submit");net(p);p.add_argument("spec");p.add_argument("--key",required=True)
    p=workflow.add_parser("status");net(p);p.add_argument("identity")
    p=workflow.add_parser("list");net(p);p.add_argument("--after",type=int,default=0);p.add_argument("--limit",type=int,default=100)
    for action in ("metrics","ready"):net(cmd.add_parser(action))
    p=cmd.add_parser("events");net(p);p.add_argument("--after",type=int,default=0);p.add_argument("--limit",type=int,default=100)
    sched=cmd.add_parser("scheduler").add_subparsers(dest="action",required=True)
    for action in ("pause","resume"):net(sched.add_parser(action))
    artifact=cmd.add_parser("artifact").add_subparsers(dest="action",required=True)
    p=artifact.add_parser("fetch");net(p);p.add_argument("digest");p.add_argument("--out",required=True)
    p=artifact.add_parser("import");net(p);p.add_argument("file")
    p=artifact.add_parser("list");net(p);p.add_argument("--after",default="");p.add_argument("--limit",type=int,default=100)
    ex=cmd.add_parser("experiment").add_subparsers(dest="action",required=True)
    p=ex.add_parser("run");net(p);p.add_argument("spec");p.add_argument("--timeout",type=float,default=120);p.add_argument("--key",default=None);p.add_argument("--csv")
    p=ex.add_parser("status");net(p);p.add_argument("identity")
    p=ex.add_parser("list");net(p)
    p=ex.add_parser("preview");net(p);p.add_argument("spec")
    gc=cmd.add_parser("storage").add_subparsers(dest="action",required=True)
    net(gc.add_parser("status"));net(gc.add_parser("gc-plan"))
    p=gc.add_parser("gc-collect");net(p);p.add_argument("digests",nargs="+");p.add_argument("--confirm",action="store_true",required=True)
    render=cmd.add_parser("render").add_subparsers(dest="action",required=True)
    p=render.add_parser("run");net(p);p.add_argument("spec");p.add_argument("--key",required=True);p.add_argument("--out",required=True);p.add_argument("--timeout",type=float,default=180)
    bk=cmd.add_parser("backup").add_subparsers(dest="action",required=True)
    p=bk.add_parser("create");p.add_argument("--data-dir",required=True);p.add_argument("--out",required=True)
    p=bk.add_parser("verify");p.add_argument("source")
    p=bk.add_parser("restore");p.add_argument("source");p.add_argument("--out",required=True);p.add_argument("--host",default="127.0.0.1")
    args=parser.parse_args()
    try:
        if args.cmd=="doctor":
            from .hardware import inventory,sensors
            print_json({"python":platform.python_version(),"ffmpeg":shutil.which("ffmpeg"),"inventory":inventory(Path.cwd()),"sensors":sensors(Path.cwd())})
        elif args.cmd=="profile":
            from .profiles import approve_fixture,installed_profiles
            print_json(approve_fixture(args.data_dir) if args.action=="approve-fixture" else installed_profiles(args.data_dir))
        elif args.cmd=="compute-local":
            print_json(execute(validate_job(read(args.spec))))
        elif args.cmd=="backup":
            from .backup import backup,verify_backup,restore
            if args.action=="verify": print_json(verify_backup(args.source))
            elif args.action=="restore": print_json(restore(args.source,args.out,args.host))
            else:
                from .store import Store
                if not (Path(args.data_dir)/"state.sqlite3").is_file():raise ValueError("missing coordinator data")
                store=Store(args.data_dir)
                try: print_json(backup(store,args.out))
                finally:store.close()
        elif args.cmd=="coordinator":
            from .store import Store
            from .auth import Auth
            from .tls import create_pki,fingerprint
            from .api import ApiServer
            root=Path(args.data_dir)
            if args.action=="init":
                if root.exists() and any(root.iterdir()):
                    raise ValueError("init requires an empty data directory")
                root.mkdir(parents=True,exist_ok=True)
                from .private_files import private
                private(root,directory=True)
                pin=create_pki(root/"pki",args.host)
                store=Store(root)
                try: print_json({"operator_credential":Auth(store).initialize(),"fingerprint":pin,"ca":str(root/"pki"/"ca.pem")})
                finally:store.close()
            else:
                if not (root/"state.sqlite3").is_file():raise ValueError("initialize coordinator first")
                store=Store(root,storage_quota_bytes=args.storage_quota_bytes,max_pending_jobs=args.max_pending_jobs,hold_wait_ms=args.hold_wait_ms,hold_ms=args.hold_ms,db_quota_bytes=args.db_quota_bytes,log_quota_bytes=args.log_quota_bytes,max_total_jobs=args.max_total_jobs)
                try:
                    server=ApiServer((args.host,args.port),store,root/"pki",listen_lan=args.listen_lan)
                    stop=threading.Event()
                    def reap():
                        while not stop.wait(.5):store.reap()
                    thread=threading.Thread(target=reap);thread.start()
                    try:
                        print_json({"endpoint":f"https://{args.host}:{server.server_port}","fingerprint":fingerprint(root/"pki"/"server.pem")})
                        server.serve_forever()
                    except KeyboardInterrupt: pass
                    finally:
                        stop.set();thread.join();server.server_close()
                finally:store.close()
        elif args.cmd=="worker" and args.action=="pair":
            from .client import Client
            from .hardware import inventory
            from .worker import private_write
            url=urlsplit(args.url)
            if url.scheme!="https" or not url.hostname or url.path not in ("","/") or url.query or url.fragment or url.username or url.password:
                raise ValueError("verified HTTPS endpoint required")
            root=Path(args.config).resolve().parent
            root.mkdir(parents=True,exist_ok=True)
            if os.name!="nt":root.chmod(0o700)
            if Path(args.config).exists():raise ValueError("worker already paired")
            caps={k:getattr(args,k) for k in ("cpu_slots","memory_mib","scratch_mib")}
            boot=str(uuid.uuid4())
            ca=str(Path(args.ca).resolve())
            pair=getpass.getpass("One-time pairing credential: ")
            c=Client(url.hostname,url.port or 443,ca,args.fingerprint,pair)
            response=c.call("/v1/workers/enroll",{"inventory":inventory(root,**caps),"boot":boot})
            private_write(Path(args.config),canonical({"host":url.hostname,"port":url.port or 443,"ca":ca,"pin":args.fingerprint,"credential":response["credential"],"boot":boot,"worker":response["worker"],"caps":caps}))
            print_json({"worker":response["worker"]})
        elif args.cmd=="worker" and args.action in ("inspect-journal","recover-local"):
            from .journal import inspect,recover
            root=Path(args.config).resolve().parent
            print_json(inspect(root) if args.action=="inspect-journal" else recover(root,args.confirm_terminated))
        elif args.cmd=="worker" and args.action=="run":
            from .worker import run_worker
            import signal
            stop=threading.Event()
            handlers={}
            def request_stop(*_):stop.set()
            for sig in (signal.SIGINT,signal.SIGTERM):
                handlers[sig]=signal.signal(sig,request_stop)
            try:return 0 if run_worker(args.config,once=args.once,stop=stop) or not args.once else 3
            finally:
                for sig,handler in handlers.items():signal.signal(sig,handler)
        else:
            c=connection(args)
            if args.cmd=="enroll":
                if not args.ttl.endswith("m"):raise ValueError("TTL must be minutes, e.g. 10m")
                print_json(c.call("/v1/enrollments",{"ttl_ms":int(args.ttl[:-1])*60000}))
            elif args.cmd=="workers": print_json(c.call("/v1/workers"))
            elif args.cmd=="worker":print_json(c.call("/v1/workers/"+args.worker_id+"/"+args.action,{"confirmed":True} if args.action=="reconcile" else {}))
            elif args.cmd=="scheduler":print_json(c.call("/v1/scheduler/"+args.action,{}))
            elif args.cmd in ("workflow","metrics","ready","events"):
                from .sdk import Grid
                grid=Grid.__new__(Grid);grid.client=c
                if args.cmd=="metrics":print_json(grid.metrics())
                elif args.cmd=="ready":print_json(grid.ready())
                elif args.cmd=="events":print_json(grid.events(args.after,args.limit))
                elif args.action=="submit":print_json(grid.workflow(read(args.spec)["nodes"],args.key))
                elif args.action=="status":print_json(grid.workflow_status(args.identity))
                else:print_json(grid.workflows(args.after,args.limit))
            elif args.cmd=="artifact":
                if args.action=="list":
                    from .sdk import Grid
                    grid=Grid.__new__(Grid);grid.client=c
                    print_json(grid.artifacts(args.after,args.limit));return 0
                if args.action=="import":
                    with open(args.file,"rb") as source:
                        h=hashlib.file_digest(source,"sha256").hexdigest();source.seek(0)
                        print_json(c.upload("/v1/inputs",source,None,h,os.fstat(source.fileno()).st_size))
                    return 0
                import tempfile
                dest=Path(args.out)
                if dest.exists():raise FileExistsError("output exists")
                fd,tmp=tempfile.mkstemp(prefix=".grid-download-",dir=dest.parent)
                try:
                    with os.fdopen(fd,"wb") as file:
                        size=c.download(args.digest,file)
                        file.flush();os.fsync(file.fileno())
                    os.link(tmp,dest)
                finally:os.unlink(tmp)
                print_json({"digest":args.digest,"bytes":size})
            elif args.cmd=="job":
                if args.action=="submit":print_json(c.call("/v1/jobs",validate_job(read(args.spec)),key=args.key or str(uuid.uuid4())))
                elif args.action=="list":
                    from urllib.parse import urlencode
                    params={k:getattr(args,k) for k in ("after","limit","state","search") if getattr(args,k) is not None}
                    print_json(c.call("/v1/jobs?"+urlencode(params)))
                elif args.action=="clone":print_json(c.call("/v1/jobs/"+args.job_id+"/clone",{},key=args.key))
                elif args.action in ("diagnostics","logs"):print_json(c.call("/v1/jobs/"+args.job_id+"/"+args.action))
                elif args.action=="status":print_json(c.call("/v1/jobs/"+args.job_id))
                elif args.action=="cancel":print_json(c.call("/v1/jobs/"+args.job_id+"/cancel",{}))
                else:
                    until=time.monotonic()+args.timeout
                    while time.monotonic()<until:
                        result=c.call("/v1/jobs/"+args.job_id)
                        if result["state"] in ("SUCCEEDED","FAILED","CANCELED"):
                            print_json(result);return 0 if result["state"]=="SUCCEEDED" else 3
                        time.sleep(.2)
                    raise TimeoutError("wait timed out")
            elif args.cmd=="storage":
                if args.action=="status":print_json(c.call("/v1/storage"))
                elif args.action=="gc-plan":print_json(c.call("/v1/storage/gc-plan"))
                else:print_json(c.call("/v1/storage/gc",{"digests":args.digests,"confirmed":args.confirm}))
            elif args.cmd=="render":
                from .sdk import Grid
                grid=Grid.__new__(Grid);grid.client=c
                print_json(grid.render(read(args.spec),args.key,args.out,args.timeout))
            elif args.cmd=="experiment":
                if args.action=="list":print_json(c.call("/v1/experiments"));return 0
                if args.action=="preview":print_json(c.call("/v1/experiments/preview",read(args.spec)));return 0
                if args.action=="status":print_json(c.call("/v1/experiments/"+args.identity));return 0
                ex=c.call("/v1/experiments",read(args.spec))
                identity=ex["manifest"]["id"]
                print("experiment "+identity,file=sys.stderr)
                until=time.monotonic()+args.timeout
                while time.monotonic()<until:
                    ex=c.call("/v1/experiments/"+identity)
                    if ex["state"] in ("FAILED","CANCELED"):raise RuntimeError("experiment failed: "+identity)
                    if ex["state"]=="SUCCEEDED":
                        h=ex["jobs"]["reduce"]["receipt"]["output"]["digest"]
                        result=json.loads(fetch(c,h))
                        if args.csv:
                            import csv
                            with open(args.csv,"x",newline="",encoding="utf-8") as file:
                                writer=csv.DictWriter(file,fieldnames=list(result));writer.writeheader();writer.writerow(result)
                        print_json({"experiment":ex,"result":result});return 0
                    time.sleep(.2)
                raise TimeoutError("experiment timed out; workflow remains durable")
        return 0
    except (ValueError,OSError,RuntimeError,KeyError) as exc:
        print(str(exc),file=sys.stderr)
        return 2
if __name__=="__main__":raise SystemExit(main())
