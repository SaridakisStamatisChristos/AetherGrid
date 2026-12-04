"""Real subprocess and HTTPS loss; no reliance on a fabricated worker."""
import os
import subprocess
import sys
import threading
import time
import uuid
import json
from aethergrid.store import Store
from aethergrid.api import ApiServer
from aethergrid.tls import create_pki
from aethergrid.client import Client
from aethergrid.hardware import inventory
from aethergrid.worker import private_write
from aethergrid.domain import canonical,job

import pytest
import psutil

@pytest.mark.parametrize('fault',['kill','disconnect'])
def test_worker_death_fences_job(tmp_path,fault):
    pki=tmp_path/"pki";pin=create_pki(pki,"127.0.0.1")
    store=Store(tmp_path/"data",lease_ms=2500,freshness_ms=5000)
    server=ApiServer(("127.0.0.1",0),store,pki)
    admin=server.auth.initialize()
    thread=threading.Thread(target=server.serve_forever);thread.start()
    op=Client("127.0.0.1",server.server_port,pki/"ca.pem",pin,admin)
    proc=None
    serving=True
    try:
        root=tmp_path/"worker";root.mkdir()
        caps={"cpu_slots":1,"memory_mib":256,"scratch_mib":64}
        pair=op.call("/v1/enrollments",{"ttl_ms":60000})["token"]
        en=Client("127.0.0.1",server.server_port,pki/"ca.pem",pin,pair).call("/v1/workers/enroll",{"inventory":inventory(root,**caps),"boot":str(uuid.uuid4())})
        cfg=root/"worker.json"
        private_write(cfg,canonical({"host":"127.0.0.1","port":server.server_port,"ca":str(pki/"ca.pem"),"pin":pin,"credential":en["credential"],"boot":"enroll","worker":en["worker"],"caps":caps}))
        j=op.call("/v1/jobs",job(parameters={"seed":42,"start":0,"count":10000000}),key="loss")["job"]
        proc=subprocess.Popen([sys.executable,"-m","aethergrid.cli","worker","run","--config",str(cfg)])
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            if (root/"active-attempt.json").exists() and op.call("/v1/jobs/"+j)["state"]=="RUNNING":break
            assert proc.poll() is None
            time.sleep(.03)
        assert (root/"active-attempt.json").exists()
        row=op.call("/v1/jobs/"+j)
        assert row["state"]=="RUNNING"
        if fault=="kill":
            proc.kill();proc.wait(timeout=10)
        else:
            # Observe the actual child identity before taking the endpoint offline.
            parent=psutil.Process(proc.pid)
            until=time.monotonic()+3
            children=[]
            while time.monotonic()<until:
                children=parent.children()
                if children:break
                time.sleep(.02)
            assert children
            child=children[0]
            birth=child.create_time()
            server.shutdown();server.server_close();thread.join();serving=False
            until=time.monotonic()+8
            while time.monotonic()<until and (root/"active-attempt.json").exists():time.sleep(.05)
            assert not (root/"active-attempt.json").exists()
            # No PID-only assertion: match the observed process creation time.
            try:alive=child.is_running() and child.create_time()==birth and child.status()!=psutil.STATUS_ZOMBIE
            except psutil.NoSuchProcess:alive=False
            assert not alive
        deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            store.reap()
            if store.get(j)["state"]=="RETRY_WAIT":break
            time.sleep(.05)
        row=store.get(j)
        assert row["state"]=="RETRY_WAIT" and row["attempts"][0]["state"]=="EXPIRED"
        assert store.list_workers()[0]["status"]=="QUARANTINED"
        # Journal intentionally remains: process death alone is not proof of tree termination.
        assert (root/"active-attempt.json").exists()==(fault=="kill")
    finally:
        if proc is not None and proc.poll() is None:proc.kill();proc.wait(timeout=10)
        if serving:server.shutdown();server.server_close();thread.join()
        store.close()
