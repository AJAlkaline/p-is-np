"""External time and available-memory guard for dual-endpoint streaming."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def available_physical_memory():
    if os.name != "nt":
        return None
    class MemoryStatusEx(ctypes.Structure):
        _fields_ = [
            ("dwLength", wintypes.DWORD),
            ("dwMemoryLoad", wintypes.DWORD),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]
    status = MemoryStatusEx()
    status.dwLength = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return int(status.ullAvailPhys)


def main():
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 64
    external_budget = float(sys.argv[2]) if len(sys.argv) > 2 else 150.0
    solver_budget = float(sys.argv[3]) if len(sys.argv) > 3 else 45.0
    target_product = int(sys.argv[4]) if len(sys.argv) > 4 else 8
    memory_reserve = 1 << 30
    worker_result = HERE / f"dual_r{rounds}_worker.json"
    log_path = HERE / f"dual_r{rounds}.log"
    attempt_path = HERE / f"dual_r{rounds}_attempt.json"
    command = [
        sys.executable, "-B", str(HERE / "dual_endpoint_worker.py"),
        str(rounds), str(solver_budget), str(target_product),
    ]
    started_wall = time.time()
    started = time.perf_counter()
    min_available = available_physical_memory()
    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
        )
        while True:
            returncode = process.poll()
            if returncode is not None:
                status = "WORKER_EXITED"
                break
            if time.perf_counter() - started >= external_budget:
                status = "ABORTED_EXTERNAL_TIMEOUT"
                process.kill()
                returncode = process.wait()
                break
            available = available_physical_memory()
            if available is not None:
                min_available = available if min_available is None else min(min_available, available)
                if available < memory_reserve:
                    status = "ABORTED_MEMORY_GUARD"
                    process.kill()
                    returncode = process.wait()
                    break
            time.sleep(0.25)

    log_text = log_path.read_text(encoding="utf-8", errors="replace")
    if "SOLVER_START" in log_text:
        phase = "streaming_solver"
    elif "GATE_INDEX" in log_text:
        phase = "schedule_and_solver_initialization"
    elif "BUILD_DONE" in log_text:
        phase = "gate_indexing"
    else:
        phase = "circuit_build"
    result = None
    if worker_result.exists() and worker_result.stat().st_mtime >= started_wall - 0.001:
        result = json.loads(worker_result.read_text(encoding="utf-8"))
        if returncode == 0:
            status = result["status"]
    output = {
        "status": status,
        "rounds": rounds,
        "method": "guarded symbolic-d/symbolic-nonce stream with targeted adder/carry probes",
        "direction": "backward",
        "phase_at_exit": phase,
        "returncode": returncode,
        "external_budget_seconds": external_budget,
        "solver_budget_seconds": solver_budget,
        "target_probe_product_exclusive_threshold": target_product,
        "elapsed_seconds": time.perf_counter() - started,
        "memory_reserve_bytes": memory_reserve,
        "minimum_available_physical_memory_bytes": min_available,
        "log_file": log_path.name,
        "log_tail": log_text[-10000:],
        "worker_result": result,
        "key_recovered": bool(result and result.get("status") == "RECOVERED_AND_VERIFIED"),
        "worker_reaped": returncode is not None,
    }
    attempt_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)
    print(f"wrote {attempt_path.name}", flush=True)


if __name__ == "__main__":
    main()
