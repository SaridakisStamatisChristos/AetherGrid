"""Stable v1 operator SDK. All operations use verified HTTPS; no remote code execution."""
import hashlib
import io
import json
import time
from pathlib import Path
from .client import Client
from .domain import validate_job,identifier,sha,name,job,ContractError

class Grid:
    def __init__(self,host,port,ca,pin,credential):
        self.client=Client(host,port,ca,pin,credential)
    def import_file(self,path):
        with Path(path).open("rb") as file:
            h=hashlib.file_digest(file,"sha256").hexdigest()
            file.seek(0,2);size=file.tell();file.seek(0)
            return self.client.upload("/v1/inputs",file,None,h,size)
    def submit(self,spec,key):
        return self.client.call("/v1/jobs",validate_job(spec),key=name(key))["job"]
    def workflow(self,nodes,key):
        return self.client.call("/v1/workflows",{"nodes":nodes},key=name(key))
    def status(self,job_id):
        return self.client.call("/v1/jobs/"+identifier(job_id))
    def wait(self,job_id,timeout=120):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            row=self.status(job_id)
            if row["state"] in ("SUCCEEDED","FAILED","CANCELED"):return row
            time.sleep(.2)
        raise TimeoutError("job remains durable; wait timed out")
    def cancel(self,job_id):
        return self.client.call("/v1/jobs/"+identifier(job_id)+"/cancel",{})
    def experiment(self,spec):
        return self.client.call("/v1/experiments",spec)
    def experiment_status(self,identity):
        return self.client.call("/v1/experiments/"+sha(identity))
    def result(self,job_id):
        row=self.status(job_id)
        if row["state"]!="SUCCEEDED":raise ContractError("result not accepted")
        out=row["receipt"]["output"];sink=io.BytesIO()
        if self.client.download(out["digest"],sink)!=out["size"]:raise ContractError("receipt size mismatch")
        return sink.getvalue()
    def transform(self,path,operation,key):
        imported=self.import_file(path)
        return self.submit(job("file_transform",{"operation":operation},inputs=[{"name":"input.bin",**imported}]),key)

    def render(self,spec,key,output,timeout=180):
        from .domain import fields,integer
        from .render import verify_video,FRAMES,FPS,WIDTH,HEIGHT
        fields(spec,("seed","frames","fps","width","height","shard_size"))
        seed=integer(spec["seed"],0,2**64-1)
        for k,expected in (("frames",FRAMES),("fps",FPS),("width",WIDTH),("height",HEIGHT)):
            integer(spec[k],expected,expected)
        size=integer(spec["shard_size"],1,12)
        output=Path(output)
        if output.exists():raise FileExistsError("output exists")
        import shutil
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):raise RuntimeError("install FFmpeg and ffprobe locally")
        nodes=[{"name":f"frame-{i:06d}","spec":job("render_frames",{"seed":seed,"start":i,"count":min(size,FRAMES-i)},resources={"cpu_slots":1,"memory_mib":256,"scratch_mib":64}),"after":[]} for i in range(0,FRAMES,size)]
        import uuid
        labels=[n["name"] for n in nodes]
        deps=[str(uuid.uuid4()) for _ in labels]
        reducer=job("render_assemble",{"seed":seed,"chunks":len(labels)},dependencies=deps,inputs=[{"name":f"chunk-{i}.zip","job":dep,"output":"frames.zip"} for i,dep in enumerate(deps)],resources={"cpu_slots":1,"memory_mib":384,"scratch_mib":64},timeout_ms=180000)
        reducer["dependencies"]=[]
        reducer["inputs"]=[{"name":f"chunk-{i}.zip","node":label,"output":"frames.zip"} for i,label in enumerate(labels)]
        nodes.append({"name":"assemble","spec":reducer,"after":labels})
        wf=self.workflow(nodes,key)
        end=time.monotonic()+timeout
        row=self.wait(wf["jobs"]["assemble"],max(0,end-time.monotonic()))
        if row["state"]!="SUCCEEDED":raise RuntimeError("render assembly failed: "+wf["jobs"]["assemble"])
        # Download to a private temporary path; only publish after independent
        # validation of the accepted MP4's decoded frame sequence.
        import tempfile,os
        output=Path(output)
        with tempfile.TemporaryDirectory(prefix=".grid-render-verify-",dir=output.parent) as tmp:
            candidate=Path(tmp)/"candidate.mp4"
            self.download(row["receipt"]["output"]["digest"],candidate)
            report=verify_video(candidate,seed)
            os.link(candidate,output)
        receipts=[self.status(wf["jobs"][label])["receipt"] for label in labels]
        report.update({"workflow":wf["id"],"jobs":wf["jobs"],"receipts":receipts,"assembly_receipt":row["receipt"],"artifact_bytes":sum(x["output"]["size"] for x in receipts)})
        return report

    def jobs(self,after=0,limit=100,state=None,search=None):
        from urllib.parse import urlencode
        params={k:v for k,v in {"after":after,"limit":limit,"state":state,"search":search}.items() if v is not None}
        return self.client.call("/v1/jobs?"+urlencode(params))
    def clone(self,job_id,key):
        return self.client.call("/v1/jobs/"+identifier(job_id)+"/clone",{},key=name(key))["job"]
    def diagnostics(self,job_id):
        return self.client.call("/v1/jobs/"+identifier(job_id)+"/diagnostics")
    def metrics(self):
        return self.client.call("/v1/metrics")

    def logs(self,job_id):
        return self.client.call("/v1/jobs/"+identifier(job_id)+"/logs")

    def workers(self):
        return self.client.call("/v1/workers")
    def worker_control(self,worker_id,action,*,confirmed=False):
        if action not in ("drain","resume","revoke","quarantine","reconcile"):raise ContractError("unknown control")
        return self.client.call("/v1/workers/"+identifier(worker_id)+"/"+action,{"confirmed":confirmed} if action=="reconcile" else {})
    def pause(self,paused:bool):
        if type(paused) is not bool:raise ContractError("pause must be boolean")
        return self.client.call("/v1/scheduler/"+("pause" if paused else "resume"),{})
    def ready(self):
        return self.client.call("/v1/ready")
    def enrollment(self,ttl_ms:int=600000):
        return self.client.call("/v1/enrollments",{"ttl_ms":ttl_ms})
    def profiles(self):
        return self.client.call("/v1/profiles")
    def experiments(self):
        return self.client.call("/v1/experiments")
    def preview(self,spec):
        return self.client.call("/v1/experiments/preview",spec)
    def workflow_status(self,wid):
        return self.client.call("/v1/workflows/"+identifier(wid))
    def workflows(self,after:int=0,limit:int=100):
        return self.client.call(f"/v1/workflows?after={after}&limit={limit}")
    def artifacts(self,after:str="",limit:int=100):
        from urllib.parse import urlencode
        return self.client.call("/v1/artifacts?"+urlencode({"limit":limit,**({"after":sha(after)} if after else {})}))
    def download(self,digest,path):
        import os,tempfile
        dest=Path(path)
        if dest.exists():raise FileExistsError("output exists")
        fd,tmp=tempfile.mkstemp(prefix=".grid-download-",dir=dest.parent)
        try:
            with os.fdopen(fd,"wb") as file:
                size=self.client.download(sha(digest),file)
                file.flush();os.fsync(file.fileno())
            os.link(tmp,dest)
            return {"digest":digest,"bytes":size}
        finally:os.unlink(tmp)
    def storage(self):
        return self.client.call("/v1/storage")
    def gc_plan(self):
        return self.client.call("/v1/storage/gc-plan")
    def gc_collect(self,digests,*,confirmed:bool=False):
        if confirmed is not True:raise ContractError("explicit GC confirmation required")
        return self.client.call("/v1/storage/gc",{"digests":digests,"confirmed":True})
    def events(self,after:int=0,limit:int=100):
        return self.client.call(f"/v1/events?after={after}&limit={limit}")
