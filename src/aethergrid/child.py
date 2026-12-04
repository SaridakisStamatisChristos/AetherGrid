"""Fixed entry point for trusted built-in profiles. No network client."""
import ctypes
import os
from pathlib import Path
import sys
import json
from .domain import validate_job,canonical
from .science import execute

class BoundedText:
    """Capture trusted Python profile output without an unbounded log file."""
    def __init__(self,file):
        self.file=file;self.remaining=8192
    def write(self,text):
        raw=text.encode("utf-8",errors="replace")[:self.remaining]
        raw=raw.decode("utf-8",errors="ignore").encode("utf-8")
        self.file.write(raw);self.file.flush();self.remaining-=len(raw)
        return len(text)
    def flush(self):self.file.flush()

def compute():
    spec=validate_job(json.loads(Path("spec.json").read_bytes()))
    print("PROFILE",spec["profile"]["id"],"VERSION",spec["profile"]["version"])
    return run_profile(spec)

def main():
    if len(sys.argv)!=2: return 2
    if sys.platform=="linux":
        parent=int(sys.argv[1])
        # Linux parent death signal, with a check for the parent-death-before-prctl race.
        libc=ctypes.CDLL(None,use_errno=True)
        if libc.prctl(1,9,0,0,0)!=0 or os.getppid()!=parent: return 3
    from contextlib import redirect_stdout,redirect_stderr
    with open("attempt.log","xb") as file:
        capture=BoundedText(file)
        with redirect_stdout(capture),redirect_stderr(capture):
            try:
                code=compute()
                print("EXIT",code)
                return code
            except Exception as exc:
                print("ERROR",type(exc).__name__)
                return 1

def run_profile(spec):
    if spec["profile"]["id"]=="render_frames":
        from .render import render_range
        result=render_range(spec["parameters"])
    elif spec["profile"]["id"]=="render_assemble":
        from .render import assemble
        p=spec["parameters"]
        chunks=[Path(f"chunk-{i}.zip").read_bytes() for i in range(p["chunks"])]
        assemble(chunks,p["seed"],Path("result.mp4"))
        if Path("result.mp4").stat().st_size>spec["outputs"][0]["max_bytes"]:
            raise ValueError("video output exceeds quota")
        return 0
    elif spec["profile"]["id"]=="adapter_fixture":
        from aethergrid_adapter_fixture import transform
        result=transform(Path("input.bin").read_bytes())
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
