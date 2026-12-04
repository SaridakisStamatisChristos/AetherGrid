import os
import pytest
from aethergrid.private_files import write_private,require_private

def test_secret_permissions(tmp_path):
    p=tmp_path/"secret"
    write_private(p,b"fixture")
    require_private(p)
    assert p.read_bytes()==b"fixture"
    if os.name!="nt":
        p.chmod(0o644)
        with pytest.raises(PermissionError):require_private(p)
    else:
        import subprocess
        from pathlib import Path
        exe=Path(os.environ["SystemRoot"])/"System32"/"icacls.exe"
        subprocess.run([str(exe),str(p),"/grant","*S-1-1-0:(R)"],check=True,capture_output=True,timeout=10)
        with pytest.raises(PermissionError):require_private(p)
