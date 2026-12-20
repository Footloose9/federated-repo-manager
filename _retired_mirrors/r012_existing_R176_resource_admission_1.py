"""Read the existing R176 snapshot using the exact existing R070 memory model.
No record-count ceiling. Preserve physical-file, size and race checks.
"""
from pathlib import Path
import hashlib,os,stat,types
WORK=Path(__file__).resolve().parent.parent
CORE=WORK/"ROOT_R176_AUTOMATED_LOCAL_EVIDENCE_INTAKE_20261109_D6P4"/"r176_auto_intake.py"
PIN="D34922A022532D802B23472F956AB4387003F2FDFF74DFE628199D43095FD364"
HELPER=WORK/'ROOT_M001_DYNAMIC_CONTRACT_CAPACITY_R002_R176_CONSUMER_JOIN_20261126_X8K4'/"candidate"/"r247_contract_resource.py"
HELPER_PIN="CE71CD2C7EE90DCD8814E32A6C4AFD2B764DA6466C3BFE355E83C4B71C04000D"
def need(x,r):
 if not x:raise ValueError("R012_RESOURCE:"+r)
def stable(p):
 a=p.lstat()
 need(stat.S_ISREG(a.st_mode) and a.st_nlink==1 and not getattr(a,"st_file_attributes",0)&0x400 and a.st_size>0,"NOT_PHYSICAL_SINGLE_FILE")
 return a
def exact_source(p,pin):
 a=stable(p)
 with p.open("rb") as f:
  raw=f.read(a.st_size+1);z=os.fstat(f.fileno())
 e=stable(p)
 keys=("st_dev","st_ino","st_size","st_mtime_ns","st_nlink")
 need(all(getattr(a,k)==getattr(z,k)==getattr(e,k) for k in keys) and len(raw)==a.st_size and hashlib.sha256(raw).hexdigest().upper()==pin,"EXACT_RESOURCE_SOURCE_DRIFT")
 return raw
def budget(n):
 need(type(n) is int and n>0,"INVALID_SNAPSHOT_SIZE")
 exact_source(CORE,PIN)
 raw=exact_source(HELPER,HELPER_PIN)
 mod=types.ModuleType("r012_exact_shared_resource")
 mod.__file__=str(HELPER)
 exec(compile(raw,str(HELPER),"exec"),mod.__dict__)
 # Two contemporaneous snapshot copies, each with the existing 8x allocation
 # estimate. No fixed multi-GiB free-RAM reserve.
 mod.demand_ok(n*16)
 return True
def read_index(p):
 p=Path(p)
 a=stable(p);need(budget(a.st_size),"MEMORY_ADMISSION")
 with p.open("rb") as f:
  raw=f.read(a.st_size+1);z=os.fstat(f.fileno())
 e=stable(p)
 need(len(raw)==a.st_size==z.st_size==e.st_size and (a.st_dev,a.st_ino,a.st_mtime_ns)==(z.st_dev,z.st_ino,z.st_mtime_ns)==(e.st_dev,e.st_ino,e.st_mtime_ns),"INDEX_MOVED_DURING_READ")
 return raw
