import sys, time, random, ctypes
from ctypes import wintypes
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab\rfc6979lab")
import circuit
class PMC(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
psapi = ctypes.WinDLL("psapi"); k32 = ctypes.WinDLL("kernel32")
k32.GetCurrentProcess.restype = wintypes.HANDLE
psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
def rss():
    pmc = PMC(); pmc.cb = ctypes.sizeof(PMC)
    psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb)
    return pmc.PeakWorkingSetSize/1e6, pmc.WorkingSetSize/1e6
random.seed(1); d=random.randrange(1,2**256); z=random.randrange(1,2**256)
t=time.time()
c = circuit.build({"d": d}, [{"z": z}], [{}], core="rfc6979", rounds=16, pin_d=False, m=1)
cl = c["cnf"].clauses
print(f"full r16 build: clauses={len(cl)} peak/cur={rss()} t={time.time()-t:.1f}s")
scopes = [tuple(abs(l) for l in x) for x in cl]
print(f"after scope extract: peak/cur={rss()} t={time.time()-t:.1f}s")
