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
        files=common+("render.py",) if profile=="render_frames" else common
        # Normalize checkout line endings, not code. Interpreter/OS telemetry is separate.
        source={name:hashlib.sha256((root/name).read_bytes().replace(b"\r\n",b"\n")).hexdigest() for name in files}
        hashes[profile+":1"]=hashlib.sha256(canonical({"profile":profile,"version":"1","source":source})).hexdigest()
    return hashes

def installed_profiles():
    return dict(fingerprints())
