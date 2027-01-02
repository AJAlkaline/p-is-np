"""Run the full-round worker with hard time and physical-memory guards."""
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
    external_budget = float(sys.argv[1]) if len(sys.argv) > 1 else 190.0
    solver_budget = float(sys.argv[2]) if len(sys.argv) > 2 else 80.0
    mode = sys.argv[3] if len(sys.argv) > 3 else "standard"
    if mode not in {"standard", "light", "lean"}:
        raise ValueError("mode must be standard, light, or lean")
    memory_reserve = 1 << 30
    suffix = "" if mode == "standard" else f"_{mode}"
    worker_scripts = {
        "standard": "full_round_worker.py",
        "light": "full_round_worker_light.py",
        "lean": "full_round_worker_lean.py",
    }
    worker_script = HERE / worker_scripts[mode]
    worker_result_path = HERE / f"full_round_solver{suffix}_worker.json"
    log_path = HERE / f"full_round_solver{suffix}.log"
    attempt_path = HERE / f"full_round_solver{suffix}_attempt.json"
    command = [sys.executable, "-B", str(worker_script), str(solver_budget)]
    started_wall = time.time()
    started = time.perf_counter()
    returncode = None
    status = "WORKER_RUNNING"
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
            elapsed = time.perf_counter() - started
            if elapsed >= external_budget:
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
        phase = "solver"
    elif "BUILD_DONE" in log_text:
        phase = "solver_initialization"
    else:
        phase = "circuit_build"
    worker_result = None
    if worker_result_path.exists() and worker_result_path.stat().st_mtime >= started_wall - 0.001:
        worker_result = json.loads(worker_result_path.read_text(encoding="utf-8"))
        if returncode == 0:
            status = worker_result["status"]
    output = {
        "status": status,
        "rounds": 64,
        "mode": mode,
        "phase_at_exit": phase,
        "returncode": returncode,
        "external_budget_seconds": external_budget,
        "solver_budget_seconds": solver_budget,
        "elapsed_seconds": time.perf_counter() - started,
        "memory_guard_enabled": os.name == "nt",
        "memory_reserve_bytes": memory_reserve,
        "minimum_available_physical_memory_bytes": min_available,
        "log_file": log_path.name,
        "log_tail": log_text[-4000:],
        "worker_result": worker_result,
        "full_round_key_recovered": bool(
            worker_result and worker_result.get("status") == "RECOVERED_AND_VERIFIED"
        ),
    }
    destination = attempt_path
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)
    print(f"wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
