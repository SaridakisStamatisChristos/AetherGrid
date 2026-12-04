"""Conservative CPU-only admission. No network discovery."""
import os
import platform
import shutil
import psutil
from .domain import integer, ContractError
from .profiles import installed_profiles

MIB=1024**2

def inventory(root,cpu_slots=None,memory_mib=None,scratch_mib=None):
    logical=psutil.cpu_count(logical=True) or 1
    mem=psutil.virtual_memory()
    disk=shutil.disk_usage(root)
    reserve=max(512,mem.total//MIB//4)
    max_cpu=max(0,logical-1)
    if logical==1 and cpu_slots==1: max_cpu=1
    max_mem=max(0,mem.total//MIB-reserve)
    max_disk=max(0,disk.total//MIB-512)
    caps={}
    for k,v,ceiling in (("cpu_slots",cpu_slots,max_cpu),("memory_mib",memory_mib,max_mem),("scratch_mib",scratch_mib,max_disk)):
        caps[k]=min(ceiling,integer(v,0,2**31-1)) if v is not None else min(ceiling,2**31-1)
    os_name={"Windows":"windows","Linux":"linux"}.get(platform.system())
    arch={"amd64":"x86_64","x86_64":"x86_64","aarch64":"aarch64","arm64":"aarch64","i386":"x86","i686":"x86","x86":"x86"}.get(platform.machine().lower())
    if not os_name or not arch: raise ContractError("unsupported platform")
    return {"capacity":caps,"available":{"cpu_slots":caps["cpu_slots"],"memory_mib":max(0,min(caps["memory_mib"],mem.available//MIB-reserve)),"scratch_mib":max(0,min(caps["scratch_mib"],disk.free//MIB-512))},"os":os_name,"arch":arch,"tags":[],"profiles":list(installed_profiles(root)),"fingerprints":installed_profiles(root),"sensors":sensors(root)}

def sensors(root):
    m=psutil.virtual_memory()
    d=shutil.disk_usage(root)
    def count(logical):
        v=psutil.cpu_count(logical=logical)
        return v if type(v) is int and v>0 else None
    cpu=psutil.cpu_percent()
    return {"logical_cpu":count(True),"physical_cpu":count(False),"ram_bytes":m.total,"available_ram_bytes":m.available,"free_disk_bytes":d.free,"cpu_percent":cpu if type(cpu) in (float,int) and 0<=cpu<=100 else None,"temperature_c":None,"gpu":None,"enforcement":"soft-monitoring; owned process tree termination"}
