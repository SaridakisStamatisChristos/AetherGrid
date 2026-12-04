import io
import struct
import zipfile
import pytest
from aethergrid.render import frame,render_range,WIDTH,HEIGHT,verified_frames
from aethergrid.domain import ContractError,job

def test_frame_partition():
    a=render_range({"seed":42,"start":5,"count":3})
    b=render_range({"seed":42,"start":6,"count":1})
    with zipfile.ZipFile(io.BytesIO(a)) as za,zipfile.ZipFile(io.BytesIO(b)) as zb:
        raw=za.read("frame-000006.png")
        assert raw==zb.read("frame-000006.png")==frame(42,6)
        assert raw[:8]==b"\x89PNG\r\n\x1a\n"
        assert struct.unpack(">II",raw[16:24])==(WIDTH,HEIGHT)
    with pytest.raises(ContractError):verified_frames([a,a],42)
    with pytest.raises(ContractError):verified_frames([a],42)

def test_profile_bounds():
    with pytest.raises(ContractError):
        job(profile="render_frames",parameters={"seed":42,"start":119,"count":2},outputs=[{"name":"frames.zip","max_bytes":1048576}])

def test_assembly_input_contract():
    import uuid
    deps=[str(uuid.uuid4()) for _ in range(10)]
    inputs=[{"name":f"chunk-{i}.zip","job":j,"output":"frames.zip"} for i,j in enumerate(deps)]
    assert job("render_assemble",{"seed":42,"chunks":10},inputs=inputs,dependencies=deps)["outputs"][0]["name"]=="result.mp4"
    with pytest.raises(ContractError):job("render_assemble",{"seed":42,"chunks":10},inputs=inputs[:-1],dependencies=deps)
