from aethergrid.domain import job
from aethergrid.store import Store
from test_store import inventory,Clock

def test_incompatible_prefix_cannot_hide_eligible_work(tmp_path):
    clock=Clock()
    s=Store(tmp_path,clock=clock,wall=clock)
    try:
        w=s.register(inventory(),"boot")
        for i in range(520):
            s.submit(job(requirements={"os":["windows"],"arch":[],"tags":[]},priority=100),f"foreign-{i}")
        wanted=s.submit(job(priority=-100),"eligible")
        grant=s.claim(w)
        assert grant is not None and grant["job"]==wanted
    finally:s.close()
