"""Windows ACL primitives, no shell or localized ACL parsing."""
import ctypes as C
from ctypes import wintypes as W
import csv
import os
from pathlib import Path
import subprocess
from functools import lru_cache

A=C.WinDLL("advapi32",use_last_error=True)
K=C.WinDLL("kernel32",use_last_error=True)
P=C.c_void_p
DACL=4
PROTECTED=0x80000000

def bind(lib,name,result,*args):
    f=getattr(lib,name);f.restype=result;f.argtypes=args;return f
convert=bind(A,"ConvertStringSecurityDescriptorToSecurityDescriptorW",W.BOOL,W.LPCWSTR,W.DWORD,C.POINTER(P),C.POINTER(W.ULONG))
get_dacl=bind(A,"GetSecurityDescriptorDacl",W.BOOL,P,C.POINTER(W.BOOL),C.POINTER(P),C.POINTER(W.BOOL))
set_named=bind(A,"SetNamedSecurityInfoW",W.DWORD,W.LPWSTR,W.DWORD,W.DWORD,P,P,P,P)
get_named=bind(A,"GetNamedSecurityInfoW",W.DWORD,W.LPWSTR,W.DWORD,W.DWORD,P,P,C.POINTER(P),P,C.POINTER(P))
get_control=bind(A,"GetSecurityDescriptorControl",W.BOOL,P,C.POINTER(W.WORD),C.POINTER(W.DWORD))
get_ace=bind(A,"GetAce",W.BOOL,P,W.DWORD,C.POINTER(P))
sid_text=bind(A,"ConvertSidToStringSidW",W.BOOL,P,C.POINTER(P))
local_free=bind(K,"LocalFree",P,P)

class ACL(C.Structure):
    _fields_=[("revision",C.c_ubyte),("sbz1",C.c_ubyte),("size",W.WORD),("count",W.WORD),("sbz2",W.WORD)]
class ACE(C.Structure):
    _fields_=[("type",C.c_ubyte),("flags",C.c_ubyte),("size",W.WORD),("mask",W.DWORD),("sid_start",W.DWORD)]

def check(ok):
    if not ok:raise C.WinError(C.get_last_error())

def status(code):
    if code:raise C.WinError(code)

@lru_cache(maxsize=1)
def account_sid():
    exe=Path(os.environ["SystemRoot"])/"System32"/"whoami.exe"
    raw=subprocess.check_output([str(exe),"/user","/fo","csv","/nh"],timeout=10)
    # SID consists entirely of ASCII; username can be localized.
    import re
    found=re.findall(rb"S-1-[0-9]+(?:-[0-9]+)+",raw)
    if len(found)!=1:raise PermissionError("unable to identify local account SID")
    return found[0].decode("ascii")

def protect(path,directory):
    sid=account_sid()
    flags="OICI" if directory else ""
    sddl=f"D:P(A;{flags};FA;;;{sid})(A;{flags};FA;;;SY)"
    sd=P();present=W.BOOL();defaulted=W.BOOL();acl=P()
    check(convert(sddl,1,C.byref(sd),None))
    try:
        check(get_dacl(sd,C.byref(present),C.byref(acl),C.byref(defaulted)))
        if not present.value or not acl.value:raise PermissionError("missing private ACL")
        status(set_named(str(path),1,DACL|PROTECTED,None,None,acl,None))
    finally:local_free(sd)
    verify(path)

def verify(path):
    sd=P();acl=P()
    status(get_named(str(path),1,DACL,None,None,C.byref(acl),None,C.byref(sd)))
    try:
        if not acl.value:raise PermissionError("null DACL")
        control=W.WORD();revision=W.DWORD()
        check(get_control(sd,C.byref(control),C.byref(revision)))
        if not control.value&0x1000:raise PermissionError("unprotected DACL")
        trusted={account_sid(),"S-1-5-18"}
        actual=set()
        count=C.cast(acl,C.POINTER(ACL)).contents.count
        for i in range(count):
            ptr=P();check(get_ace(acl,i,C.byref(ptr)))
            ace=C.cast(ptr,C.POINTER(ACE)).contents
            if ace.type!=0:raise PermissionError("unexpected ACL entry")
            text=P()
            check(sid_text(P(ptr.value+ACE.sid_start.offset),C.byref(text)))
            try:sid=C.wstring_at(text)
            finally:local_free(text)
            if sid not in trusted:raise PermissionError("unexpected ACL principal")
            actual.add(sid)
        if account_sid() not in actual:raise PermissionError("missing owner ACL")
    finally:local_free(sd)
