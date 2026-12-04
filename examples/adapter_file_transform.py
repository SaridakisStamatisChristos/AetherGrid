"""Local operator-side adapter; requires an explicitly paired CPU worker."""
import argparse,getpass,os
from aethergrid.sdk import Grid

def main():
    p=argparse.ArgumentParser()
    p.add_argument("input");p.add_argument("--ca",required=True);p.add_argument("--pin",required=True)
    p.add_argument("--host",default="127.0.0.1");p.add_argument("--port",type=int,default=8745)
    p.add_argument("--key",required=True);p.add_argument("--out",required=True)
    a=p.parse_args()
    grid=Grid(a.host,a.port,a.ca,a.pin,os.environ.get("AETHERGRID_TOKEN") or getpass.getpass("Operator credential: "))
    identity=grid.transform(a.input,"ascii_upper",a.key)
    result=grid.wait(identity)
    if result["state"]!="SUCCEEDED":raise RuntimeError(result["state"])
    with open(a.out,"xb") as file:file.write(grid.result(identity))
if __name__=="__main__":main()
