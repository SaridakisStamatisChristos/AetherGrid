import argparse
import json
import os
import platform
import shutil
import sys
from .domain import validate_job
from .science import execute

def main():
    parser=argparse.ArgumentParser(prog="aethergrid")
    cmd=parser.add_subparsers(dest="cmd",required=True)
    cmd.add_parser("doctor")
    local=cmd.add_parser("compute-local")
    local.add_argument("spec")
    args=parser.parse_args()
    if args.cmd=="doctor":
        print(json.dumps({"python":platform.python_version(),"os":platform.system(),"arch":platform.machine(),
            "logical_cpu":os.cpu_count(),"ffmpeg":shutil.which("ffmpeg"),"gpu":None},indent=2))
    else:
        try:
            with open(args.spec,encoding="utf-8") as file:
                spec=validate_job(json.load(file))
            print(json.dumps(execute(spec),sort_keys=True))
        except (ValueError,OSError) as exc:
            print(str(exc),file=sys.stderr)
            return 2
    return 0
if __name__=="__main__":
    raise SystemExit(main())
