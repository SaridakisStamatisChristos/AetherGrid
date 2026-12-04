"""Process-scoped exclusive lock, released by the OS on process death."""
import os
class LocalLock:
    def __init__(self,path):self.path=path
    def __enter__(self):
        self.file=open(self.path,"a+b")
        try:
            if os.name=="nt":
                import msvcrt
                self.file.seek(0)
                if not self.file.read(1):
                    self.file.write(b"0");self.file.flush()
                self.file.seek(0)
                msvcrt.locking(self.file.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(self.file.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            return self
        except BaseException:
            self.file.close()
            raise
    def __exit__(self,*args):self.file.close()
