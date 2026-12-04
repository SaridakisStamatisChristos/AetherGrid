"""Run explicitly with Playwright installed; no fake worker or browser state."""
import os
from pathlib import Path
import tempfile
import threading
import subprocess
import sys
import uuid
import time
from playwright.sync_api import sync_playwright
from aethergrid.store import Store
from aethergrid.api import ApiServer
from aethergrid.tls import create_pki
from aethergrid.client import Client
from aethergrid.hardware import inventory
from aethergrid.worker import private_write
from aethergrid.domain import canonical,job

def assert_contrast(page):
    # WCAG relative luminance of the actual computed palette pairs.
    pairs=page.evaluate("""() => {const s=getComputedStyle(document.body);
        const get=k=>s.getPropertyValue(k).trim();
        return [['--fg','--bg'],['--fg','--panel'],['--muted','--panel'],['--muted','--bg'],['--fg','--button'],['--accent','--button'],['--danger','--bg']].map(([a,b])=>[get(a),get(b)]);}""")
    def luminance(hex_color):
        if len(hex_color)==4 and hex_color.startswith("#"):
            hex_color="#"+ "".join(c*2 for c in hex_color[1:])
        assert len(hex_color)==7 and hex_color.startswith("#"),hex_color
        rgb=[int(hex_color[i:i+2],16)/255 for i in (1,3,5)]
        c=[x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4 for x in rgb]
        return sum(x*y for x,y in zip(c,(.2126,.7152,.0722)))
    for a,b in pairs:
        x,y=sorted((luminance(a),luminance(b)))
        assert (y+.05)/(x+.05)>=4.5,(a,b)

