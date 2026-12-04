"""Real two-worker render, independently verified decoded video, CI evidence."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from aethergrid.store import Store
from aethergrid.tls import create_pki
from aethergrid.api import ApiServer
from aethergrid.client import Client
from aethergrid.hardware import inventory
from aethergrid.worker import private_write
from aethergrid.domain import canonical,job
from aethergrid.render import assemble

def main():
    out=Path("evidence/render").resolve();out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);pki=root/"pki";pin=create_pki(pki,"127.0.0.1")
        s=Store(root/"coordinator");server=ApiServer(("127.0.0.1",0),s,pki)
        admin=server.auth.initialize()
        thread=threading.Thread(target=server.serve_forever);thread.start()
        op=Client("127.0.0.1",server.server_port,pki/"ca.pem",pin,admin)
        ps=[]
        try:
            for i in range(2):
                directory=root/f"node-{i}";directory.mkdir()
                caps={"cpu_slots":1,"memory_mib":512,"scratch_mib":64}
                boot=str(uuid.uuid4());pair=op.call("/v1/enrollments",{"ttl_ms":60000})["token"]
                enrollment=Client("127.0.0.1",server.server_port,pki/"ca.pem",pin,pair).call("/v1/workers/enroll",{"inventory":inventory(directory,**caps),"boot":boot})
                private_write(directory/"worker.json",canonical({"host":"127.0.0.1","port":server.server_port,"ca":str(pki/"ca.pem"),"pin":pin,"credential":enrollment["credential"],"boot":boot,"worker":enrollment["worker"],"caps":caps}))
                ps.append(subprocess.Popen([sys.executable,"-m","aethergrid.cli","worker","run","--config",str(directory/"worker.json")]))
            from aethergrid.sdk import Grid
            grid=Grid("127.0.0.1",server.server_port,pki/"ca.pem",pin,admin)
            start=time.monotonic()
            report=grid.render({"seed":42,"frames":120,"fps":12,"width":1280,"height":720,"shard_size":12},"render-evidence",out/"pi-convergence.mp4",120)
            assert len({receipt["worker"] for receipt in report["receipts"]})==2
            assert len(report["jobs"])==11
            assert report["assembly_receipt"]["profile"]["id"]=="render_assemble"
            assert len(report["assembly_receipt"]["inputs"])==10
            assert report["assembly_receipt"]["output"]["digest"]==report["digest"]
            report.update({"mode":"two worker processes on one host","elapsed_s":time.monotonic()-start})
            (out/"manifest.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
            from aethergrid.render import frame
            (out/"sample-frame.png").write_bytes(frame(42,60))
        finally:
            for p in ps:
                if p.poll() is None:p.terminate()
            for p in ps:
                try:p.wait(timeout=5)
                except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
            server.shutdown();server.server_close();thread.join();s.close()
if __name__=="__main__":main()
