#!/usr/bin/env python3
"""cuda_parity.py — the jacsat_cuda parity gate and speed measurement.

The contract (jacsat_cuda.py docstring): the GPU propagation core must
produce the EXACT same search tree as CPU jacsat — same node counts,
same verdicts, same witnesses. This harness runs both engines on the
standard gate cells and compares.

  rand3 n100 s0  UNSAT   7247 nodes
  ecdsa b8       SAT      155 nodes   (witness -> correct d)
  ecdsa b12      SAT      1249 nodes  (witness -> correct d)
  ecdsa b16      SAT      19985 nodes (optional arg: 16)

Run with the cupy-enabled Python:
  C:\\Users\\AJAlk\\miniconda3\\python.exe synthetictest\\cuda_parity.py
  C:\\Users\\AJAlk\\miniconda3\\python.exe synthetictest\\cuda_parity.py 16
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)  # repo root FIRST: the real jacsat, not the stale copy

import jacsat  # noqa: E402
import jacsat_cuda  # noqa: E402
from calibrate import pack, gen_rand3  # noqa: E402

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT


def cell(label, args, expect_nodes, check):
  """Run CPU and GPU, compare nodes + verdict + witness."""
  st_c, st_g = {}, {}
  t0 = time.perf_counter()
  w_c = jacsat.solve(*args, stats=st_c)
  dt_c = time.perf_counter() - t0
  t0 = time.perf_counter()
  w_g = jacsat_cuda.solve(*args, stats=st_g, force_gpu=True)
  dt_g = time.perf_counter() - t0
  ok_c, ok_g = check(w_c), check(w_g)
  match = st_c["nodes"] == st_g["nodes"]
  verdict_match = (w_c is None) == (w_g is None)
  witness_match = w_c is None or (w_c == w_g)
  print("%-16s cpu: nodes=%-6d %7.2fs | gpu: nodes=%-6d %7.2fs | "
        "parity=%s verdict=%s witness=%s ok=%s/%s | speedup %.2fx"
        % (label, st_c["nodes"], dt_c, st_g["nodes"], dt_g,
           match, verdict_match, witness_match, ok_c, ok_g,
           dt_c / max(dt_g, 1e-9)), flush=True)
  if expect_nodes is not None:
    assert st_c["nodes"] == expect_nodes, (label, st_c["nodes"])
  assert match and verdict_match and witness_match and ok_c and ok_g, label


def ecdsa_cell(b, run_cpu=True):
  import ecdsa_ladder as L
  inst = L.gen_instance(b)
  cnf, _dv = L.build(b, 1.0, inst)
  args = pack(cnf.cls, cnf.nv)
  check = lambda w: w is not None and L.extract_d_jacsat(w, b) == inst[3]
  expect = {8: 155, 12: 1249, 16: 19985}.get(b)
  if run_cpu:
    cell("ecdsa_b%d" % b, args, expect, check)
  else:  # GPU only (CPU wall too slow for big cells)
    st_g = {}
    t0 = time.perf_counter()
    w_g = jacsat_cuda.solve(*args, stats=st_g, force_gpu=True)
    dt_g = time.perf_counter() - t0
    ok = check(w_g)
    print("%-16s gpu-only: nodes=%-6d %7.2fs | expect=%s ok=%s"
          % ("ecdsa_b%d" % b, st_g["nodes"], dt_g, expect, ok), flush=True)
    assert expect is None or st_g["nodes"] == expect
    assert ok


def main():
  big = [int(x) for x in sys.argv[1:]]
  cls, nv = gen_rand3(100, 0)
  cell("rand3_100_0", pack(cls, nv), 7247, lambda w: w is None)
  ecdsa_cell(8)
  ecdsa_cell(12)
  for b in big:
    ecdsa_cell(b, run_cpu=False)
  print("PARITY GATE: PASS", flush=True)


if __name__ == "__main__":
  main()
