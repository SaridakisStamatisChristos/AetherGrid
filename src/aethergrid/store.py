"""Coordinator-only durable state. Internal methods are not a network API."""
from __future__ import annotations
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time
import threading
import uuid
from .domain import canonical, digest, validate_job, resources, strings, name, integer, Conflict, ContractError, RESOURCES, sha, PROFILE_OUTPUT

TERMINAL=("SUCCEEDED","FAILED","CANCELED")
ACTIVE=("LEASED","RUNNING","CANCEL_REQUESTED")
SCHEMA="""
CREATE TABLE IF NOT EXISTS jobs(
 id TEXT PRIMARY KEY, seq INTEGER NOT NULL UNIQUE, spec TEXT NOT NULL,
 state TEXT NOT NULL, generation INTEGER NOT NULL DEFAULT 0,
 queued_ms INTEGER NOT NULL, retry_ms INTEGER NOT NULL DEFAULT 0,
 reason TEXT, receipt TEXT, termination_confirmed INTEGER,
 CHECK(generation>=0), CHECK(state IN ('BLOCKED','QUEUED','LEASED','RUNNING','RETRY_WAIT','CANCEL_REQUESTED','SUCCEEDED','FAILED','CANCELED'))
);
CREATE TABLE IF NOT EXISTS dependencies(
 job TEXT REFERENCES jobs(id), dep TEXT REFERENCES jobs(id),
 PRIMARY KEY(job,dep), CHECK(job<>dep)
);
CREATE TABLE IF NOT EXISTS workers(
 id TEXT PRIMARY KEY, inventory TEXT NOT NULL, status TEXT NOT NULL,
 heartbeat INTEGER NOT NULL, boot TEXT NOT NULL,
 CHECK(status IN ('ACTIVE','DRAIN','QUARANTINED','REVOKED'))
);
CREATE TABLE IF NOT EXISTS attempts(
 id TEXT PRIMARY KEY, job TEXT NOT NULL REFERENCES jobs(id),
 worker TEXT NOT NULL REFERENCES workers(id), generation INTEGER NOT NULL,
 state TEXT NOT NULL, deadline INTEGER NOT NULL, wall_deadline INTEGER NOT NULL,
 start_ms INTEGER, reason TEXT, receipt TEXT,
 UNIQUE(job,generation)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active ON attempts(job)
 WHERE state IN ('OFFERED','STARTED','CANCEL_REQUESTED');
CREATE TABLE IF NOT EXISTS attempt_times(attempt TEXT PRIMARY KEY REFERENCES attempts(id),offered_wall_ms INTEGER NOT NULL,started_wall_ms INTEGER,finished_wall_ms INTEGER);
CREATE TABLE IF NOT EXISTS reservations(
 attempt TEXT PRIMARY KEY REFERENCES attempts(id), worker TEXT NOT NULL REFERENCES workers(id),
 cpu_slots INTEGER NOT NULL CHECK(cpu_slots>0),memory_mib INTEGER NOT NULL CHECK(memory_mib>0),
 scratch_mib INTEGER NOT NULL CHECK(scratch_mib>0)
);
CREATE INDEX IF NOT EXISTS worker_reservations ON reservations(worker);
CREATE INDEX IF NOT EXISTS job_queue ON jobs(state,retry_ms,seq);
CREATE INDEX IF NOT EXISTS attempt_deadlines ON attempts(state,deadline);
CREATE TABLE IF NOT EXISTS idempotency(key TEXT PRIMARY KEY, hash TEXT NOT NULL, job TEXT NOT NULL REFERENCES jobs(id));
CREATE TABLE IF NOT EXISTS clone_keys(source TEXT NOT NULL REFERENCES jobs(id),key TEXT NOT NULL,job TEXT NOT NULL REFERENCES jobs(id),PRIMARY KEY(source,key));
CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL, kind TEXT NOT NULL, entity TEXT NOT NULL, details TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS workflows(id TEXT PRIMARY KEY,hash TEXT NOT NULL,plan TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS experiments(id TEXT PRIMARY KEY,manifest TEXT NOT NULL,workflow TEXT UNIQUE NOT NULL REFERENCES workflows(id));
CREATE TABLE IF NOT EXISTS workflow_keys(key TEXT PRIMARY KEY,id TEXT NOT NULL REFERENCES workflows(id));
CREATE TABLE IF NOT EXISTS blobs(digest TEXT PRIMARY KEY,size INTEGER NOT NULL CHECK(size>=0));
CREATE TABLE IF NOT EXISTS staged(attempt TEXT REFERENCES attempts(id), name TEXT NOT NULL,digest TEXT REFERENCES blobs(digest),size INTEGER NOT NULL,PRIMARY KEY(attempt,name));
CREATE TABLE IF NOT EXISTS refs(job TEXT REFERENCES jobs(id),name TEXT NOT NULL,digest TEXT REFERENCES blobs(digest),size INTEGER NOT NULL,PRIMARY KEY(job,name));
CREATE TABLE IF NOT EXISTS imported_blobs(digest TEXT PRIMARY KEY REFERENCES blobs(digest),size INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS resolved_inputs(job TEXT REFERENCES jobs(id),name TEXT NOT NULL,digest TEXT REFERENCES blobs(digest),size INTEGER NOT NULL,PRIMARY KEY(job,name));
CREATE TABLE IF NOT EXISTS attempt_logs(attempt TEXT PRIMARY KEY REFERENCES attempts(id),text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS retry_deadlines(job TEXT PRIMARY KEY REFERENCES jobs(id),deadline INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY);
INSERT OR IGNORE INTO schema_migrations VALUES(1);
INSERT OR IGNORE INTO schema_migrations VALUES(2);
INSERT OR IGNORE INTO schema_migrations VALUES(3);
INSERT OR IGNORE INTO schema_migrations VALUES(4);
INSERT OR IGNORE INTO schema_migrations VALUES(5);
INSERT OR IGNORE INTO settings VALUES('paused','0');
"""

def uid():
    return str(uuid.uuid4())

def now_ms():
    return time.monotonic_ns()//1_000_000

def wall_ms():
    return time.time_ns()//1_000_000

def decoded(row):
    return json.loads(row)

