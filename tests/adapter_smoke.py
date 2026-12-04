"""Real installed external fixture, explicitly approved separately on each node."""
import hashlib,io,subprocess,sys,threading,tempfile
from pathlib import Path
from aethergrid.store import Store
from aethergrid.api import ApiServer
from aethergrid.client import Client
from aethergrid.tls import create_pki
from aethergrid.domain import job,canonical
from aethergrid.worker import private_write
from aethergrid.hardware import inventory
from aethergrid.profiles import installed_profiles,approve_fixture

def main():
    with tempfile.TemporaryDirectory(prefix="grid adapter é ") as td:
        root=Path(td);data=root/"data";data.mkdir()
        node=root/"worker";node.mkdir()
        assert "adapter_fixture:1" not in installed_profiles(data)
        approve_fixture(data);approve_fixture(node)
        assert installed_profiles(data)["adapter_fixture:1"]==installed_profiles(node)["adapter_fixture:1"]
        pki=root/"pki";pin=create_pki(pki,"127.0.0.1")
        s=Store(data);server=ApiServer(("127.0.0.1",0),s,pki);admin=server.auth.initialize()
        thread=threading.Thread(target=server.serve_forever);thread.start()
        def client(token):return Client("127.0.0.1",server.server_port,pki/"ca.pem",pin,token)
        op=client(admin)
        try:
            caps={"cpu_slots":1,"memory_mib":256,"scratch_mib":64}
            pair=op.call("/v1/enrollments",{"ttl_ms":60000})["token"]
            inv=inventory(node,**caps)
            en=client(pair).call("/v1/workers/enroll",{"inventory":inv,"boot":"enroll"})
            cfg=node/"worker.json"
            private_write(cfg,canonical({"host":op.host,"port":op.port,"ca":str(pki/"ca.pem"),"pin":pin,"credential":en["credential"],"boot":"enroll","worker":en["worker"],"caps":caps}))
            raw=bytes(range(256));h=hashlib.sha256(raw).hexdigest()
            imported=op.upload("/v1/inputs",io.BytesIO(raw),None,h,len(raw))
            j=op.call("/v1/jobs",job("adapter_fixture",{"operation":"xor_a5"},inputs=[{"name":"input.bin",**imported}]),key="external-fixture")["job"]
            subprocess.run([sys.executable,"-m","aethergrid.cli","worker","run","--once","--config",str(cfg)],check=True,timeout=30)
            row=op.call("/v1/jobs/"+j);assert row["state"]=="SUCCEEDED"
            sink=io.BytesIO();op.download(row["receipt"]["output"]["digest"],sink)
            assert sink.getvalue()==bytes(x^165 for x in raw)
            assert row["receipt"]["profile_fingerprint"]==installed_profiles(node)["adapter_fixture:1"]
            # Revise the local approval record, not the job. Mismatches fail closed.
            from aethergrid.private_files import write_private
            (node/"approved-fixture.json").unlink()
            write_private(node/"approved-fixture.json",canonical({"profile":"adapter_fixture:1","fingerprint":"0"*64}))
            assert "adapter_fixture:1" not in installed_profiles(node)
            print("External fixture installed, locally approved, executed and verified")
        finally:server.shutdown();server.server_close();thread.join();s.close()
if __name__=="__main__":main()
