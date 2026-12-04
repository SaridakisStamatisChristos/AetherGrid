"""Owned trusted child process; fixed argv and monotonic watchdog."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
import psutil
from .native_log import NativeLog

class PosixChild:
    def __init__(self,argv,cwd,env):
        self.proc=subprocess.Popen(argv,cwd=cwd,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,start_new_session=True,shell=False)
        self.pid=self.proc.pid
        self.native=NativeLog(self.proc.stdout)
    def poll(self): return self.proc.poll()
    def terminate_tree(self):
        # The group was created by this runner. Trusted profiles may not detach.
        for sig,grace in ((signal.SIGTERM,.2),(signal.SIGKILL,2)):
            try: os.killpg(self.pid,sig)
            except ProcessLookupError: break
            until=time.monotonic()+grace
            while time.monotonic()<until:
                self.proc.poll()
                try: os.killpg(self.pid,0)
                except ProcessLookupError: break
                time.sleep(.02)
        self.proc.wait(timeout=3)
        try: os.killpg(self.pid,0)
        except ProcessLookupError: return
        raise RuntimeError("process group termination not confirmed")
    def finish(self):
        if self.proc.poll() is None: self.terminate_tree()
        else:
            # Descendants are not permitted to outlive the fixed child.
            try: os.killpg(self.pid,0)
            except ProcessLookupError: pass
            else:self.terminate_tree()
        self.native.finish()

def launch(argv,cwd):
    env={k:os.environ[k] for k in ("SYSTEMROOT","WINDIR","TEMP","TMP","LANG","LC_ALL") if k in os.environ}
    # Local executable paths are resolved only from the trusted installation
    # environment, never from a job parameter or submitted environment.
    import shutil
    for tool in ("ffmpeg","ffprobe"):
        found=shutil.which(tool)
        if found:env["AETHERGRID_LOCAL_"+tool.upper()]=str(Path(found).resolve())
    if os.name=="nt":
        from .winjob import WindowsChild
        return WindowsChild(argv,cwd,env)
    if sys.platform!="linux": raise RuntimeError("unsupported process ownership platform")
    return PosixChild(argv,cwd,env)

class Guard:
    def __init__(self,child,deadline,root,resources):
        self.child=child
        self.deadline=deadline
        self.root=Path(root)
        self.resources=resources
        self.reason=None
        self.error=None
        self.stop=threading.Event()
        self.lock=threading.Lock()
        self.thread=threading.Thread(target=self.watch)
        self.thread.start()

    def extend(self,deadline):
        with self.lock:
            if self.reason or time.monotonic()>=self.deadline: return False
            self.deadline=deadline
            return True

    def watch(self):
        while not self.stop.wait(.04):
            with self.lock:
                try:
                    if time.monotonic()>=self.deadline:
                        self.reason="LEASE_TIMEOUT"
                    elif self.child.poll() is not None:
                        return
                    else:
                        p=psutil.Process(self.child.pid)
                        rss=p.memory_info().rss+sum(q.memory_info().rss for q in p.children(recursive=True) if q.is_running())
                        scratch=sum(f.stat().st_size for f in self.root.iterdir() if f.is_file() and not f.is_symlink())
                        if rss>self.resources["memory_mib"]*1024**2 or scratch>self.resources["scratch_mib"]*1024**2:
                            self.reason="RESOURCE_LIMIT"
                    if self.reason:
                        self.child.terminate_tree()
                        return
                except psutil.NoSuchProcess:
                    continue
                except Exception as exc:
                    self.reason="GUARD_FAILURE"
                    try: self.child.terminate_tree()
                    except Exception as e: self.error=e
                    if self.error is None: self.error=exc
                    return

    def close(self):
        self.stop.set()
        self.thread.join()
        self.child.finish()
        if self.error: raise RuntimeError("worker guard failed") from self.error