def main():
    out=Path(os.environ.get("AETHERGRID_SCREENSHOTS","evidence/screenshots")).resolve()
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);pki=root/"pki";pin=create_pki(pki,"127.0.0.1")
        s=Store(root/"coordinator");server=ApiServer(("127.0.0.1",0),s,pki)
        admin=server.auth.initialize()
        thread=threading.Thread(target=server.serve_forever);thread.start()
        op=Client("127.0.0.1",server.server_port,pki/"ca.pem",pin,admin)
        endpoint=f"https://127.0.0.1:{server.server_port}"
        processes=[]
        try:
            for i in range(2):
                directory=root/f"node-{i}";directory.mkdir()
                caps={"cpu_slots":1,"memory_mib":256,"scratch_mib":64}
                boot=str(uuid.uuid4())
                pair=op.call("/v1/enrollments",{"ttl_ms":60000})["token"]
                enrollment=Client("127.0.0.1",server.server_port,pki/"ca.pem",pin,pair).call("/v1/workers/enroll",{"inventory":inventory(directory,**caps),"boot":boot})
                private_write(directory/"worker.json",canonical({"host":"127.0.0.1","port":server.server_port,"ca":str(pki/"ca.pem"),"pin":pin,"credential":enrollment["credential"],"boot":boot,"worker":enrollment["worker"],"caps":caps}))
                processes.append(subprocess.Popen([sys.executable,"-m","aethergrid.cli","worker","run","--config",str(directory/"worker.json")]))
            with sync_playwright() as pw:
                browser=pw.chromium.launch(headless=True)
                # Isolated fixture browser only: private test CA is not in Chromium trust store.
                # Production clients use verified CA and fingerprint; HTTP client above validates both.
                ctx=browser.new_context(ignore_https_errors=True,viewport={"width":1280,"height":720},accept_downloads=True)
                page=ctx.new_page()
                page.on("dialog",lambda dialog:dialog.accept())
                page.goto(endpoint)
                # Actual keyboard navigation to credential and submit.
                page.keyboard.press("Tab")
                page.keyboard.press("Tab")
                assert page.locator("#credential").evaluate("(e)=>document.activeElement===e")
                page.keyboard.type(admin)
                page.keyboard.press("Enter")
                page.get_by_role("heading",name="Grid overview").wait_for()
                assert_contrast(page)
                page.screenshot(path=str(out/"01-overview.png"),full_page=True)
                page.get_by_role("button",name="Nodes",exact=True).click()
                page.get_by_role("heading",name="Worker inventory").wait_for()
                assert page.locator("tbody tr").count()==2
                assert page.get_by_text("RAM MiB / free disk MiB").is_visible()
                page.get_by_role("button",name="Drain",exact=True).first.click()
                page.get_by_text("DRAIN · fresh",exact=False).first.wait_for()
                page.get_by_role("button",name="Resume",exact=True).first.click()
                page.get_by_text("ACTIVE · fresh",exact=False).first.wait_for()
                page.screenshot(path=str(out/"02-nodes.png"),full_page=True)
                page.get_by_role("button",name="Experiments",exact=True).click()
                page.get_by_role("heading",name="Scientific experiments").wait_for()
                page.screenshot(path=str(out/"03-experiment-form.png"),full_page=True)
                page.get_by_role("button",name="Preview DAG").click()
                page.locator("#experiment-preview svg").wait_for()
                page.get_by_role("button",name="Submit workflow").click()
                page.get_by_role("heading",name="Job monitor").wait_for()
                deadline=time.monotonic()+30
                while time.monotonic()<deadline:
                    rows=op.call("/v1/jobs")
                    if len(rows)==5 and all(x["state"]=="SUCCEEDED" for x in rows):break
                    time.sleep(.2)
                assert len(rows)==5 and all(x["state"]=="SUCCEEDED" for x in rows)
                page.get_by_role("textbox",name="Search job name").fill("pi_reduce")
                page.get_by_role("button",name="Apply filters").click()
                page.get_by_role("button",name="pi_reduce",exact=True).click()
                page.get_by_role("button",name="Download verified output").wait_for()
                page.screenshot(path=str(out/"04-job-detail.png"),full_page=True)
                with page.expect_download() as downloaded:
                    page.get_by_role("button",name="Download verified output").click()
                assert downloaded.value.suggested_filename.endswith(".blob")
                page.get_by_role("button",name="Experiments",exact=True).click()
                page.get_by_role("heading",name="Durable experiments").wait_for()
                page.get_by_role("button",name="Inspect",exact=True).click()
                page.locator("#experiment-detail pre").wait_for()
                assert '"count": 100000' in page.locator("#experiment-detail pre").inner_text()
                page.screenshot(path=str(out/"06-experiment-result.png"),full_page=True)
                with page.expect_download() as exported:
                    page.get_by_role("button",name="Export CSV",exact=True).click()
                csv_path=Path(exported.value.path())
                assert csv_path.read_text().splitlines()[0]=="count,hits,numerator,denominator,decimal"
                assert csv_path.read_text().splitlines()[1].startswith("100000,")
                page.get_by_role("button",name="Operations",exact=True).click()
                page.get_by_role("heading",name="Operations",exact=True).wait_for()
                with page.expect_response(lambda response:response.url.endswith("/v1/scheduler/pause") and response.status==200):
                    page.get_by_role("button",name="Pause dispatch").click()
                page.get_by_text("· paused",exact=False).wait_for()
                assert op.call("/v1/metrics")["paused"] is True
                page.get_by_role("button",name="Jobs",exact=True).click()
                page.get_by_role("button",name="pi_reduce",exact=True).click()
                with page.expect_response(lambda response:response.url.endswith("/clone") and response.status==200):
                    page.get_by_role("button",name="Clone job").click()
                page.get_by_role("button",name="Cancel",exact=True).last.click()
                deadline=time.monotonic()+10
                while time.monotonic()<deadline:
                    if any(j["state"]=="CANCELED" for j in op.call("/v1/jobs")):break
                    time.sleep(.1)
                assert any(j["state"]=="CANCELED" for j in op.call("/v1/jobs"))
                # Real failed dependency, not invented frontend state.
                parent=op.call("/v1/jobs",job(name="failure-parent"),key="failure-parent")["job"]
                failed=op.call("/v1/jobs",job(name="failure-child",dependencies=[parent]),key="failure-child")["job"]
                op.call("/v1/jobs/"+parent+"/cancel",{})
                page.get_by_role("textbox",name="Search job name").fill("failure-child")
                page.get_by_role("button",name="Apply filters").click()
                page.get_by_role("button",name="failure-child",exact=True).click()
                page.get_by_role("heading",name="failure-child · FAILED").wait_for()
                assert op.call("/v1/jobs/"+failed)["reason"]=="DEPENDENCY_FAILURE"
                page.screenshot(path=str(out/"08-failed-dependency.png"),full_page=True)
                page.get_by_role("button",name="Operations",exact=True).click()
                with page.expect_response(lambda response:response.url.endswith("/v1/scheduler/resume") and response.status==200):
                    page.get_by_role("button",name="Resume dispatch").click()
                page.get_by_text("· dispatch enabled",exact=False).wait_for()
                assert op.call("/v1/metrics")["paused"] is False
                page.get_by_role("button",name="Light / dark").click()
                page.get_by_role("button",name="Overview",exact=True).click()
                page.get_by_role("heading",name="Grid overview").wait_for()
                assert_contrast(page)
                page.screenshot(path=str(out/"07-light.png"),full_page=True)
                page.route("**/v1/metrics",lambda route:route.abort())
                page.get_by_role("button",name="Nodes",exact=True).click()
                page.get_by_text("Update failed · displayed data may be stale",exact=True).wait_for()
                page.unroute("**/v1/metrics")
                page.get_by_role("button",name="Overview",exact=True).click()
                page.get_by_text("Updated ",exact=False).first.wait_for()
                page.set_viewport_size({"width":390,"height":844})
                page.get_by_role("button",name="Overview",exact=True).click()
                page.get_by_role("heading",name="Grid overview").wait_for()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert page.locator(".node-summary").is_visible()
                assert_contrast(page)
                page.screenshot(path=str(out/"05-mobile.png"),full_page=True)
                page.get_by_role("button",name="Sign out").click()
                page.get_by_role("heading",name="Operator access").wait_for()
                assert page.evaluate("localStorage.length")==0
                ctx.close();browser.close()
        finally:
            for p in processes:
                if p.poll() is None:p.terminate()
            for p in processes:
                try:p.wait(timeout=5)
                except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
            server.shutdown();server.server_close();thread.join();s.close()
if __name__=="__main__":main()
