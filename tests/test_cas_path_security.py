"""Filesystem adversaries within a disposable local fixture."""
import os,subprocess
from pathlib import Path
import pytest
from aethergrid.cas import put
from aethergrid.domain import ContractError

def test_symlink_or_junction_parent_denied(tmp_path):
    root=tmp_path/"root";root.mkdir();outside=tmp_path/"outside";outside.mkdir()
    target=root/"blobs"
    if os.name=="nt":
        cmd=Path(os.environ["SystemRoot"])/"System32"/"cmd.exe"
        subprocess.run([str(cmd),"/d","/c","mklink","/J",str(target),str(outside)],check=True,capture_output=True,timeout=10)
    else:target.symlink_to(outside,target_is_directory=True)
    try:
        with pytest.raises((ContractError,OSError)):put(root,b"fixture")
        assert list(outside.iterdir())==[]
    finally:
        if os.name=="nt":os.rmdir(target)
        else:target.unlink()
