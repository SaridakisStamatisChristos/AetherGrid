"""Windows Job Object process ownership for CPython on Windows."""
import ctypes as C
from ctypes import wintypes as W
import subprocess
import os
import msvcrt
from .native_log import NativeLog
import time

# Loaded only on Windows.
import _winapi
K=C.WinDLL("kernel32",use_last_error=True)
SIZE=C.c_size_t
ULONG_PTR=C.c_size_t
class BasicLimits(C.Structure):
    _fields_=[("PerProcessUserTimeLimit",C.c_longlong),("PerJobUserTimeLimit",C.c_longlong),("LimitFlags",W.DWORD),("MinimumWorkingSetSize",SIZE),("MaximumWorkingSetSize",SIZE),("ActiveProcessLimit",W.DWORD),("Affinity",ULONG_PTR),("PriorityClass",W.DWORD),("SchedulingClass",W.DWORD)]
class IOCounters(C.Structure):
    _fields_=[(n,C.c_ulonglong) for n in ("ReadOperationCount","WriteOperationCount","OtherOperationCount","ReadTransferCount","WriteTransferCount","OtherTransferCount")]
class ExtendedLimits(C.Structure):
    _fields_=[("BasicLimitInformation",BasicLimits),("IoInfo",IOCounters),("ProcessMemoryLimit",SIZE),("JobMemoryLimit",SIZE),("PeakProcessMemoryUsed",SIZE),("PeakJobMemoryUsed",SIZE)]
class Accounting(C.Structure):
    _fields_=[(n,C.c_longlong) for n in ("TotalUserTime","TotalKernelTime","ThisPeriodTotalUserTime","ThisPeriodTotalKernelTime")]+[(n,W.DWORD) for n in ("TotalPageFaultCount","TotalProcesses","ActiveProcesses","TotalTerminatedProcesses")]

def bind(n,restype,*argtypes):
    fn=getattr(K,n);fn.restype=restype;fn.argtypes=argtypes;return fn
create=bind("CreateJobObjectW",W.HANDLE,C.c_void_p,W.LPCWSTR)
setinfo=bind("SetInformationJobObject",W.BOOL,W.HANDLE,C.c_int,C.c_void_p,W.DWORD)
assign=bind("AssignProcessToJobObject",W.BOOL,W.HANDLE,W.HANDLE)
resume=bind("ResumeThread",W.DWORD,W.HANDLE)
terminate=bind("TerminateJobObject",W.BOOL,W.HANDLE,W.UINT)
query=bind("QueryInformationJobObject",W.BOOL,W.HANDLE,C.c_int,C.c_void_p,W.DWORD,C.c_void_p)
close=bind("CloseHandle",W.BOOL,W.HANDLE)

def checked(value):
    if not value: raise C.WinError(C.get_last_error())
    return value

class WindowsChild:
    def __init__(self,argv,cwd,env):
        self.job=checked(create(None,None))
        self.handle=None
        thread=None
        read_fd=write_fd=null_fd=None
        try:
            limits=ExtendedLimits()
            limits.BasicLimitInformation.LimitFlags=0x2000 # KILL_ON_JOB_CLOSE
            checked(setinfo(self.job,9,C.byref(limits),C.sizeof(limits)))
            read_fd,write_fd=os.pipe()
            null_fd=os.open(os.devnull,os.O_RDONLY)
            hwrite=msvcrt.get_osfhandle(write_fd);hnull=msvcrt.get_osfhandle(null_fd)
            os.set_handle_inheritable(hwrite,True);os.set_handle_inheritable(hnull,True)
            startup=subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESTDHANDLES,hStdInput=hnull,hStdOutput=hwrite,hStdError=hwrite,lpAttributeList={"handle_list":[hnull,hwrite]})
            self.handle,thread,self.pid,_=_winapi.CreateProcess(argv[0],subprocess.list2cmdline(argv),None,None,True,0x00000004|0x08000000,env,str(cwd),startup)
            os.close(write_fd);write_fd=None
            os.close(null_fd);null_fd=None
            self.native=NativeLog(os.fdopen(read_fd,"rb",buffering=0));read_fd=None
            checked(assign(self.job,self.handle))
            if resume(thread)==0xffffffff: raise C.WinError(C.get_last_error())
        except BaseException:
            if self.handle is not None:
                _winapi.TerminateProcess(self.handle,1)
                _winapi.WaitForSingleObject(self.handle,5000)
                _winapi.CloseHandle(self.handle)
            close(self.job)
            raise
        finally:
            if thread is not None: _winapi.CloseHandle(thread)
            for fd in (read_fd,write_fd,null_fd):
                if fd is not None:os.close(fd)

    def poll(self):
        if _winapi.WaitForSingleObject(self.handle,0)==0:
            return _winapi.GetExitCodeProcess(self.handle)
        return None

    def active(self):
        a=Accounting()
        checked(query(self.job,1,C.byref(a),C.sizeof(a),None))
        return a.ActiveProcesses

    def terminate_tree(self):
        if self.active(): checked(terminate(self.job,1))
        until=time.monotonic()+3
        while self.active():
            if time.monotonic()>=until: raise RuntimeError("job termination not confirmed")
            time.sleep(.02)
        remaining=max(0,int((until-time.monotonic())*1000))
        if _winapi.WaitForSingleObject(self.handle,remaining)!=0:
            raise RuntimeError("child handle termination not confirmed")

    def finish(self):
        self.terminate_tree()
        _winapi.CloseHandle(self.handle)
        close(self.job)
        self.native.finish()
