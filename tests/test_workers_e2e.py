"""Actual TLS server and two separately launched worker processes."""
import json
import subprocess
import sys
import threading
import uuid
import base64
import hashlib
from aethergrid.store import Store
from aethergrid.tls import create_pki
from aethergrid.api import ApiServer
from aethergrid.client import Client
from aethergrid.hardware import inventory
from aethergrid.worker import private_write
from aethergrid.domain import canonical,job
from aethergrid.science import reduce_pi,partition,pi

def test_two_workers(tmp_path):
    pki=tmp_path/"pki";pin=create_pki(pki,"127.0.0.1")
    store=Store(tmp_path/"data")
    server=ApiServer(("127.0.0.1",0),store,pki)
    admin=server.auth.initialize()
    thread=threading.Thread(target=server.serve_forever);thread.start()
    op=Client("127.0.0.1",server.server_port,pki/"ca.pem",pin,admin)
    processes=[]
    try:
        for i in range(2):
            root=tmp_path/f"worker-{i}";root.mkdir()
            caps={"cpu_slots":1,"memory_mib":256,"scratch_mib":64}
            inv=inventory(root,**caps)
            assert all(inv["available"][k]>=v for k,v in {"cpu_slots":1,"memory_mib":128,"scratch_mib":64}.items())
            boot=str(uuid.uuid4())
            pair=op.call("/v1/enrollments",{"ttl_ms":60000})["token"]
            enrollment=Client("127.0.0.1",server.server_port,pki/"ca.pem",pin,pair).call("/v1/workers/enroll",{"inventory":inv,"boot":boot})
            cfg={"host":"127.0.0.1","port":server.server_port,"ca":str(pki/"ca.pem"),"pin":pin,"credential":enrollment["credential"],"boot":boot,"worker":enrollment["worker"],"caps":caps}
            private_write(root/"worker.json",canonical(cfg))
        plan=partition(20000,10000)
        ids=[op.call("/v1/jobs",job(parameters={"seed":42,"start":a,"count":b-a}),key=f"shard-{i}")["job"] for i,(a,b) in enumerate(plan)]
        for i in range(2):
            processes.append(subprocess.Popen([sys.executable,"-m","aethergrid.cli","worker","run","--once","--config",str(tmp_path/f"worker-{i}"/"worker.json")]))
        for p in processes:assert p.wait(timeout=45)==0
        rows=[op.call("/v1/jobs/"+j) for j in ids]
        assert all(r["state"]=="SUCCEEDED" for r in rows)
        assert len({r["attempts"][0]["worker"] for r in rows})==2
        results=[]
        for r in rows:
            h=r["receipt"]["output"]["digest"]
            data=base64.b64decode(op.call("/v1/artifacts/"+h)["base64"])
            assert hashlib.sha256(data).hexdigest()==h
            results.append(json.loads(data))
        assert reduce_pi(42,20000,plan,results)["hits"]==pi({"seed":42,"start":0,"count":20000})["hits"]
    finally:
        for p in processes:
            if p.poll() is None:p.kill();p.wait(timeout=5)
        server.shutdown();server.server_close();thread.join();store.close()