class Store:
    def __init__(self, directory, *, clock=now_ms, wall=wall_ms, lease_ms=30000, freshness_ms=15000, storage_quota_bytes=2**30, max_pending_jobs=10000,hold_wait_ms=30000,hold_ms=10000,db_quota_bytes=512*1024**2,log_quota_bytes=64*1024**2,max_total_jobs=100000):
        self.root=Path(directory)
        self.root.mkdir(parents=True,exist_ok=True)
        self.path=self.root/"state.sqlite3"
        self.clock=clock
        self.wall=wall
        self.lease_ms=integer(lease_ms,100,600000)
        self.freshness_ms=integer(freshness_ms,100,600000)
        self.storage_quota_bytes=integer(storage_quota_bytes,1048576,2**50)
        self.max_pending_jobs=integer(max_pending_jobs,1,1000000)
        self.hold_wait_ms=integer(hold_wait_ms,0,600000)
        self.hold_ms=integer(hold_ms,0,60000)
        self.db_quota_bytes=integer(db_quota_bytes,4*1024**2,2**40)
        self.log_quota_bytes=integer(log_quota_bytes,0,self.db_quota_bytes//2)
        self.max_total_jobs=integer(max_total_jobs,1,10000000)
        self.blob_lock=threading.RLock()
        from .profiles import installed_profiles
        self.fingerprints=installed_profiles(self.root)
        self.lock=open(self.root/"coordinator.lock","a+b")
        try:
            if os.name=="nt":
                import msvcrt
                self.lock.seek(0)
                if self.lock.read(1)==b"":
                    self.lock.write(b"0"); self.lock.flush()
                self.lock.seek(0)
                msvcrt.locking(self.lock.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(self.lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.connection() as c:
                if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'").fetchone():
                    versions=[r[0] for r in c.execute("SELECT version FROM schema_migrations ORDER BY version")]
                    if not versions or versions!=list(range(1,versions[-1]+1)) or versions[-1]>5:raise ContractError("unsupported schema version; restore a compatible backup")
                c.execute("PRAGMA journal_mode=WAL")
                c.executescript("BEGIN IMMEDIATE;"+SCHEMA+"COMMIT;")
            with self.tx() as c:
                # A restart never inherits the preceding process's monotonic clock.
                # Conservatively reapply the bounded generation backoff to waiting jobs.
                c.execute("DELETE FROM retry_deadlines")
                for j in c.execute("SELECT id,generation FROM jobs WHERE state='RETRY_WAIT'").fetchall():
                    self._retry_deadline(c,j["id"],j["generation"])
                for a in c.execute("SELECT * FROM attempts WHERE state IN ('OFFERED','STARTED','CANCEL_REQUESTED')").fetchall():
                    self._expire(c,a,"COORDINATOR_RESTART")
                c.execute("UPDATE workers SET status='QUARANTINED' WHERE status IN ('ACTIVE','DRAIN')")
                if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pair_tokens'").fetchone():
                    c.execute("DELETE FROM pair_tokens")
            self.integrity_fault=False
            self.startup_integrity=self.scrub()
        except BaseException:
            self.lock.close()
            raise

    def close(self):
        self.lock.close()

    @contextmanager
    def connection(self):
        c=sqlite3.connect(self.path,timeout=10,isolation_level=None)
        c.row_factory=sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA synchronous=FULL")
        page_size=c.execute("PRAGMA page_size").fetchone()[0]
        if c.execute("PRAGMA page_count").fetchone()[0]*page_size>self.db_quota_bytes:
            c.close()
            raise OverflowError("existing database exceeds configured quota")
        c.execute("PRAGMA max_page_count="+str(self.db_quota_bytes//page_size))
        c.execute("PRAGMA journal_size_limit=8388608")
        c.execute("PRAGMA wal_autocheckpoint=256")
        try:
            yield c
        finally:
            c.close()

    @contextmanager
    def tx(self):
        if self.lock.closed:
            raise RuntimeError("coordinator closed")
        with self.connection() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                yield c
                c.commit()
            except BaseException:
                c.rollback()
                raise

    def event(self,c,kind,entity,details):
        c.execute("INSERT INTO events(at,kind,entity,details) VALUES(?,?,?,?)",(self.wall(),kind,entity,canonical(details).decode()))

    def _insert(self,c,spec,job_id):
        # Admission headroom for terminal transitions and stored receipts.
        page_size=c.execute("PRAGMA page_size").fetchone()[0]
        used=(c.execute("PRAGMA page_count").fetchone()[0]-c.execute("PRAGMA freelist_count").fetchone()[0])*page_size
        pending=c.execute("SELECT COUNT(*) FROM jobs WHERE state NOT IN ('SUCCEEDED','FAILED','CANCELED')").fetchone()[0]
        if used+(pending+1)*32768+len(canonical(spec))>self.db_quota_bytes*3//4:
            raise OverflowError("database admission headroom")
        if c.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]>=self.max_total_jobs:
            raise OverflowError("total retained job quota")
        if c.execute("SELECT COUNT(*) FROM jobs WHERE state NOT IN ('SUCCEEDED','FAILED','CANCELED')").fetchone()[0]>=self.max_pending_jobs:
            raise OverflowError('pending job quota')
        for d in spec["dependencies"]:
            if c.execute("SELECT 1 FROM jobs WHERE id=?",(d,)).fetchone() is None:
                raise ContractError("missing dependency")
        for item in spec["inputs"]:
            if "digest" in item and not c.execute("SELECT 1 FROM imported_blobs WHERE digest=? AND size=? UNION SELECT 1 FROM refs WHERE digest=? AND size=?",(item["digest"],item["size"],item["digest"],item["size"])).fetchone():
                raise ContractError("unknown immutable input")
            if "job" in item:
                parent=c.execute("SELECT spec FROM jobs WHERE id=?",(item["job"],)).fetchone()
                if not parent or item["output"] not in [o["name"] for o in decoded(parent[0])["outputs"]]:raise ContractError("unknown dependency output")
        seq=c.execute("SELECT COALESCE(MAX(seq),0)+1 FROM jobs").fetchone()[0]
        state="BLOCKED" if spec["dependencies"] else "QUEUED"
        c.execute("INSERT INTO jobs(id,seq,spec,state,queued_ms) VALUES(?,?,?,?,?)",(job_id,seq,canonical(spec).decode(),state,self.wall()))
        c.executemany("INSERT INTO dependencies VALUES(?,?)",[(job_id,d) for d in spec["dependencies"]])
        for item in spec["inputs"]:
            if "digest" in item:c.execute("INSERT INTO resolved_inputs VALUES(?,?,?,?)",(job_id,item["name"],item["digest"],item["size"]))
        self.event(c,"SUBMIT",job_id,{"state":state})
        self._propagate(c)
        return job_id

    def submit(self,spec,key):
        spec=validate_job(spec)
        name(key)
        h=digest(spec)
        with self.tx() as c:
            old=c.execute("SELECT * FROM idempotency WHERE key=?",(key,)).fetchone()
            if old:
                if old["hash"]!=h:
                    raise Conflict("idempotency conflict")
                return old["job"]
            j=self._insert(c,spec,uid())
            c.execute("INSERT INTO idempotency VALUES(?,?,?)",(key,h,j))
            return j

    def _bind_workflow_spec(self,spec,ids,after):
        inputs=[]
        for item in spec.get("inputs",[]):
            if type(item) is dict and "node" in item:
                if set(item)!={"name","node","output"} or item["node"] not in after:raise ContractError("invalid local input edge")
                inputs.append({"name":item["name"],"job":ids[item["node"]],"output":item["output"]})
            else:inputs.append(item)
        return {**spec,"inputs":inputs,"dependencies":[ids[n] for n in after]}

    def workflow(self, nodes, key,*,experiment=None):
        """Atomic graph submission. Local node names refer to each other."""
        name(key)
        if type(nodes) is not list or not 1<=len(nodes)<=256:
            raise ContractError("invalid workflow size")
        by_name={}
        for node in nodes:
            if type(node) is not dict or set(node)!={"name","spec","after"}:
                raise ContractError("invalid workflow node")
            label=name(node["name"])
            if label in by_name:
                raise ContractError("duplicate node")
            after=strings(node["after"],maximum=256)
            raw=node["spec"]
            if type(raw) is not dict or "inputs" not in raw or type(raw["inputs"]) is not list or raw.get("dependencies")!=[]:raise ContractError("use workflow after edges")
            # Validate local references using temporary UUIDs, then bind real IDs in transaction.
            temp={label:uid() for label in after}
            spec=self._bind_workflow_spec(raw,temp,after)
            validate_job(spec)
            spec=raw
            by_name[label]=(spec,after)
        pending=set(by_name)
        order=[]
        while pending:
            ready=sorted(n for n in pending if set(by_name[n][1]).issubset(order))
            if not ready:
                raise ContractError("cycle or missing dependency")
            order.extend(ready)
            pending.difference_update(ready)
        h=digest(nodes,max_bytes=1_000_000)
        with self.tx() as c:
            old=c.execute("SELECT workflows.* FROM workflow_keys JOIN workflows ON workflows.id=workflow_keys.id WHERE key=?",(key,)).fetchone()
            if old:
                if old["hash"]!=h:
                    raise Conflict("workflow idempotency conflict")
                if experiment is not None and not c.execute("SELECT 1 FROM experiments WHERE id=? AND workflow=?",(experiment["id"],old["id"])).fetchone():
                    raise Conflict("experiment identity conflict")
                return {"id":old["id"],"jobs":decoded(old["plan"])}
            ids={label:uid() for label in order}
            for label in order:
                spec,after=by_name[label]
                self._insert(c,validate_job(self._bind_workflow_spec(spec,ids,after)),ids[label])
            wid=uid()
            c.execute("INSERT INTO workflows VALUES(?,?,?)",(wid,h,canonical(ids).decode()))
            c.execute("INSERT INTO workflow_keys VALUES(?,?)",(key,wid))
            if experiment is not None:
                c.execute("INSERT INTO experiments VALUES(?,?,?)",(experiment["id"],canonical(experiment).decode(),wid))
            self.event(c,"WORKFLOW",wid,{"jobs":ids})
            return {"id":wid,"jobs":ids}

    def workflow_status(self,wid):
        from .domain import identifier
        identifier(wid)
        with self.connection() as c:
            c.execute("BEGIN")
            row=c.execute("SELECT * FROM workflows WHERE id=?",(wid,)).fetchone()
            if row is None:raise KeyError(wid)
            jobs=decoded(row["plan"])
            return {"id":wid,"plan_hash":row["hash"],"jobs":{label:{"id":j,**dict(c.execute("SELECT state,reason,generation FROM jobs WHERE id=?",(j,)).fetchone()),"dependencies":[r[0] for r in c.execute("SELECT dep FROM dependencies WHERE job=? ORDER BY dep",(j,))]} for label,j in jobs.items()}}

    def list_workflows(self,after=0,limit=100):
        integer(after,0,2**63-1);integer(limit,1,200)
        with self.connection() as c:
            return [dict(row) for row in c.execute("SELECT rowid AS seq,id,hash AS plan_hash FROM workflows WHERE rowid>? ORDER BY rowid LIMIT ?",(after,limit))]

    def list_artifacts(self,after="",limit=100):
        if after:sha(after)
        integer(limit,1,200)
        with self.connection() as c:
            return [dict(row) for row in c.execute("SELECT b.digest,b.size,(SELECT COUNT(*) FROM refs WHERE digest=b.digest) AS output_refs,(SELECT COUNT(*) FROM resolved_inputs WHERE digest=b.digest) AS input_refs,EXISTS(SELECT 1 FROM imported_blobs WHERE digest=b.digest) AS imported FROM blobs b WHERE b.digest>? AND (EXISTS(SELECT 1 FROM refs WHERE digest=b.digest) OR EXISTS(SELECT 1 FROM imported_blobs WHERE digest=b.digest)) ORDER BY b.digest LIMIT ?",(after,limit))]

    def preview_experiment(self,spec):
        from .experiments import plan_pi
        manifest,nodes=plan_pi(spec)
        workers=self.list_workers()
        # Validate a reducer spec with synthetic UUID bindings for the preview.
        reduction=nodes[-1];ids={n:uid() for n in reduction["after"]}
        reducer=validate_job(self._bind_workflow_spec(reduction["spec"],ids,reduction["after"]))
        shard=nodes[0]["spec"]
        compatible=[w["id"] for w in workers if w["fresh"] and w["status"]=="ACTIVE" and self._compatible_capacity(shard,w["inventory"])]
        reducers=[w["id"] for w in workers if w["fresh"] and w["status"]=="ACTIVE" and self._compatible_capacity(reducer,w["inventory"])]
        return {"manifest":manifest,"shard_capable_workers":compatible,"reducer_capable_workers":reducers,"note":"fresh installed-profile and configured-capacity snapshot; not a scheduling guarantee"}

    def submit_experiment(self,spec):
        from .experiments import plan_pi
        manifest,nodes=plan_pi(spec)
        # One canonical key per experiment; replay reuses already accepted shards.
        wf=self.workflow(nodes,"experiment-"+manifest["id"],experiment=manifest)
        return self.get_experiment(manifest["id"])

    def get_experiment(self,identity):
        sha(identity)
        with self.connection() as c:
            c.execute("BEGIN")
            row=c.execute("SELECT experiments.manifest,workflows.id,workflows.plan FROM experiments JOIN workflows ON experiments.workflow=workflows.id WHERE experiments.id=?",(identity,)).fetchone()
            if row is None:raise KeyError(identity)
            manifest=decoded(row["manifest"]);jobs=decoded(row["plan"])
            states={}
            for label,j in jobs.items():
                rec=c.execute("SELECT state,receipt,reason FROM jobs WHERE id=?",(j,)).fetchone()
                states[label]={"id":j,"state":rec["state"],"reason":rec["reason"],"receipt":decoded(rec["receipt"]) if rec["receipt"] else None}
            return {"manifest":manifest,"workflow":row["id"],"jobs":states,"state":states["reduce"]["state"]}

    def list_experiments(self,limit=100):
        integer(limit,1,200)
        with self.connection() as c:
            ids=[row[0] for row in c.execute("SELECT id FROM experiments ORDER BY rowid DESC LIMIT ?",(limit,))]
        return [{"id":x["manifest"]["id"],"spec":x["manifest"]["spec"],"workflow":x["workflow"],"state":x["state"],"shard_count":len(x["manifest"]["shards"])} for x in (self.get_experiment(i) for i in ids)]

    def list_jobs(self,after=0,limit=100,*,state=None,search=None):
        integer(after,0,2**63-1)
        integer(limit,1,200)
        clauses=["seq>?"];args=[after]
        if state is not None:
            if state not in ("BLOCKED","QUEUED","LEASED","RUNNING","RETRY_WAIT","CANCEL_REQUESTED",*TERMINAL):raise ContractError("invalid state filter")
            clauses.append("state=?");args.append(state)
        if search is not None:
            if type(search) is not str or len(search)>96:raise ContractError("invalid search")
            clauses.append("instr(lower(json_extract(spec,'$.name')),lower(?))>0");args.append(search)
        with self.connection() as c:
            return [dict(row) for row in c.execute("SELECT id,seq,state,generation,reason,termination_confirmed,json_extract(spec,'$.name') AS name,json_extract(spec,'$.priority') AS priority FROM jobs WHERE "+" AND ".join(clauses)+" ORDER BY seq LIMIT ?",(*args,limit))]

    def clone(self,j,key):
        name(key)
        with self.tx() as c:
            source=c.execute("SELECT spec FROM jobs WHERE id=?",(j,)).fetchone()
            if source is None:raise KeyError(j)
            old=c.execute("SELECT job FROM clone_keys WHERE source=? AND key=?",(j,key)).fetchone()
            if old:return old[0]
            result=self._insert(c,validate_job(decoded(source[0])),uid())
            c.execute("INSERT INTO clone_keys VALUES(?,?,?)",(j,key,result))
            self.event(c,"CLONE",result,{"source":j})
            return result

    def metrics(self):
        with self.connection() as c:
            c.execute("BEGIN")
            counts={state:0 for state in ("BLOCKED","QUEUED","LEASED","RUNNING","RETRY_WAIT","CANCEL_REQUESTED",*TERMINAL)}
            counts.update({r[0]:r[1] for r in c.execute("SELECT state,COUNT(*) FROM jobs GROUP BY state")})
            attempts={r[0]:r[1] for r in c.execute("SELECT state,COUNT(*) FROM attempts GROUP BY state")}
            reasons={r[0]:r[1] for r in c.execute("SELECT reason,COUNT(*) FROM attempts WHERE reason IS NOT NULL GROUP BY reason")}
            paused=c.execute("SELECT value FROM settings WHERE key='paused'").fetchone()[0]=="1"
            reserved=dict(zip(RESOURCES,c.execute("SELECT COALESCE(SUM(cpu_slots),0),COALESCE(SUM(memory_mib),0),COALESCE(SUM(scratch_mib),0) FROM reservations").fetchone()))
            capacity={k:0 for k in RESOURCES};fresh=0;total=0
            samples=[]
            for row in c.execute("SELECT inventory,status,boot,heartbeat FROM workers WHERE status!='REVOKED'"):
                total+=1
                if row["boot"]!="idle" and row["status"] in ("ACTIVE","DRAIN") and self.clock()-row["heartbeat"]<self.freshness_ms:
                    fresh+=1;inv=decoded(row["inventory"])
                    if row["status"]=="ACTIVE":
                        for k in RESOURCES:capacity[k]+=inv["capacity"][k]
                    if inv.get("sensors"):samples.append(inv["sensors"])
            cpu=[x["cpu_percent"] for x in samples if x["cpu_percent"] is not None]
            return {"jobs":counts,"attempts":attempts,"failure_reasons":reasons,"paused":paused,"fresh_workers":fresh,"enrolled_workers":total,"capacity":capacity,"reserved":reserved,"sampled_cpu_mean":sum(cpu)/len(cpu) if cpu else None,"sampled_ram_bytes":sum(x["ram_bytes"] for x in samples) if samples else None,"sampled_available_ram_bytes":sum(x["available_ram_bytes"] for x in samples) if samples else None,"telemetry_workers":len(samples),"schema_version":c.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]}

    def job_diagnostics(self,j):
        row=self.get(j);spec=row["spec"]
        result=[]
        for w in self.list_workers():
            inv=w["inventory"];req=spec["requirements"];key=spec["profile"]["id"]+":"+spec["profile"]["version"]
            reasons=[]
            if w["status"]!="ACTIVE":reasons.append("WORKER_"+w["status"])
            if not w["fresh"]:reasons.append("STALE")
            if any(req[k] and inv[k] not in req[k] for k in ("os","arch")):reasons.append("PLATFORM")
            if not set(req["tags"]).issubset(inv["tags"]):reasons.append("TAGS")
            if inv.get("fingerprints",{}).get(key)!=self.fingerprints.get(key):reasons.append("PROFILE")
            for k in RESOURCES:
                if spec["resources"][k]>inv["capacity"][k]:reasons.append("CAPACITY_"+k)
                elif spec["resources"][k]+w["reserved"][k]>inv["capacity"][k] or spec["resources"][k]>inv["available"][k]:reasons.append("AVAILABLE_"+k)
            if any(w["reserved"].values()):reasons.append("BUSY")
            result.append({"worker":w["id"],"eligible_snapshot":not reasons,"reasons":reasons})
        paused=self.metrics()["paused"]
        if row["state"]=="BLOCKED":reason="DEPENDENCY"
        elif row["state"]=="RETRY_WAIT":reason="RETRY_BACKOFF"
        elif self.integrity_fault and row["state"]=="QUEUED":reason="INTEGRITY_FAILURE"
        elif paused and row["state"]=="QUEUED":reason="PAUSED"
        elif row["state"]!="QUEUED":reason=None
        elif any(w["eligible_snapshot"] for w in result):reason="ELIGIBLE_OR_BOUNDED_HOLD"
        elif any(any(x.startswith(("CAPACITY_","AVAILABLE_")) or x=="BUSY" for x in w["reasons"]) for w in result):reason="CAPACITY"
        elif any("WORKER_DRAIN" in w["reasons"] for w in result):reason="DRAIN"
        else:reason="NO_COMPATIBLE_WORKER"
        return {"job":j,"state":row["state"],"paused":paused,"reason":reason,"workers":result,"note":"eligibility snapshot, not scheduling guarantee"}

    def list_workers(self):
        with self.connection() as c:
            result=[]
            for row in c.execute("SELECT * FROM workers ORDER BY id LIMIT 256"):
                out=dict(row)
                out["inventory"]=decoded(out["inventory"])
                out["heartbeat_age_ms"]=max(0,self.clock()-out.pop("heartbeat"))
                out["fresh"]=out["boot"]!="idle" and out["heartbeat_age_ms"]<self.freshness_ms and out["status"] in ("ACTIVE","DRAIN")
                out["reserved"]=dict(zip(RESOURCES,c.execute("SELECT COALESCE(SUM(cpu_slots),0),COALESCE(SUM(memory_mib),0),COALESCE(SUM(scratch_mib),0) FROM reservations WHERE worker=?",(row["id"],)).fetchone()))
                result.append(out)
            return result

    def events(self,after=0,limit=100):
        integer(after,0,2**63-1); integer(limit,1,200)
        with self.connection() as c:
            return [{**dict(row),"details":decoded(row["details"])} for row in c.execute("SELECT * FROM events WHERE seq>? ORDER BY seq LIMIT ?",(after,limit))]

    def worker_control(self,w,action):
        with self.tx() as c:
            row=c.execute("SELECT * FROM workers WHERE id=?",(w,)).fetchone()
            if not row:
                raise KeyError(w)
            current=row["status"]
            if current=="REVOKED":
                raise Conflict("worker revoked")
            if action=="quarantine":
                target="QUARANTINED"
                for a in c.execute("SELECT * FROM attempts WHERE worker=? AND state IN ('OFFERED','STARTED','CANCEL_REQUESTED')",(w,)).fetchall():
                    self._expire(c,a,"OPERATOR_QUARANTINE")
            elif action=="drain" and current=="ACTIVE":
                target="DRAIN"
            elif action=="resume" and current=="DRAIN":
                if self.clock()-row["heartbeat"]>=self.freshness_ms:
                    raise Conflict("worker heartbeat stale")
                target="ACTIVE"
            elif action=="revoke":
                target="REVOKED"
                for a in c.execute("SELECT * FROM attempts WHERE worker=? AND state IN ('OFFERED','STARTED','CANCEL_REQUESTED')",(w,)).fetchall():
                    self._expire(c,a,"WORKER_REVOKED")
            else:
                raise Conflict("invalid worker transition")
            c.execute("UPDATE workers SET status=? WHERE id=?",(target,w))
            self.event(c,"WORKER_CONTROL",w,{"status":target})
            return target

    def _propagate(self,c):
        # Dependencies form a DAG because submit references existing jobs only.
        while True:
            changed=False
            for j in c.execute("SELECT id,spec FROM jobs WHERE state='BLOCKED' ORDER BY seq").fetchall():
                states=[x[0] for x in c.execute("SELECT jobs.state FROM dependencies JOIN jobs ON jobs.id=dependencies.dep WHERE dependencies.job=?",(j["id"],))]
                if any(s in ("FAILED","CANCELED") for s in states):
                    state,reason="FAILED","DEPENDENCY_FAILURE"
                elif all(s=="SUCCEEDED" for s in states):
                    state,reason="QUEUED",None
                    for item in decoded(j["spec"])["inputs"]:
                        if "job" not in item:continue
                        ref=c.execute("SELECT digest,size FROM refs WHERE job=? AND name=?",(item["job"],item["output"])).fetchone()
                        if not ref:
                            state,reason="FAILED","DEPENDENCY_OUTPUT_MISSING";break
                        c.execute("INSERT OR IGNORE INTO resolved_inputs VALUES(?,?,?,?)",(j["id"],item["name"],ref["digest"],ref["size"]))
                else:
                    continue
                c.execute("UPDATE jobs SET state=?,reason=?,queued_ms=? WHERE id=?",(state,reason,self.wall(),j["id"]))
                self.event(c,"DEPENDENCY",j["id"],{"state":state,"reason":reason})
                changed=True
            if not changed:
                break

    def get(self,j):
        with self.connection() as c:
            row=c.execute("SELECT * FROM jobs WHERE id=?",(j,)).fetchone()
            if not row:
                raise KeyError(j)
            out=dict(row)
            out["spec"]=decoded(out["spec"])
            out["receipt"]=decoded(out["receipt"]) if out["receipt"] else None
            out["attempts"]=[dict(a) for a in c.execute("SELECT attempts.*,attempt_times.offered_wall_ms,attempt_times.started_wall_ms,attempt_times.finished_wall_ms FROM attempts LEFT JOIN attempt_times ON attempts.id=attempt_times.attempt WHERE job=? ORDER BY generation",(j,))]
            return out

    def register(self,inventory,boot):
        # This internal entry point must be called only after verified enrollment.
        self._inventory(inventory)
        name(boot)
        w=uid()
        with self.tx() as c:
            c.execute("INSERT INTO workers VALUES(?,?,?,?,?)",(w,canonical(inventory).decode(),"ACTIVE",self.clock(),boot))
            self.event(c,"ENROLLED",w,{})
        return w

    def _inventory(self,i):
        required={"capacity","available","os","arch","tags","profiles","fingerprints"}
        if type(i) is not dict or not required.issubset(i) or set(i)-required-{"sensors"}:
            raise ContractError("invalid inventory")
        resources(i["capacity"],capacity=True)
        resources(i["available"],capacity=True)
        if any(i["available"][k]>i["capacity"][k] for k in RESOURCES):
            raise ContractError("available exceeds capacity")
        if i["os"] not in ("windows","linux") or i["arch"] not in ("x86_64","aarch64","x86"):
            raise ContractError("unsupported platform")
        strings(i["tags"])
        profiles=i["profiles"]
        if type(profiles) is not list or any(type(p) is not str or p not in {key+":1" for key in PROFILE_OUTPUT} for p in profiles) or len(set(profiles))!=len(profiles):
            raise ContractError("invalid approved profiles")
        hashes=i["fingerprints"]
        if type(hashes) is not dict or set(hashes)!=set(profiles):raise ContractError("missing profile fingerprint")
        for value in hashes.values():sha(value)
        if "sensors" in i:
            from .domain import fields
            sensor=fields(i["sensors"],("logical_cpu","physical_cpu","ram_bytes","available_ram_bytes","free_disk_bytes","cpu_percent","temperature_c","gpu","enforcement"))
            for k in ("logical_cpu","physical_cpu"):
                if sensor[k] is not None:integer(sensor[k],1,2**31-1)
            for k in ("ram_bytes","available_ram_bytes","free_disk_bytes"):integer(sensor[k],0,2**63-1)
            if sensor["available_ram_bytes"]>sensor["ram_bytes"]:raise ContractError("invalid available RAM")
            if sensor["physical_cpu"] is not None and sensor["logical_cpu"] is not None and sensor["physical_cpu"]>sensor["logical_cpu"]:raise ContractError("invalid core count")
            if sensor["cpu_percent"] is not None and (type(sensor["cpu_percent"]) not in (int,float) or not 0<=sensor["cpu_percent"]<=100):raise ContractError("invalid CPU telemetry")
            if sensor["temperature_c"] is not None or sensor["gpu"] is not None or sensor["enforcement"]!="soft-monitoring; owned process tree termination":raise ContractError("unsupported sensor claim")

    def _session(self,c,w,boot,*,active=False):
        row=c.execute("SELECT * FROM workers WHERE id=?",(w,)).fetchone()
        if not row or row["status"]=="REVOKED" or (boot is not None and row["boot"]!=boot):
            raise Conflict("worker session unavailable")
        if active and row["status"] not in ("ACTIVE","DRAIN"):
            raise Conflict("worker quarantined")
        return row

    def open_session(self,w,boot,inventory):
        """A new process can take ownership only after a clean close or explicit reconciliation."""
        name(boot)
        if boot=="idle":raise ContractError("reserved boot identifier")
        self._inventory(inventory)
        with self.tx() as c:
            self._reap(c)
            row=self._session(c,w,None)
            if row["boot"]==boot and row["status"] in ("ACTIVE","DRAIN"):
                return {"status":row["status"]}
            if row["boot"]!="idle":
                raise Conflict("existing session requires operator reconciliation")
            if row["status"] not in ("ACTIVE","DRAIN"):
                raise Conflict("worker requires operator reconciliation")
            c.execute("UPDATE workers SET boot=?,heartbeat=?,inventory=? WHERE id=?",(boot,self.clock(),canonical(inventory).decode(),w))
            self.event(c,"SESSION_OPEN",w,{"boot":boot})
            return {"status":row["status"]}

    def close_session(self,w,boot):
        with self.tx() as c:
            self._session(c,w,boot)
            if c.execute("SELECT 1 FROM reservations WHERE worker=? LIMIT 1",(w,)).fetchone():
                raise Conflict("active attempt prevents clean close")
            c.execute("UPDATE workers SET boot='idle',heartbeat=0 WHERE id=?",(w,))
            self.event(c,"SESSION_CLOSE",w,{})

    def reconcile(self,w,confirmed):
        if confirmed is not True:
            raise ContractError("explicit termination confirmation required")
        with self.tx() as c:
            self._reap(c)
            row=self._session(c,w,None)
            if row["status"] not in ("QUARANTINED","DRAIN"):
                raise Conflict("quarantine or drain worker before reconciliation")
            if c.execute("SELECT 1 FROM reservations WHERE worker=? LIMIT 1",(w,)).fetchone():
                raise Conflict("active reservations prevent reconciliation")
            c.execute("UPDATE workers SET status='ACTIVE',boot='idle',heartbeat=0 WHERE id=?",(w,))
            self.event(c,"OPERATOR_RECONCILE",w,{"operator_attested_termination":True})
            return "ACTIVE"

    def heartbeat(self,w,boot,inventory):
        self._inventory(inventory)
        with self.tx() as c:
            row=self._session(c,w,boot,active=True)
            if boot=="idle":raise Conflict("idle is not a session")
            c.execute("UPDATE workers SET heartbeat=?,inventory=? WHERE id=?",(self.clock(),canonical(inventory).decode(),w))

    def pause(self,paused):
        if type(paused) is not bool:
            raise ContractError("expected boolean")
        with self.tx() as c:
            c.execute("UPDATE settings SET value=? WHERE key='paused'",(str(int(paused)),))
            self.event(c,"PAUSE","scheduler",{"paused":paused})

    def _compatible_capacity(self,spec,inventory):
        req=spec["requirements"]
        if any(req[k] and inventory[k] not in req[k] for k in ("os","arch")):
            return False
        if not set(req["tags"]).issubset(inventory["tags"]):
            return False
        profile=spec["profile"]
        key=profile["id"]+":"+profile["version"]
        if key not in inventory["profiles"] or inventory.get("fingerprints",{}).get(key)!=self.fingerprints.get(key):
            return False
        return all(spec["resources"][k]<=inventory["capacity"][k] for k in RESOURCES)

    def _feasible(self,spec,inventory,reserved):
        return self._compatible_capacity(spec,inventory) and all(reserved[k]+spec["resources"][k]<=inventory["capacity"][k] and spec["resources"][k]<=inventory["available"][k] for k in RESOURCES)

    def claim(self,w,*,boot=None):
        with self.tx() as c:
            if self.integrity_fault:return None
            self._reap(c)
            row=c.execute("SELECT * FROM workers WHERE id=?",(w,)).fetchone()
            if boot is not None:
                self._session(c,w,boot,active=True)
                active=c.execute("SELECT attempts.*,jobs.spec FROM reservations JOIN attempts ON attempts.id=reservations.attempt JOIN jobs ON jobs.id=attempts.job WHERE reservations.worker=?",(w,)).fetchone()
                if active:
                    # Lost claim reply: return only an unstarted offer in this same
                    # authenticated session. Never extend its original deadline.
                    if active["state"]!="OFFERED" or row["status"] not in ("ACTIVE","DRAIN"):return None
                    spec=decoded(active["spec"])
                    return {"attempt":active["id"],"job":active["job"],"generation":active["generation"],"lease_ms":active["deadline"]-self.clock(),"spec":spec,"profile_fingerprint":self.fingerprints[spec["profile"]["id"]+":"+spec["profile"]["version"]],"resolved_inputs":self._inputs(c,active["job"])}
            if not row or row["boot"]=="idle" or row["status"]!="ACTIVE" or self.clock()-row["heartbeat"]>=self.freshness_ms:
                return None
            if c.execute("SELECT value FROM settings WHERE key='paused'").fetchone()[0]=="1":
                return None
            i=decoded(row["inventory"])
            sums=c.execute("SELECT COALESCE(SUM(cpu_slots),0),COALESCE(SUM(memory_mib),0),COALESCE(SUM(scratch_mib),0) FROM reservations WHERE worker=?",(w,)).fetchone()
            reserved=dict(zip(RESOURCES,sums))
            # Filter incompatible work before taking the bounded window. A
            # statically capable head job may temporarily hold younger allocations
            # while observed memory or scratch availability recovers.
            ready="(state='QUEUED' OR (state='RETRY_WAIT' AND EXISTS (SELECT 1 FROM retry_deadlines WHERE retry_deadlines.job=jobs.id AND deadline<=?)))"
            order=" ORDER BY (json_extract(spec,'$.priority')+MIN(200,MAX(0,(?-queued_ms)/1000))) DESC,seq,id"
            wall=self.wall();mono=self.clock()
            c.create_function("grid_feasible",1,lambda raw:int(self._feasible(decoded(raw),i,reserved)),deterministic=True)
            c.create_function("grid_compatible",1,lambda raw:int(self._compatible_capacity(decoded(raw),i)),deterministic=True)
            head=c.execute("SELECT seq,spec,queued_ms FROM jobs WHERE "+ready+" AND grid_compatible(spec)=1"+order+" LIMIT 1",(mono,wall)).fetchone()
            hold=head is not None and self.hold_wait_ms<=wall-head["queued_ms"]<self.hold_wait_ms+self.hold_ms and not self._feasible(decoded(head["spec"]),i,reserved)
            constraint=" AND seq<=?" if hold else ""
            args=(mono,head["seq"],wall) if hold else (mono,wall)
            jobs=c.execute("SELECT * FROM jobs WHERE "+ready+" AND grid_feasible(spec)=1"+constraint+order+" LIMIT 512",args).fetchall()
            for j in jobs:
                spec=decoded(j["spec"])
                if not self._feasible(spec,i,reserved):
                    continue
                a=uid()
                g=j["generation"]+1
                deadline=self.clock()+self.lease_ms
                c.execute("UPDATE jobs SET state='LEASED',generation=?,reason=NULL WHERE id=?",(g,j["id"]))
                c.execute("DELETE FROM retry_deadlines WHERE job=?",(j["id"],))
                c.execute("INSERT INTO attempts(id,job,worker,generation,state,deadline,wall_deadline) VALUES(?,?,?,?,?,?,?)",(a,j["id"],w,g,"OFFERED",deadline,self.wall()+self.lease_ms))
                c.execute("INSERT INTO attempt_times(attempt,offered_wall_ms) VALUES(?,?)",(a,self.wall()))
                c.execute("INSERT INTO reservations VALUES(?,?,?,?,?)",(a,w,*(spec["resources"][k] for k in RESOURCES)))
                self.event(c,"LEASE",j["id"],{"attempt":a,"generation":g,"worker":w})
                return {"attempt":a,"job":j["id"],"generation":g,"lease_ms":self.lease_ms,"spec":spec,"profile_fingerprint":self.fingerprints[spec["profile"]["id"]+":"+spec["profile"]["version"]],"resolved_inputs":self._inputs(c,j["id"])}
            return None

    def _inputs(self,c,j):
        return [dict(row) for row in c.execute("SELECT name,digest,size FROM resolved_inputs WHERE job=? ORDER BY name",(j,))]

    def import_blob(self,source,h,size):
        from .cas import put_stream,usage,path,verify
        sha(h);integer(size,0,1048576)
        with self.blob_lock:
            if path(self.root,h).exists():
                verify(self.root,h,size)
                actual=hashlib.sha256();left=size
                while left:
                    chunk=source.read(min(65536,left))
                    if not chunk or len(chunk)>left:raise ContractError("truncated import")
                    actual.update(chunk);left-=len(chunk)
                if actual.hexdigest()!=h:raise ContractError("import digest mismatch")
            else:
                if usage(self.root)+size>self.storage_quota_bytes:raise OverflowError("blob quota")
                put_stream(self.root,source,h,size)
            with self.tx() as c:
                c.execute("INSERT OR IGNORE INTO blobs VALUES(?,?)",(h,size))
                c.execute("INSERT OR IGNORE INTO imported_blobs VALUES(?,?)",(h,size))
                self.event(c,"INPUT_IMPORT",h,{"size":size})
            return {"digest":h,"size":size}

    def input_blob(self,w,a,g,h,*,boot):
        from .cas import verify
        sha(h)
        with self.connection() as c:
            row=self._owned(c,w,a,g,("STARTED",),boot)
            ref=c.execute("SELECT size FROM resolved_inputs WHERE job=? AND digest=?",(row["job"],h)).fetchone()
            if not ref:raise Conflict("input not authorized")
        return verify(self.root,h,ref["size"]),ref["size"]

    def _owned(self,c,w,a,g,states,boot=None):
        if boot is not None:self._session(c,w,boot,active=True)
        integer(g,1,2**31-1)
        row=c.execute("SELECT attempts.*,jobs.state AS job_state,jobs.spec,jobs.generation AS current_generation FROM attempts JOIN jobs ON jobs.id=attempts.job WHERE attempts.id=?",(a,)).fetchone()
        if not row or row["worker"]!=w or row["generation"]!=g or row["current_generation"]!=g or row["state"] not in states or self.clock()>=row["deadline"]:
            raise Conflict("stale or unauthorized attempt")
        return row

    def start(self,w,a,g,*,boot=None):
        with self.tx() as c:
            row=self._owned(c,w,a,g,("OFFERED","STARTED"),boot)
            if row["state"]=="STARTED":
                return {"lease_ms":row["deadline"]-self.clock()}
            start=self.clock()
            deadline=min(row["deadline"],start+decoded(row["spec"])["timeout_ms"])
            c.execute("UPDATE attempts SET state='STARTED',start_ms=?,deadline=?,wall_deadline=? WHERE id=?",(start,deadline,self.wall()+deadline-start,a))
            c.execute("UPDATE attempt_times SET started_wall_ms=? WHERE attempt=?",(self.wall(),a))
            c.execute("UPDATE jobs SET state='RUNNING' WHERE id=?",(row["job"],))
            self.event(c,"START",row["job"],{"attempt":a,"generation":g})
            return {"lease_ms":deadline-self.clock()}

    def renew(self,w,a,g,*,boot=None):
        with self.tx() as c:
            row=self._owned(c,w,a,g,("OFFERED","STARTED","CANCEL_REQUESTED"),boot)
            if row["state"]=="CANCEL_REQUESTED":
                return {"cancel":True}
            deadline=self.clock()+self.lease_ms
            if row["start_ms"] is not None:
                deadline=min(deadline,row["start_ms"]+decoded(row["spec"])["timeout_ms"])
            if deadline<=self.clock():
                return {"cancel":True}
            c.execute("UPDATE attempts SET deadline=?,wall_deadline=? WHERE id=?",(deadline,self.wall()+deadline-self.clock(),a))
            return {"cancel":False,"lease_ms":deadline-self.clock()}

    def _release(self,c,a):
        c.execute("UPDATE attempt_times SET finished_wall_ms=? WHERE attempt=?",(self.wall(),a))
        c.execute("DELETE FROM reservations WHERE attempt=?",(a,))

    def _retry_deadline(self,c,j,g):
        delay=min(60000,1000*2**max(0,g-1))
        c.execute("INSERT OR REPLACE INTO retry_deadlines VALUES(?,?)",(j,self.clock()+delay))
        c.execute("UPDATE jobs SET retry_ms=? WHERE id=?",(self.wall()+delay,j))

    def _expire(self,c,a,reason):
        j=c.execute("SELECT * FROM jobs WHERE id=?",(a["job"],)).fetchone()
        spec=decoded(j["spec"])
        if j["state"]=="CANCEL_REQUESTED":
            state,confirmed="CANCELED",0
        elif spec["retry_policy"]=="pure" and j["generation"]<spec["max_attempts"]:
            state,confirmed="RETRY_WAIT",None
        else:
            state,confirmed="FAILED",None
        retry=self.wall()+min(60000,1000*2**(j["generation"]-1))
        c.execute("UPDATE attempts SET state='EXPIRED',reason=? WHERE id=?",(reason,a["id"]))
        self._release(c,a["id"])
        c.execute("UPDATE workers SET status='QUARANTINED' WHERE id=? AND status!='REVOKED'",(a["worker"],))
        c.execute("UPDATE jobs SET state=?,reason=?,retry_ms=?,termination_confirmed=? WHERE id=?",(state,reason,retry,confirmed,j["id"]))
        if state=="RETRY_WAIT":self._retry_deadline(c,j["id"],j["generation"])
        self.event(c,"EXPIRE",j["id"],{"attempt":a["id"],"state":state,"reason":reason})
        self._propagate(c)

    def _reap(self,c):
        for a in c.execute("SELECT * FROM attempts WHERE state IN ('OFFERED','STARTED','CANCEL_REQUESTED') AND deadline<=?",(self.clock(),)).fetchall():
            self._expire(c,a,"LEASE_EXPIRED")

    def reap(self):
        with self.tx() as c:
            self._reap(c)

    def cancel(self,j):
        with self.tx() as c:
            row=c.execute("SELECT state FROM jobs WHERE id=?",(j,)).fetchone()
            if not row:
                raise KeyError(j)
            state=row["state"]
            if state in TERMINAL:
                raise Conflict("terminal job")
            if state=="CANCEL_REQUESTED":
                return state
            if state in ACTIVE:
                new="CANCEL_REQUESTED"
                c.execute("UPDATE attempts SET state='CANCEL_REQUESTED' WHERE job=? AND state IN ('OFFERED','STARTED')",(j,))
            else:
                new="CANCELED"
            unconfirmed=c.execute("SELECT 1 FROM attempts WHERE job=? AND state='EXPIRED' LIMIT 1",(j,)).fetchone()
            c.execute("UPDATE jobs SET state=?,termination_confirmed=? WHERE id=?",(new,int(not unconfirmed) if new=="CANCELED" else None,j))
            self.event(c,"CANCEL",j,{"state":new})
            self._propagate(c)
            return new

    def canceled(self,w,a,g,*,boot=None):
        with self.tx() as c:
            row=self._owned(c,w,a,g,("CANCEL_REQUESTED",),boot)
            c.execute("UPDATE attempts SET state='CANCELED' WHERE id=?",(a,))
            unconfirmed=c.execute("SELECT 1 FROM attempts WHERE job=? AND state='EXPIRED' LIMIT 1",(row["job"],)).fetchone()
            c.execute("UPDATE jobs SET state='CANCELED',termination_confirmed=? WHERE id=?",(int(not unconfirmed),row["job"]))
            self._release(c,a)
            self.event(c,"CANCELED",row["job"],{"attempt":a})
            self._propagate(c)

    def fail(self,w,a,g,reason,transient=False,*,boot=None):
        name(reason)
        if type(transient) is not bool:
            raise ContractError("invalid retry flag")
        if transient and reason not in ("LOCAL_ADMISSION","WORKER_STOPPED","IO_TEMPORARY","NETWORK_TEMPORARY"):
            raise ContractError("unapproved transient failure classification")
        with self.tx() as c:
            row=self._owned(c,w,a,g,("OFFERED","STARTED"),boot)
            spec=decoded(row["spec"])
            state="RETRY_WAIT" if transient and spec["retry_policy"]=="pure" and g<spec["max_attempts"] else "FAILED"
            c.execute("UPDATE attempts SET state='FAILED',reason=? WHERE id=?",(reason,a))
            c.execute("UPDATE jobs SET state=?,reason=?,retry_ms=? WHERE id=?",(state,reason,self.wall()+min(60000,1000*2**(g-1)),row["job"]))
            self._release(c,a)
            if state=="RETRY_WAIT":self._retry_deadline(c,row["job"],g)
            self.event(c,"FAIL",row["job"],{"attempt":a,"state":state,"reason":reason})
            self._propagate(c)

    def scrub(self):
        from .cas import verify
        with self.connection() as c:
            refs=c.execute("SELECT digest,size FROM refs UNION SELECT digest,size FROM imported_blobs UNION SELECT digest,size FROM resolved_inputs ORDER BY digest").fetchall()
        failures=[]
        for row in refs:
            try: verify(self.root,row["digest"],row["size"])
            except (OSError,ContractError): failures.append(row["digest"])
        self.integrity_fault=bool(failures)
        return {"checked":len(refs),"failures":failures,"ready":not failures}

    def record_log(self,w,a,g,text,*,boot=None):
        if type(text) is not str or len(text.encode("utf-8"))>8192:raise ContractError("log limit")
        # Strip control characters except the ordinary text separators.
        text="".join(ch for ch in text if ch in "\n\r\t" or ch.isprintable())
        with self.tx() as c:
            self._owned(c,w,a,g,("STARTED","CANCEL_REQUESTED"),boot)
            old=c.execute("SELECT text FROM attempt_logs WHERE attempt=?",(a,)).fetchone()
            if old and old[0]!=text:raise Conflict("different attempt log")
            if not old:
                used=c.execute("SELECT COALESCE(SUM(length(CAST(text AS BLOB))),0) FROM attempt_logs").fetchone()[0]
                if used+len(text.encode("utf-8"))>self.log_quota_bytes:raise OverflowError("retained log quota")
                c.execute("INSERT INTO attempt_logs VALUES(?,?)",(a,text))
        return {"bytes":len(text.encode("utf-8"))}

    def job_logs(self,j):
        self.get(j)
        with self.connection() as c:
            return [dict(row) for row in c.execute("SELECT attempts.generation,attempts.id AS attempt,attempts.state,COALESCE(attempt_logs.text,'') AS text FROM attempts LEFT JOIN attempt_logs ON attempts.id=attempt_logs.attempt WHERE job=? ORDER BY generation",(j,))]

    def stage(self,w,a,g,logical,data,*,boot=None):
        import io
        if type(data) is not bytes:raise ContractError("invalid blob")
        return self.stage_stream(w,a,g,logical,io.BytesIO(data),hashlib.sha256(data).hexdigest(),len(data),boot=boot)

    def stage_stream(self,w,a,g,logical,source,h,size,*,boot=None):
        from .cas import put_stream,path,usage,verify
        sha(h);integer(size,0,1048576)
        with self.blob_lock:
            with self.connection() as c:
                row=self._owned(c,w,a,g,("STARTED",),boot)
                output=decoded(row["spec"])["outputs"][0]
                if logical!=output["name"] or size>output["max_bytes"]:
                    raise ContractError("output contract violation")
                old=c.execute("SELECT digest,size FROM staged WHERE attempt=? AND name=?",(a,logical)).fetchone()
                if old and (old["digest"]!=h or old["size"]!=size):
                    raise Conflict("different staged result")
            # Deduplicated data still must be read and independently hashed.
            # Existing blob verification does not substitute for request-body validation.
            if path(self.root,h).exists():
                verify(self.root,h,size)
                digest=hashlib.sha256()
                remaining=size
                while remaining:
                    chunk=source.read(min(65536,remaining))
                    if not chunk or len(chunk)>remaining:raise ContractError("truncated blob")
                    digest.update(chunk);remaining-=len(chunk)
                if digest.hexdigest()!=h:raise ContractError("blob digest mismatch")
            else:
                if usage(self.root)+size>self.storage_quota_bytes:
                    raise OverflowError("blob storage quota")
                put_stream(self.root,source,h,size)
            with self.tx() as c:
                self._owned(c,w,a,g,("STARTED",),boot)
                c.execute("INSERT OR IGNORE INTO blobs VALUES(?,?)",(h,size))
                c.execute("INSERT OR IGNORE INTO staged VALUES(?,?,?,?)",(a,logical,h,size))
            return {"name":logical,"digest":h,"size":size}

    def gc_plan(self,grace_seconds=86400):
        """Read-only GC preview; retains accepted and live staged artifacts.
        No deletion is authorized by this operation.
        """
        integer(grace_seconds,3600,30*86400)
        from .cas import candidates
        with self.blob_lock:
            with self.connection() as c:
                protected={row[0] for row in c.execute("SELECT digest FROM refs UNION SELECT digest FROM imported_blobs UNION SELECT digest FROM resolved_inputs UNION SELECT staged.digest FROM staged JOIN attempts ON attempts.id=staged.attempt WHERE attempts.state IN ('OFFERED','STARTED','CANCEL_REQUESTED')")}
            return candidates(self.root,protected,self.wall()/1000-grace_seconds)

    def gc_collect(self,digests,confirmed,grace_seconds=86400):
        """Explicit bounded deletion of old, unreferenced CAS files only."""
        from .cas import path,unsafe
        if confirmed is not True:raise ContractError("explicit GC confirmation required")
        integer(grace_seconds,3600,30*86400)
        if type(digests) is not list or not 1<=len(digests)<=200 :raise ContractError("invalid GC selection")
        for h in digests:sha(h)
        if len(set(digests))!=len(digests):raise ContractError("duplicate GC selection")
        deleted=[];retained=[];cutoff=self.wall()/1000-grace_seconds
        with self.blob_lock:
            for h in digests:
                p=path(self.root,h)
                from .cas import safe_parent
                try:safe_parent(p)
                except ContractError:retained.append(h);continue
                if unsafe(p) or not p.is_file() or p.stat().st_mtime>cutoff:retained.append(h);continue
                with self.tx() as c:
                    keep=c.execute("SELECT digest FROM refs WHERE digest=? UNION SELECT digest FROM imported_blobs WHERE digest=? UNION SELECT digest FROM resolved_inputs WHERE digest=? UNION SELECT staged.digest FROM staged JOIN attempts ON attempts.id=staged.attempt WHERE staged.digest=? AND attempts.state IN ('OFFERED','STARTED','CANCEL_REQUESTED')",(h,h,h,h)).fetchone()
                    if keep:retained.append(h);continue
                    # Metadata first. A crash before unlink leaves an orphan, never a dangling reference.
                    c.execute("DELETE FROM staged WHERE digest=?",(h,))
                    c.execute("DELETE FROM blobs WHERE digest=?",(h,))
                    self.event(c,"GC_APPROVED",h,{})
                p.unlink()
                deleted.append(h)
        return {"deleted":deleted,"retained":retained}

    def storage_status(self):
        from .cas import usage
        with self.blob_lock:
            with self.connection() as c:
                log_bytes=c.execute("SELECT COALESCE(SUM(length(CAST(text AS BLOB))),0) FROM attempt_logs").fetchone()[0]
                db_bytes=c.execute("PRAGMA page_count").fetchone()[0]*c.execute("PRAGMA page_size").fetchone()[0]
                jobs=c.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
            wal=self.path.with_name(self.path.name+"-wal")
            try:wal_bytes=wal.stat().st_size
            except FileNotFoundError:wal_bytes=0
            return {"bytes":usage(self.root),"quota_bytes":self.storage_quota_bytes,"db_bytes":db_bytes,"db_quota_bytes":self.db_quota_bytes,"wal_bytes":wal_bytes,"log_bytes":log_bytes,"log_quota_bytes":self.log_quota_bytes,"retained_jobs":jobs,"max_total_jobs":self.max_total_jobs}

    def complete(self,w,a,g,manifest,*,boot=None):
        from .cas import verify
        integer(g,1,2**31-1)
        from .release_contract import output
        manifest=output(manifest)
        with self.connection() as c:
            if boot is not None:self._session(c,w,boot)
            previous=c.execute("SELECT * FROM attempts WHERE id=?",(a,)).fetchone()
            if previous and previous["worker"]==w and previous["generation"]==g and previous["state"]=="SUCCEEDED":
                receipt=decoded(previous["receipt"])
                if receipt["output"]!=manifest:
                    raise Conflict("different completion")
                verify(self.root,manifest["digest"],manifest["size"])
                return receipt
            self._owned(c,w,a,g,("STARTED",),boot)
        verify(self.root,manifest["digest"],manifest["size"])
        with self.tx() as c:
            if boot is not None:self._session(c,w,boot)
            previous=c.execute("SELECT * FROM attempts WHERE id=?",(a,)).fetchone()
            if previous and previous["worker"]==w and previous["generation"]==g and previous["state"]=="SUCCEEDED":
                receipt=decoded(previous["receipt"])
                if receipt["output"]!=manifest:
                    raise Conflict("different completion")
                return receipt
            row=self._owned(c,w,a,g,("STARTED",),boot)
            staged=c.execute("SELECT name,digest,size FROM staged WHERE attempt=?",(a,)).fetchone()
            if staged is None or dict(staged)!=manifest:
                raise Conflict("output not staged")
            spec=decoded(row["spec"])
            profile_key=spec["profile"]["id"]+":"+spec["profile"]["version"]
            receipt={"job":row["job"],"attempt":a,"generation":g,"spec_hash":digest(spec),"output":manifest,
                     "worker":w,"profile":spec["profile"],"profile_fingerprint":self.fingerprints[profile_key],
                     "inputs":self._inputs(c,row["job"]),"parameters_hash":digest(spec["parameters"]),
                     "accepted_wall_ms":self.wall(),"exit_status":0}
            times=c.execute("SELECT offered_wall_ms,started_wall_ms FROM attempt_times WHERE attempt=?",(a,)).fetchone()
            receipt["offered_wall_ms"]=times["offered_wall_ms"] if times else None
            receipt["started_wall_ms"]=times["started_wall_ms"] if times else None
            receipt["retry_history"]=[dict(t) for t in c.execute("SELECT generation,state,reason FROM attempts WHERE job=? AND generation<? ORDER BY generation",(row["job"],g))]
            worker_inventory=decoded(c.execute("SELECT inventory FROM workers WHERE id=?",(w,)).fetchone()[0])
            receipt["runtime"]={"os":worker_inventory["os"],"arch":worker_inventory["arch"]}
            raw=canonical(receipt).decode()
            c.execute("INSERT INTO refs VALUES(?,?,?,?)",(row["job"],manifest["name"],manifest["digest"],manifest["size"]))
            c.execute("UPDATE attempts SET state='SUCCEEDED',receipt=? WHERE id=?",(raw,a))
            c.execute("UPDATE jobs SET state='SUCCEEDED',receipt=? WHERE id=?",(raw,row["job"]))
            self._release(c,a)
            self.event(c,"COMPLETE",row["job"],{"attempt":a,"generation":g})
            self._propagate(c)
            return receipt
