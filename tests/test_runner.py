import json
import os
import sys
import time
from aethergrid.domain import canonical,job
from aethergrid.runner import launch,Guard

def test_actual_child(tmp_path):
    (tmp_path/"spec.json").write_bytes(canonical(job()))
    child=launch([sys.executable,"-I","-m","aethergrid.child",str(os.getpid())],tmp_path)
    deadline=time.monotonic()+10
    try:
        while child.poll() is None and time.monotonic()<deadline: time.sleep(.02)
        assert child.poll()==0
        assert json.loads((tmp_path/"result.json").read_bytes())["count"]==100
    finally: child.finish()

def test_watchdog_real_process(tmp_path):
    child=launch([sys.executable,"-I","-c","import time; time.sleep(60)"],tmp_path)
    guard=Guard(child,time.monotonic()+.2,tmp_path,{"memory_mib":512,"scratch_mib":64})
    try:
        until=time.monotonic()+8
        while child.poll() is None and time.monotonic()<until: time.sleep(.05)
        assert child.poll() is not None
        assert guard.reason=="LEASE_TIMEOUT"
    finally: guard.close()

def test_owned_grandchild_tree(tmp_path):
    import psutil
    # Fixed local test fixture; no submitted executable or command.
    fixture=tmp_path/"tree.py"
    fixture.write_text(
        "import os, signal, subprocess, sys, time\n"
        "from pathlib import Path\n"
        "p=subprocess.Popen([sys.executable,'-I','-c','import time; time.sleep(60)'])\n"
        "def stop(*args):\n"
        "    p.wait(timeout=3)\n"
        "    sys.exit(0)\n"
        "signal.signal(signal.SIGTERM,stop)\n"
        "Path('grandchild.pid').write_text(str(p.pid))\n"
        "while True: time.sleep(0.1)\n",encoding="utf-8")
    child=launch([sys.executable,"-I",str(fixture)],tmp_path)
    marker=tmp_path/"grandchild.pid"
    try:
        until=time.monotonic()+10
        while time.monotonic()<until and not marker.exists():time.sleep(.03)
        assert marker.exists()
        pid=int(marker.read_text())
        observed=psutil.Process(pid)
        identity=observed.create_time()
        assert observed.is_running()
        child.terminate_tree()
        until=time.monotonic()+5
        while time.monotonic()<until:
            try:alive=observed.is_running() and observed.create_time()==identity and observed.status()!=psutil.STATUS_ZOMBIE
            except psutil.NoSuchProcess:alive=False
            if not alive:break
            time.sleep(.03)
        assert not alive
        assert child.poll() is not None
    finally:child.finish()

def test_native_output_is_drained_and_bounded(tmp_path):
    code="import os; os.write(1,b'OUT'+b'x'*300000); os.write(2,b'ERR'+b'y'*300000)"
    child=launch([sys.executable,"-I","-c",code],tmp_path)
    try:
        until=time.monotonic()+10
        while child.poll() is None and time.monotonic()<until:time.sleep(.02)
        assert child.poll()==0
    finally:child.finish()
    assert len(child.native.data)==4096 and child.native.data.startswith(b"OUT")
    assert child.native.discarded==600006-4096
