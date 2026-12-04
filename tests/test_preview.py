from test_tls_api import live

def test_preview_is_read_only(live):
    factory,admin,store=live;op=factory(admin)
    spec={"seed":42,"count":10,"shard_size":3}
    preview=op.call("/v1/experiments/preview",spec)
    assert len(preview["manifest"]["shards"])==4
    assert preview["shard_capable_workers"]==[]
    assert store.list_jobs()==[]
    actual=op.call("/v1/experiments",spec)
    assert actual["manifest"]==preview["manifest"]
