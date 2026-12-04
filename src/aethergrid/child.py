"""Fixed entry point for trusted built-in profiles. No network client."""
import ctypes
import os
from pathlib import Path
import sys
import json
from .domain import validate_job,canonical
from .science import execute

def main():
    if len(sys.argv)!=2: return 2
    if sys.platform=="linux":
        parent=int(sys.argv[1])
        # Linux parent death signal, with a check for the parent-death-before-prctl race.
        libc=ctypes.CDLL(None,use_errno=True)
        if libc.prctl(1,9,0,0,0)!=0 or os.getppid()!=parent: return 3
    spec=validate_job(json.loads(Path("spec.json").read_bytes()))
    if spec["profile"]["id"]=="render_frames":
        from .render import render_range
        result=render_range(spec["parameters"])
    elif spec["profile"]["id"]=="file_transform":
        data=Path("input.bin").read_bytes()
        result=data.upper() if spec["parameters"]["operation"]=="ascii_upper" else data[::-1]
    elif spec["profile"]["id"]=="pi_reduce":
        from .science import partition,reduce_pi
        p=spec["parameters"];plan=partition(p["count"],p["shard_size"])
        shards=[json.loads(Path(f"shard-{i}.json").read_bytes()) for i in range(len(plan))]
        result=canonical(reduce_pi(p["seed"],p["count"],plan,shards))
    else:
        result=canonical(execute(spec))
    with open(spec["outputs"][0]["name"],"xb") as file:
        file.write(result)
        file.flush()
        os.fsync(file.fileno())
    return 0

if __name__=="__main__":
    raise SystemExit(main())
