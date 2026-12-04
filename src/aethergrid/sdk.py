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
            size=file.tell();file.seek(0,2);size=file.tell();file.seek(0)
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
