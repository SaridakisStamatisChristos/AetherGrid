"""Measured process-level capacity baseline, not a physical LAN benchmark."""
import hashlib,io,json,os,platform,statistics,struct,subprocess,sys,tempfile,threading,time
from pathlib import Path
import psutil
from aethergrid.store import Store
from aethergrid.domain import job,canonical
from aethergrid.api import ApiServer
from aethergrid.tls import create_pki
from aethergrid.client import Client
from aethergrid.hardware import inventory,sensors
from aethergrid.worker import private_write

def stats(values):
    ordered=sorted(values)
    return {"n":len(ordered),"p50_ms":statistics.median(ordered),"p95_ms":ordered[min(len(ordered)-1,int(.95*len(ordered)))],"max_ms":max(ordered)}

def bytes_used(root):return sum(p.stat().st_size for p in root.rglob("*") if p.is_file())

def queue_case(root,n):
    s=Store(root,max_pending_jobs=n)
    try:
        w=s.register(inventory(root,cpu_slots=1,memory_mib=256,scratch_mib=64),"benchmark")
        assert s.list_workers()[0]["inventory"]["available"]["cpu_slots"]>=1
        submit=[]
        for i in range(n):
            t=time.perf_counter();s.submit(job(parameters={"seed":42,"start":i,"count":1}),f"bench-{i}")
            submit.append((time.perf_counter()-t)*1000)
        claim=[];complete=[]
        for i in range(min(100,n)):
            if i%10==0:s.heartbeat(w,"benchmark",inventory(root,cpu_slots=1,memory_mib=256,scratch_mib=64))
            t=time.perf_counter();a=s.claim(w);claim.append((time.perf_counter()-t)*1000)
            assert a is not None
            s.start(w,a["attempt"],1);m=s.stage(w,a["attempt"],1,"result.json",b"{}")
            t=time.perf_counter();s.complete(w,a["attempt"],1,m);complete.append((time.perf_counter()-t)*1000)
        assert s.metrics()["jobs"]["SUCCEEDED"]==min(100,n)
        return {"queue_size":n,"submit":stats(submit),"claim":stats(claim),"complete":stats(complete),"drained_sample":min(100,n),"rss_bytes":psutil.Process().memory_info().rss,"data_bytes":bytes_used(root)}
    finally:s.close()

