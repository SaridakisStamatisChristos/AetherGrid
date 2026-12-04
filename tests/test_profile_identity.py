from aethergrid.domain import job
from aethergrid.store import Store
from aethergrid.profiles import installed_profiles
from test_store import inventory

def test_mismatched_runtime_never_gets_work(tmp_path):
    s=Store(tmp_path)
    try:
        wrong=inventory();wrong["fingerprints"]["monte_carlo_pi:1"]="0"*64
        bad=s.register(wrong,"bad")
        good=s.register(inventory(),"good")
        j=s.submit(job(),"profile")
        assert s.claim(bad) is None
        a=s.claim(good)
        assert a["profile_fingerprint"]==installed_profiles()["monte_carlo_pi:1"]
        s.start(good,a["attempt"],1)
        m=s.stage(good,a["attempt"],1,"result.json",b"{}")
        receipt=s.complete(good,a["attempt"],1,m)
        assert receipt["profile_fingerprint"]==a["profile_fingerprint"] and receipt["worker"]==good
        assert s.get(j)["receipt"]==receipt
    finally:s.close()
