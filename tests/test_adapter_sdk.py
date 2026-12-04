import hashlib,io
import pytest
from aethergrid.sdk import Grid
from aethergrid.domain import job
from test_tls_api import live

def test_operator_sdk_real_api(live,tmp_path):
    factory,admin,store=live;client=factory(admin)
    grid=Grid.__new__(Grid);grid.client=client
    p=tmp_path/"fixture.bin";p.write_bytes(b"abc")
    j=grid.transform(p,"ascii_upper","sdk")
    assert grid.status(j)["state"]=="QUEUED"
    assert grid.transform(p,"ascii_upper","sdk")==j
    assert grid.cancel(j)["state"]=="CANCELED"
    assert grid.wait(j)["state"]=="CANCELED"