def actual_case(root,workers):
    pki=root/"pki";pin=create_pki(pki,"127.0.0.1")
    s=Store(root/"coordinator");server=ApiServer(("127.0.0.1",0),s,pki)
    admin=server.auth.initialize();thread=threading.Thread(target=server.serve_forever);thread.start()
    op=Client("127.0.0.1",server.server_port,pki/"ca.pem",pin,admin)
    processes=[];rss=[];overlap=False
    try:
        for i in range(workers):
            directory=root/f"node-{i}";directory.mkdir()
            caps={"cpu_slots":1,"memory_mib":256,"scratch_mib":64}
            pair=op.call("/v1/enrollments",{"ttl_ms":60000})["token"]
            en=Client(op.host,op.port,pki/"ca.pem",pin,pair).call("/v1/workers/enroll",{"inventory":inventory(directory,**caps),"boot":"enroll"})
            private_write(directory/"worker.json",canonical({"host":op.host,"port":op.port,"ca":str(pki/"ca.pem"),"pin":pin,"credential":en["credential"],"boot":"enroll","worker":en["worker"],"caps":caps}))
            processes.append(subprocess.Popen([sys.executable,"-m","aethergrid.cli","worker","run","--config",str(directory/"worker.json")]))
        until=time.monotonic()+15
        while time.monotonic()<until:
            if op.call("/v1/metrics")["fresh_workers"]==workers:break
            time.sleep(.1)
        assert op.call("/v1/metrics")["fresh_workers"]==workers
        idle=[psutil.Process(p.pid).memory_info().rss for p in processes]
        spec={"seed":42,"count":800000,"shard_size":50000}
        t=time.perf_counter();ex=op.call("/v1/experiments",spec);submission=(time.perf_counter()-t)*1000
        identity=ex["manifest"]["id"];end=time.monotonic()+120
        peak=0
        while time.monotonic()<end:
            ex=op.call("/v1/experiments/"+identity)
            active=sum(x["state"]=="RUNNING" for x in ex["jobs"].values())
            peak=max(peak,active)
            for p in processes:
                assert p.poll() is None
                rss.append(psutil.Process(p.pid).memory_info().rss)
            if ex["state"] in ("SUCCEEDED","FAILED","CANCELED"):break
            time.sleep(.04)
        elapsed=time.perf_counter()-t
        assert ex["state"]=="SUCCEEDED"
        sink=io.BytesIO();op.download(ex["jobs"]["reduce"]["receipt"]["output"]["digest"],sink);result=json.loads(sink.getvalue())
        # Exact independent oracle.
        hits=0
        for i in range(spec["count"]):
            a,b=[int.from_bytes(hashlib.sha256(b"aethergrid-sha256-v1\0"+struct.pack(">QQI",42,i,k)).digest()[:8],"big") for k in (0,1)]
            hits+=a*a+b*b<2**128
        assert result["count"]==spec["count"] and result["hits"]==hits
        receipt=ex["jobs"]["reduce"]["receipt"]
        payload_bytes=sum(x["receipt"]["output"]["size"] for x in ex["jobs"].values())
        # Real grid-search sweep, separate from the timed pi baseline.
        gridids=[op.call("/v1/jobs",job("grid_search",{"start":a,"count":10000,"target":12345}),key=f"grid-{a}")["job"] for a in range(0,40000,10000)]
        end=time.monotonic()+30
        while time.monotonic()<end:
            rows=[op.call("/v1/jobs/"+j) for j in gridids]
            if all(x["state"]=="SUCCEEDED" for x in rows):break
            time.sleep(.1)
        assert all(x["state"]=="SUCCEEDED" for x in rows)
        results=[]
        for x in rows:
            sink=io.BytesIO();op.download(x["receipt"]["output"]["digest"],sink);results.append(json.loads(sink.getvalue()))
        assert min(results,key=lambda x:(x["score"],x["index"]))=={"index":12345,"score":0}
        return {"workers":workers,"mode":"same-host worker processes over verified TLS","spec":spec,"submission_ms":submission,"elapsed_s":elapsed,"peak_observed_running":peak,"distinct_workers":len({x["receipt"]["worker"] for x in ex["jobs"].values()}),"result":result,"artifact_bytes":payload_bytes,"idle_worker_rss_bytes":idle,"peak_sampled_worker_rss_bytes":max(rss),"coordinator_process_rss_bytes":psutil.Process().memory_info().rss,"data_bytes":bytes_used(root)}
    finally:
        for p in processes:
            if p.poll() is None:p.terminate()
        for p in processes:
            try:p.wait(timeout=5)
            except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
        server.shutdown();server.server_close();thread.join();s.close()

def transfer_case(root):
    from aethergrid.cas import put_stream,verify
    raw=b"x"*1048576;times=[];reads=[]
    for i in range(5):
        data=bytes([i])*len(raw);h=hashlib.sha256(data).hexdigest()
        t=time.perf_counter();put_stream(root,io.BytesIO(data),h,len(data));times.append((time.perf_counter()-t)*1000)
        t=time.perf_counter();verify(root,h,len(data));reads.append((time.perf_counter()-t)*1000)
    return {"bytes_per_blob":len(raw),"local_cas_write":stats(times),"local_cas_verify":stats(reads)}

def main():
    out=Path("evidence/benchmark");out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);report={"sha":os.environ.get("GITHUB_SHA"),"platform":platform.platform(),"python":sys.version,"hardware":sensors(root),"queue":[],"workers":[]}
        for n in (100,1000,10000):
            print("Queue",n,flush=True)
            report["queue"].append(queue_case(root/f"queue-{n}",n))
        for workers in (1,2,4):
            for rep in range(2):
                print("Workers",workers,"rep",rep,flush=True)
                report["workers"].append(actual_case(root/f"workers-{workers}-{rep}",workers))
        first=report["workers"][0]["result"]
        assert all(x["result"]==first for x in report["workers"])
        report["transfer"]=transfer_case(root)
        report["limitations"]=["Queue cases sample first 100 claims/completions, not full 10000-job drain.","Two repetitions per process count; no speedup claim.","RSS sampled from process only, not summed child tree.","No physical LAN or GPU measurement."]
        (out/"capacity.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
        print(json.dumps(report,indent=2))
if __name__=="__main__":main()
