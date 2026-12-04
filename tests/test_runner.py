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
