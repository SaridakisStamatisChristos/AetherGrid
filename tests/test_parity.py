import os,subprocess,sys,json,hashlib
from pathlib import Path
from aethergrid.sdk import Grid
from aethergrid.domain import job
from test_tls_api import live
from test_release_faults import config

def test_installed_cli_full_job_and_sdk_surfaces(live,tmp_path):
    factory,admin,store=live;op=factory(admin);grid=Grid.__new__(Grid);grid.client=op
    ca=tmp_path/"pki"/"ca.pem"
    cfg=config(op,factory,tmp_path/"node",ca)
    env={**os.environ,"AETHERGRID_TOKEN":admin}
    net=["--ca",str(ca),"--fingerprint",op.pin,"--port",str(op.port)]
    def cli(*args,code=0):
        proc=subprocess.run([sys.executable,"-I","-m","aethergrid.cli",*args,*net],env=env,capture_output=True,text=True,timeout=30)
        assert proc.returncode==code,proc.stderr
        assert admin not in proc.stdout and admin not in proc.stderr
        return json.loads(proc.stdout) if proc.stdout else None
    spec=tmp_path/"job.json";spec.write_text(json.dumps(job()),encoding="utf-8")
    j=cli("job","submit",str(spec),"--key","blackbox")["job"]
    assert cli("job","status",j)["state"]=="QUEUED"
    proc=subprocess.run([sys.executable,"-I","-m","aethergrid.cli","worker","run","--once","--config",str(cfg)],timeout=30)
    assert proc.returncode==0
    done=cli("job","wait",j);h=done["receipt"]["output"]["digest"]
    assert done["receipt"]["started_wall_ms"] is not None
    output=tmp_path/"result.json"
    assert cli("artifact","fetch",h,"--out",str(output))["digest"]==h
    assert hashlib.sha256(output.read_bytes()).hexdigest()==h
    assert cli("artifact","list")[0]["output_refs"]==1
    assert grid.artifacts()==cli("artifact","list")
    assert grid.ready()["ready"] and grid.events()
    assert grid.profiles() and grid.workers()
    nodes={"nodes":[{"name":"first","spec":job(),"after":[]}]}
    manifest=tmp_path/"dag.json";manifest.write_text(json.dumps(nodes),encoding="utf-8")
    wf=cli("workflow","submit",str(manifest),"--key","blackbox-wf")
    assert grid.workflow_status(wf["id"])==cli("workflow","status",wf["id"])
    queued=wf["jobs"]["first"]
    assert cli("job","cancel",queued)["state"]=="CANCELED"
    assert cli("job","wait",queued,code=3)["state"]=="CANCELED"
    assert grid.storage()["retained_jobs"]==2
