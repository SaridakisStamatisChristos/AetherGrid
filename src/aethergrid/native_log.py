"""Bounded in-memory native pipe drain. No unbounded log file or blocked child."""
import threading

class NativeLog:
    def __init__(self,source,limit=4096):
        self.source=source
        self.limit=limit
        self.data=bytearray()
        self.discarded=0
        self.error=None
        self.thread=threading.Thread(target=self._read,daemon=True)
        self.thread.start()

    def _read(self):
        try:
            with self.source:
                while True:
                    data=self.source.read(65536)
                    if not data:break
                    remaining=max(0,self.limit-len(self.data))
                    self.data.extend(data[:remaining])
                    self.discarded+=max(0,len(data)-remaining)
        except OSError as exc:self.error=exc

    def finish(self):
        self.thread.join(timeout=3)
        if self.thread.is_alive():raise RuntimeError("native output pipe still open after owned tree termination")
        if self.error:raise RuntimeError("native output drain failed") from self.error
        return bytes(self.data)
