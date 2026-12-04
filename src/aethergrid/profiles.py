"""Installed built-in profile identity, not a proof of remote computation."""
from functools import lru_cache
import hashlib
from pathlib import Path
from .domain import PROFILE_OUTPUT,canonical

@lru_cache(maxsize=1)
def fingerprints():
    root=Path(__file__).parent
    common=("domain.py","science.py","child.py","profiles.py")
    hashes={}
    for profile in sorted(PROFILE_OUTPUT):
        if profile=="adapter_fixture":continue
        files=common+("render.py",) if profile=="render_frames" else common
        # Normalize checkout line endings, not code. Interpreter/OS telemetry is separate.
        source={name:hashlib.sha256((root/name).read_bytes().replace(b"\r\n",b"\n")).hexdigest() for name in files}
        hashes[profile+":1"]=hashlib.sha256(canonical({"profile":profile,"version":"1","source":source})).hexdigest()
    return hashes

def fixture_fingerprint():
    """Fingerprint one fixed installed adapter; no job-controlled import name."""
    import importlib.util
    from importlib.metadata import version,PackageNotFoundError
    try:
        if version("aethergrid-adapter-fixture")!="1.0.0":return None
        spec=importlib.util.find_spec("aethergrid_adapter_fixture")
        if spec is None or spec.origin is None:return None
        raw=Path(spec.origin).read_bytes().replace(b"\r\n",b"\n")
        return hashlib.sha256(canonical({"profile":"adapter_fixture:1","distribution":"aethergrid-adapter-fixture:1.0.0","core":fingerprints()["file_transform:1"],"source":hashlib.sha256(raw).hexdigest()})).hexdigest()
    except (PackageNotFoundError,ImportError,OSError):return None

def approve_fixture(root):
    from .private_files import write_private
    from .domain import ContractError
    h=fixture_fingerprint()
    if h is None:raise ContractError("install the pinned local adapter fixture first")
    root=Path(root)
    if not root.is_dir():raise ContractError("existing local data directory required")
    target=root/"approved-fixture.json"
    write_private(target,canonical({"profile":"adapter_fixture:1","fingerprint":h}))
    return {"profile":"adapter_fixture:1","fingerprint":h}

def installed_profiles(root=None):
    out=dict(fingerprints())
    if root is not None:
        approval=Path(root)/"approved-fixture.json"
        if approval.exists():
            import json
            from .private_files import require_private
            require_private(approval)
            record=json.loads(approval.read_bytes())
            h=fixture_fingerprint()
            if h is not None and record=={"profile":"adapter_fixture:1","fingerprint":h}:
                out["adapter_fixture:1"]=h
    return out
