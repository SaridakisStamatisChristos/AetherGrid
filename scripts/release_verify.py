"""Build package, install into a fresh Unicode path without package-index access, verify."""
import hashlib,importlib.metadata as md,json,os,platform,shutil,subprocess,sys,tempfile,venv
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
def run(*args,**kw):
    subprocess.run([str(x) for x in args],check=True,**kw)
def main():
    out=ROOT/"evidence"/"release";out.mkdir(parents=True,exist_ok=True)
    dist=out/"dist";dist.mkdir(exist_ok=True)
    run(sys.executable,"-m","build","--no-isolation","--outdir",dist,cwd=ROOT)
    wheels=list(dist.glob("*.whl"));sources=list(dist.glob("*.tar.gz"))
    assert len(wheels)==len(sources)==1
    with tempfile.TemporaryDirectory(prefix="AetherGrid é release ") as td:
        tmp=Path(td);wheelhouse=tmp/"wheelhouse";wheelhouse.mkdir()
        run(sys.executable,"-m","pip","download","--only-binary=:all:","--dest",wheelhouse,"-r",ROOT/"requirements-test.lock",cwd=ROOT)
        envdir=tmp/"clean env"
        venv.EnvBuilder(with_pip=True).create(envdir)
        py=envdir/("Scripts/python.exe" if os.name=="nt" else "bin/python")
        clean={k:v for k,v in os.environ.items() if k not in ("PYTHONPATH","PYTHONHOME")}
        clean.update({"PIP_NO_INDEX":"1","PIP_DISABLE_PIP_VERSION_CHECK":"1"})
        run(py,"-m","pip","install","--no-index","--find-links",wheelhouse,"-r",ROOT/"requirements-test.lock",wheels[0],env=clean,cwd=tmp)
        run(py,"-m","pip","check",env=clean,cwd=tmp)
        run(py,"-I","-m","aethergrid.cli","doctor",env=clean,cwd=tmp)
        run(py,"-I","-m","aethergrid.cli","compute-local",ROOT/"examples/pi-job.json",env=clean,cwd=tmp)
        run(py,"-m","pytest","-q",ROOT/"tests","--junitxml",out/"junit.xml",env=clean,cwd=tmp)
        fixture_dist=tmp/"fixture-dist";fixture_dist.mkdir()
        run(sys.executable,"-m","build","--wheel","--no-isolation","--outdir",fixture_dist,ROOT/"adapters/fixture",cwd=ROOT)
        fixture_wheel=next(fixture_dist.glob("*.whl"))
        run(py,"-m","pip","install","--no-index","--no-deps",fixture_wheel,env=clean,cwd=tmp)
        run(py,"-I",ROOT/"tests/adapter_smoke.py",env=clean,cwd=tmp)
        run(py,"-I",ROOT/"scripts/license_inventory.py",out/"licenses",env=clean,cwd=tmp)
        report={"sha":os.environ.get("GITHUB_SHA"),"platform":platform.platform(),"python":sys.version,"install":"fresh wheel install with --no-index, path includes space and Unicode","packages":[{"name":p.name,"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"size":p.stat().st_size} for p in wheels+sources]}
        (out/"release.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
if __name__=="__main__":main()
