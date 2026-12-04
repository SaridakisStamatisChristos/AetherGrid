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
            start=time.monotonic()
            ids=[op.call("/v1/jobs",job(profile="render_frames",parameters={"seed":42,"start":i,"count":12},resources={"cpu_slots":1,"memory_mib":256,"scratch_mib":64},outputs=[{"name":"frames.zip","max_bytes":1048576}]),key=f"render-{i}")["job"] for i in range(0,120,12)]
            until=time.monotonic()+120
            while time.monotonic()<until:
                rows=[op.call("/v1/jobs/"+j) for j in ids]
                if all(row["state"]=="SUCCEEDED" for row in rows):break
                if any(row["state"] in ("FAILED","CANCELED") for row in rows):raise RuntimeError("render worker failed")
                time.sleep(.2)
            assert all(row["state"]=="SUCCEEDED" for row in rows)
            assert len({row["attempts"][0]["worker"] for row in rows})==2
            chunks=[]
            for row in rows:
                h=row["receipt"]["output"]["digest"]
                data=base64.b64decode(op.call("/v1/artifacts/"+h)["base64"])
                assert hashlib.sha256(data).hexdigest()==h
                chunks.append(data)
            report=assemble(chunks,42,out/"pi-convergence.mp4")
            report.update({"mode":"two worker processes on one host","elapsed_s":time.monotonic()-start,"artifact_bytes":sum(map(len,chunks)),"jobs":ids})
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
