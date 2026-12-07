#!/usr/bin/env python3
"""structured_factor.py — does an added GF(2)-linear *layer* help jacsat
crack a nonlinear core?

Microcosm of the key-extraction question. The nonlinear core is a
bits x bits multiplier CNF (A * B = N): a Tseitin circuit encoding IS a
per-operation multilayered clause set already — every AND / XOR / full
adder gets its own variables and clause group, and jacsat's XOR recovery
already fires on the gate clauses at f = 0 (the control). The added
layer encodes

    B[i] = A[(i+3) % bits] ^ A[(i+10) % bits]

as 3-XOR clause quads for a fraction f of the bit positions — the analog
of a GF(2)-linear nonce/key relation (an LFSR-class RNG bug) layered on
top of the nonlinear core. f = 0 is pure factoring; f = 1 exposes the
full linear layer. If multilayered clause sets beat nonlinearity, wall
time must collapse as f grows — the exponential-in-bits trend is the
verdict either way.

  python structured_factor.py             # sweep the matrix (timeouts)
  python structured_factor.py run BITS F  # one measurement, one CSV row

jacsat is imported from the repo ROOT (this folder holds a stale copy).
"""
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)  # beat this script's own directory on sys.path
import jacsat  # noqa: E402

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT, jacsat.__file__

TAPS = (3, 10)  # tap distance 7: coprime with 9, 12, 15 -> L has corank 1


def is_prime(x):
  if x < 2:
    return False
  r = int(x**0.5)
  for d in range(2, r + 1):
    if x % d == 0:
      return False
  return True


def mix(v, bits):
  """L: GF(2)^bits -> GF(2)^bits, out_i = v_{i+3} ^ v_{i+10} (circulant)."""
  a, b = TAPS
  return sum(
      (((v >> ((i + a) % bits)) ^ (v >> ((i + b) % bits))) & 1) << i
      for i in range(bits)
  )


def pick_pq(bits):
  """First bits-bit prime p whose image q = L(p) is also a bits-bit prime:
  hardest semiprime core, exact linear layer, reproducible."""
  lo, hi = 1 << (bits - 1), 1 << bits
  for p in range(lo | 1, hi, 2):
    if not is_prime(p):
      continue
    q = mix(p, bits)
    if lo <= q < hi and is_prime(q):
      return p, q
  raise RuntimeError(f"no (p, L(p)) prime pair at {bits} bits")


def add_xor3(cls, x, y, z, target):
  """x ^ y ^ z == target as four 3-clauses (jacsat's recoverable form)."""
  for bx in (0, 1):
    for by in (0, 1):
      for bz in (0, 1):
        if (bx ^ by ^ bz) != target:
          cls.append([(x, bx == 0), (y, by == 0), (z, bz == 0)])


def build(bits, f):
  from clausegenerator import gen_factoring_circuit_sat

  p, q = pick_pq(bits)
  cls, n, _ = gen_factoring_circuit_sat(p, q, bits)
  A = list(range(bits))
  B = list(range(bits, 2 * bits))
  k = int(round(f * bits))
  S = sorted({(i * bits) // k for i in range(k)}) if k else []
  a, b = TAPS
  for i in S:  # B[i] ^ A[i+3] ^ A[i+10] = 0
    add_xor3(cls, B[i], A[(i + a) % bits], A[(i + b) % bits], 0)
  return cls, n, p, q, S


def pack(cls, n):
  pos = [0] * n
  neg = [0] * n
  for c, clause in enumerate(cls):
    for v, s in clause:
      (pos if s else neg)[v] |= 1 << c
  return pos, neg, (1 << len(cls)) - 1


def run(bits, f):
  cls, n, p, q, S = build(bits, f)
  pos, neg, all_c = pack(cls, n)
  # Plant check: fix the input bits A=p, B=q; BCP must flow through every
  # gate of the circuit to a fully satisfied state (validates the encoding).
  out = jacsat.propagate(pos, neg, all_c, n, [], (1 << (2 * bits)) - 1, p | (q << bits))
  assert out is not None and out[2] == 0, "planted (p, q) fails its own encoding"

  eqs = jacsat.recover_xors(pos, neg, all_c.bit_count())
  eqset = set(eqs)
  a, b = TAPS
  want = [
      ((1 << (bits + i)) | (1 << ((i + a) % bits)) | (1 << ((i + b) % bits)), 0)
      for i in S
  ]
  got = sum(1 for w in want if w in eqset)

  t0 = time.perf_counter()
  w = jacsat.solve(pos, neg, all_c, n)
  el = time.perf_counter() - t0

  if w is None:
    result, mul_ok, rel_ok = "UNSAT", False, False  # would be a bug: planted SAT
  else:
    result = "SAT"
    A = sum(((w >> i) & 1) << i for i in range(bits))
    Bv = sum(((w >> (bits + i)) & 1) << i for i in range(bits))
    mul_ok = A * Bv == p * q
    rel_ok = all(
        ((Bv >> i) & 1) == (((A >> ((i + a) % bits)) ^ (A >> ((i + b) % bits))) & 1)
        for i in S
    )
  print(
      "bits=%d,f=%.2f,p=%d,q=%d,vars=%d,clauses=%d,eqs=%d,layer_eqs=%d/%d,"
      "result=%s,sec=%.3f,mul_ok=%s,rel_ok=%s"
      % (bits, f, p, q, n, len(cls), len(eqs), got, len(S), result, el, mul_ok, rel_ok)
  )


def sweep():
  print("bits,f,p,q,vars,clauses,eqs,layer_eqs,result,sec,mul_ok,rel_ok")
  for bits in (9, 12, 15):
    for f in (0.0, 0.25, 0.5, 1.0):
      try:
        r = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "run", str(bits), str(f)],
            capture_output=True,
            text=True,
            timeout=180,
        )
        lines = r.stdout.strip().splitlines()
        print(lines[-1] if lines else f"bits={bits},f={f},ERROR: {r.stderr.strip()[-300:]}", flush=True)
      except subprocess.TimeoutExpired:
        print(f"bits={bits},f={f:.2f},result=TIMEOUT(180s)", flush=True)


if __name__ == "__main__":
  if len(sys.argv) >= 4 and sys.argv[1] == "run":
    run(int(sys.argv[2]), float(sys.argv[3]))
  else:
    sweep()
