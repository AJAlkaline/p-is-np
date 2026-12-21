#!/usr/bin/env python3
"""jacsat_cuda.py — CUDA port of jacsat's propagation core.

The CPU solver's per-node cost lives in _propagate: bit-parallel mask
math on Python bigints m bits wide (m = clause count). Bigints are
memory-bandwidth C loops; the interpreter pays us-scale overhead per
op, and at b16 that is ~98 ms/node. This module moves the four wide
masks (sat + the 3 counter planes c0/c1/ovf) plus known/vals into
GPU-resident uint64 word arrays and runs the BCP fixpoint as
word-parallel CUDA kernels (CuPy RawKernel). Search control, branch
scoring, the GF(2) lazy basis scan, Newton, leaf, and all setup
(recover_xors / xor_basis / linear_step) stay on the host, reused from
jacsat itself — the GPU replaces exactly the hot wide-mask plane math.

PARITY CONTRACT: BCP fixpoints are confluent (the forced SET is unique
regardless of application order) and with LEARN off the conflict clause
id is unused, so the GPU fixpoint returns the same (known, vals, unsat)
as the CPU fixpoint at every node and the search tree is bit-identical.
Node counts must match jacsat exactly (rand3 n100 s0: 7247; ecdsa b8:
155; b12: 1249; b16: 19985). Verified by synthetictest/cuda_parity.py.

Requires: an NVIDIA GPU + cupy (tested: GTX 980 / CC 5.2,
cupy-cuda11x 13.6). Run with a Python that has cupy:
  C:\\Users\\AJAlk\\miniconda3\\python.exe synthetictest\\cuda_parity.py

Design notes:
- One fixpoint ROUND = 5 kernel launches in a single stream + ONE sync
  (status -> wide -> extract -> force-check -> apply; extract/apply are
  unconditional no-ops on empty masks, conflict writes are discarded by
  the caller's snapshot restore). A fully fused single-block kernel
  would shave the launches but idle 15 of 16 SMs (grid sync needs
  CC >= 6.0); the staged form also lets the host GF(2) scan interleave
  naturally at stalls.
- Measured (GTX 980, this machine, exact node parity at every cell):
  rand3 n100 0.05x (426 clauses = launch-latency bound; solve()
  auto-delegates <4096-clause instances to the CPU path), ecdsa b8
  0.80x, b12 1.4x, b16 2.7x (731.8 s vs ~1980 s CPU). The win scales
  with clause-mask width; the per-round floor is one ~66 us sync.
- Deltas (decisions, unit batches, GF(2)-forced masks) travel as n-bit
  bitmask words; apply_batch consumes them directly — no per-var
  integer lists anywhere on the hot path.
- Planes live in global memory; the hot set (b16: ~59 KB over 4 planes)
  sits in L2. Backtrack snapshots are device-to-device copies (~us).
- Deterministic: conflict selection is atomicMin on clause index; unit
  extraction is order-independent by construction (atomicOr into
  per-sign force masks; a sign collision is exactly the CPU's
  double-force conflict); host orchestration is a fixed code path.
- Not ported (default-off research flags, documented in jacsat.py):
  LEARN/BACKJUMP (shelved), MEMO/MEMO_FORCE (inert), LOOKAHEAD (probe
  state clones — possible via snapshot()/restore() but unmeasured
  here). CHB is host-side and IS supported. PHASE_SAVE, LIN_DEPTH,
  BRANCH_HOOK, DECIDE_HOOK behave as in jacsat.
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
  sys.path.insert(0, HERE)

import jacsat as J  # pure-python host machinery: setup, GF(2), newton, leaf

cp = None  # lazy: imported by _bootstrap() on first GPU solve


def _bootstrap():
  """Import cupy, fixing Windows DLL resolution for pip-installed CUDA
  (nvidia-cuda-*-cu11 ship DLLs under site-packages/nvidia/*/bin, which
  neither the OS loader nor NVRTC's internal LoadLibrary sees without
  help) and conda's MKL (Library/bin)."""
  global cp
  if cp is not None:
    return cp
  if os.name == "nt":
    root = os.path.dirname(sys.executable)
    sp = os.path.join(root, "Lib", "site-packages")
    extra = [os.path.join(root, "Library", "bin")]
    nv = os.path.join(sp, "nvidia")
    if os.path.isdir(nv):
      for pkg in os.listdir(nv):
        b = os.path.join(nv, pkg, "bin")
        if os.path.isdir(b):
          extra.append(b)
    for p in extra:
      if os.path.isdir(p):
        try:
          os.add_dll_directory(p)
        except OSError:
          pass
    os.environ["PATH"] = os.pathsep.join(extra) + os.pathsep + \
        os.environ.get("PATH", "")
  import cupy as _cp
  cp = _cp
  return cp


_CUDA_SRC = r"""
typedef unsigned long long u64;
typedef unsigned int u32;

// Apply a batch of newly-known vars (per-sign bitmasks fpos/fneg over
// n bits) to the planes: per-var occurrence ripple (planes_apply) + sat
// update. Grid-stride over clause words; the per-var loop is sequential
// but decrements commute, so any order gives the same planes.
extern "C" __global__
void apply_batch(const u64* __restrict__ occ, const u64* __restrict__ posr,
                 const u64* __restrict__ negr, const u64* __restrict__ narrow,
                 const u64* __restrict__ fpos, const u64* __restrict__ fneg,
                 u64* sat, u64* c0, u64* c1, u64* ovf,
                 u64* known, u64* vals, int W, int Nw) {
  int w = blockIdx.x * blockDim.x + threadIdx.x;
  if (w >= W) return;
  u64 l_sat = sat[w];
  u64 l_c0 = c0[w], l_c1 = c1[w], l_ovf = ovf[w];
  u64 pre = (~l_sat) & narrow[w];  // unsatisfied narrow before the batch
  for (int j = 0; j < Nw; j++) {
    u64 t = fpos[j] | fneg[j];
    while (t) {
      int b = __ffsll((long long)t) - 1;
      t &= t - 1;
      int v = j * 64 + b;
      int sgn = (int)((fpos[j] >> b) & 1ULL);
      u64 lit = occ[(long long)v * W + w] & pre;
      if (lit) {
        u64 b1 = lit & ~l_c0;  l_c0 ^= lit;
        u64 b2 = b1 & ~l_c1;   l_c1 ^= b1;
        l_ovf ^= b2;
      }
      l_sat |= sgn ? posr[(long long)v * W + w]
                   : negr[(long long)v * W + w];
    }
  }
  sat[w] = l_sat; c0[w] = l_c0; c1[w] = l_c1; ovf[w] = l_ovf;
  if (w < Nw) {
    u64 fk = fpos[w] | fneg[w];
    known[w] |= fk;
    vals[w] = (vals[w] & ~fk) | (fpos[w] & fk);
  }
}

// Cold build of sat from an initial assignment (thread per word).
extern "C" __global__
void cold_sat(const u64* __restrict__ posr, const u64* __restrict__ negr,
              const u64* __restrict__ known, const u64* __restrict__ vals,
              u64* sat, int W, int Nw) {
  int w = blockIdx.x * blockDim.x + threadIdx.x;
  if (w >= W) return;
  u64 s = 0;
  for (int j = 0; j < Nw; j++) {
    u64 t = known[j];
    while (t) {
      int b = __ffsll((long long)t) - 1;
      t &= t - 1;
      int v = j * 64 + b;
      s |= ((vals[j] >> b) & 1ULL) ? posr[(long long)v * W + w]
                                   : negr[(long long)v * W + w];
    }
  }
  sat[w] = s;
}

// Cold build of the counter planes (thread per narrow unsat clause).
extern "C" __global__
void cold_planes(const int* __restrict__ rowoff, const int* __restrict__ rowvar,
                 const u64* __restrict__ known, const u64* __restrict__ narrow,
                 const u64* __restrict__ sat, u64* c0, u64* c1, u64* ovf,
                 int m) {
  int c = blockIdx.x * blockDim.x + threadIdx.x;
  if (c >= m) return;
  int w = c >> 6, b = c & 63;
  if (!((narrow[w] >> b) & 1ULL)) return;
  if ((sat[w] >> b) & 1ULL) return;     // satisfied: no count
  int cnt = 0;
  for (int k = rowoff[c]; k < rowoff[c + 1]; k++) {
    int v = rowvar[k];
    if (!((known[v >> 6] >> (v & 63)) & 1ULL)) cnt++;
  }
  u64 bit = 1ULL << b;
  if (cnt & 1) atomicOr(&c0[w], bit);
  if (cnt & 2) atomicOr(&c1[w], bit);
  if (cnt & 4) atomicOr(&ovf[w], bit);
}

// Status: unsat any-vote, narrow empty-clause conflict (atomicMin on
// clause index+1), and the narrow unit bitmask for extraction.
extern "C" __global__
void status_kernel(const u64* __restrict__ sat, const u64* __restrict__ c0,
                   const u64* __restrict__ c1, const u64* __restrict__ ovf,
                   const u64* __restrict__ narrow,
                   const u64* __restrict__ maskall,
                   u64* units, u32* flags, int W) {
  int w = blockIdx.x * blockDim.x + threadIdx.x;
  if (w >= W) return;
  u64 u = maskall[w] & ~sat[w];
  if (u) atomicOr(&flags[0], 1u);
  u64 un = u & narrow[w];
  u64 conf = un & ~(c0[w] | c1[w] | ovf[w]);
  while (conf) {
    int b = __ffsll((long long)conf) - 1;
    atomicMin(&flags[1], (u32)(w * 64 + b + 1));   // clause idx + 1
    conf &= conf - 1;
  }
  units[w] = un & c0[w] & ~c1[w] & ~ovf[w];
  if (units[w]) atomicOr(&flags[2], 1u);           // units exist
}

// Wide clauses (width > 7): exact free-literal scan, thread per clause.
extern "C" __global__
void wide_scan(const int* __restrict__ widecl, const int* __restrict__ rowoff,
               const int* __restrict__ rowvar, const int* __restrict__ rowsgn,
               const u64* __restrict__ known, const u64* __restrict__ sat,
               int wcount, u64* fpos, u64* fneg, u32* flags) {
  int i = blockIdx.x * blockDim.x + threadIdx.x;
  if (i >= wcount) return;
  int c = widecl[i];
  if ((sat[c >> 6] >> (c & 63)) & 1ULL) return;   // satisfied
  int cnt = 0, fv_ = -1, fs = 0;
  for (int k = rowoff[c]; k < rowoff[c + 1]; k++) {
    int v = rowvar[k];
    if ((known[v >> 6] >> (v & 63)) & 1ULL) continue;
    cnt++;
    if (cnt > 1) break;
    fv_ = v; fs = rowsgn[k];
  }
  if (cnt == 0) {
    atomicMin(&flags[1], (u32)(c + 1));
  } else if (cnt == 1) {
    u64 bit = 1ULL << (fv_ & 63);
    if (fs) atomicOr(&fpos[fv_ >> 6], bit);
    else atomicOr(&fneg[fv_ >> 6], bit);
    atomicOr(&flags[4], 1u);               // forced something this round
  }
}

// Narrow unit extraction: thread per unit-clause word; per-sign force
// masks make the same-var-opposite-sign collision a detectable AND.
extern "C" __global__
void extract_units(const u64* __restrict__ units,
                   const int* __restrict__ rowoff,
                   const int* __restrict__ rowvar,
                   const int* __restrict__ rowsgn,
                   const u64* __restrict__ known,
                   u64* fpos, u64* fneg, u32* flags_e, int W) {
  int w = blockIdx.x * blockDim.x + threadIdx.x;
  if (w >= W) return;
  u64 t = units[w];
  while (t) {
    int b = __ffsll((long long)t) - 1;
    t &= t - 1;
    int c = w * 64 + b;
    for (int k = rowoff[c]; k < rowoff[c + 1]; k++) {
      int v = rowvar[k];
      if ((known[v >> 6] >> (v & 63)) & 1ULL) continue;
      u64 bit = 1ULL << (v & 63);
      if (rowsgn[k]) atomicOr(&fpos[v >> 6], bit);
      else atomicOr(&fneg[v >> 6], bit);
      atomicOr(&flags_e[4], 1u);           // forced something this round
      break;   // unit: exactly one free literal
    }
  }
}

// Sign-collision check: a var forced both ways this round is exactly
// the CPU's double-force conflict.
extern "C" __global__
void force_check(const u64* __restrict__ fpos, const u64* __restrict__ fneg,
                 int Nw, u32* flags) {
  int w = blockIdx.x * blockDim.x + threadIdx.x;
  if (w >= Nw) return;
  if (fpos[w] & fneg[w]) atomicOr(&flags[3], 1u);
}
"""


def _mask(val, words):
  """Host bigint -> device uint64 word array (little-endian words)."""
  return cp.frombuffer(val.to_bytes(words * 8, "little"), dtype=cp.uint64)


def _int(arr):
  """Device uint64 word array -> host bigint."""
  return int.from_bytes(cp.asnumpy(arr).tobytes(), "little")


class Pipe:
  """GPU-resident instance: column masks, clause rows (CSR), kernels."""

  def __init__(self, pos, neg, m, n):
    _bootstrap()
    self.pos, self.neg = pos, neg  # host bigints (newton/leaf/scoring)
    self.m, self.n = m, n
    W = (m + 63) // 64
    Nw = (n + 63) // 64
    self.W, self.Nw = W, Nw
    posA = np.zeros((n, W), dtype=np.uint64)
    negA = np.zeros((n, W), dtype=np.uint64)
    col_c = [[] for _ in range(m)]
    for v in range(n):
      p, g = pos[v], neg[v]
      posA[v] = np.frombuffer(p.to_bytes(W * 8, "little"), dtype=np.uint64)
      negA[v] = np.frombuffer(g.to_bytes(W * 8, "little"), dtype=np.uint64)
      t = p
      while t:
        lb = t & -t
        col_c[lb.bit_length() - 1].append((v, 1))
        t &= t - 1
      t = g
      while t:
        lb = t & -t
        col_c[lb.bit_length() - 1].append((v, 0))
        t &= t - 1
    rowvar, rowsgn, rowoff = [], [], [0]
    widecl = []
    narrow = np.zeros(W, dtype=np.uint64)
    for c in range(m):
      lits = col_c[c]
      for vv, ss in lits:
        rowvar.append(vv)
        rowsgn.append(ss)
      rowoff.append(len(rowvar))
      if len(lits) <= 7:
        narrow[c >> 6] |= np.uint64(1) << np.uint64(c & 63)
      else:
        widecl.append(c)
    maskall = np.zeros(W, dtype=np.uint64)
    full, rem = divmod(m, 64)
    maskall[:full] = np.uint64(0xFFFFFFFFFFFFFFFF)
    if rem:
      maskall[full] = (np.uint64(1) << np.uint64(rem)) - np.uint64(1)
    self.posr = cp.asarray(posA)
    self.negr = cp.asarray(negA)
    self.occr = cp.asarray(posA | negA)
    self.rowoff = cp.asarray(np.asarray(rowoff, dtype=np.int32))
    self.rowvar = cp.asarray(np.asarray(rowvar, dtype=np.int32))
    self.rowsgn = cp.asarray(np.asarray(rowsgn, dtype=np.int32))
    self.widecl = cp.asarray(np.asarray(widecl, dtype=np.int32))
    self.wcount = len(widecl)
    self.narrow = cp.asarray(narrow)
    self.maskall = cp.asarray(maskall)
    self.k_apply = cp.RawKernel(_CUDA_SRC, "apply_batch")
    self.k_colds = cp.RawKernel(_CUDA_SRC, "cold_sat")
    self.k_coldp = cp.RawKernel(_CUDA_SRC, "cold_planes")
    self.k_status = cp.RawKernel(_CUDA_SRC, "status_kernel")
    self.k_wide = cp.RawKernel(_CUDA_SRC, "wide_scan")
    self.k_extract = cp.RawKernel(_CUDA_SRC, "extract_units")
    self.k_fcheck = cp.RawKernel(_CUDA_SRC, "force_check")

  def grid(self, words):
    return ((words + 255) // 256,), (256,)


class State:
  """GPU-resident propagation state (the st[] equivalent): planes +
  known/vals, plus the host mirror of known/vals (known_h/vals_h) and
  the lazy-basis-scan bookmark (lin_seen), all snapshot together."""

  def __init__(self, pipe):
    self.pipe = pipe
    W, Nw = pipe.W, pipe.Nw
    self.sat = cp.zeros(W, dtype=cp.uint64)
    self.c0 = cp.zeros(W, dtype=cp.uint64)
    self.c1 = cp.zeros(W, dtype=cp.uint64)
    self.ovf = cp.zeros(W, dtype=cp.uint64)
    self.known = cp.zeros(Nw, dtype=cp.uint64)
    self.vals = cp.zeros(Nw, dtype=cp.uint64)
    self.units = cp.zeros(W, dtype=cp.uint64)
    self.fpos = cp.zeros(Nw, dtype=cp.uint64)
    self.fneg = cp.zeros(Nw, dtype=cp.uint64)
    self.flags = cp.zeros(8, dtype=cp.uint32)
    self.built = False
    self.known_h = 0
    self.vals_h = 0
    self.dirty = False      # device known/vals ahead of the host mirror
    self.lin_seen = -1  # host bigint known-mask at last basis scan

  def snapshot(self):
    return (self.sat.copy(), self.c0.copy(), self.c1.copy(),
            self.ovf.copy(), self.known.copy(), self.vals.copy(),
            self.known_h, self.vals_h, self.lin_seen)

  def restore(self, snap):
    (self.sat[:], self.c0[:], self.c1[:], self.ovf[:], self.known[:],
     self.vals[:]) = snap[:6]
    self.known_h, self.vals_h, self.lin_seen = snap[6:]
    self.dirty = False  # snapshots are only taken with a clean mirror


def gpu_propagate(pipe, st, known_h, vals_h, lin, root, confl, pb=None):
  """GPU mirror of jacsat._propagate: fixpoint of bit-parallel BCP plus
  the host-side GF(2) basis scan at stalls. known_h/vals_h are host
  bigints; the device state caches everything wide. Returns
  (known_h, vals_h, unsat_h) or None on conflict (confl[0] receives the
  clause id, -1 for a GF(2) contradiction, matching the CPU)."""
  masks, rhs_bits, col = lin[0], lin[1], lin[2]
  n = pipe.n
  if not st.built:
    st.known[:] = _mask(known_h, pipe.Nw)
    st.vals[:] = _mask(vals_h, pipe.Nw)
    pipe.k_colds(*pipe.grid(pipe.W), (pipe.posr, pipe.negr, st.known,
                                      st.vals, st.sat, pipe.W, pipe.Nw))
    pipe.k_coldp(*pipe.grid(pipe.m), (pipe.rowoff, pipe.rowvar, st.known,
                                      pipe.narrow, st.sat, st.c0, st.c1,
                                      st.ovf, pipe.m))
    st.built = True
    st.known_h, st.vals_h = known_h, vals_h
  else:
    if st.dirty:          # device state ran ahead during unit rounds
      st.known_h = _int(st.known)
      st.vals_h = _int(st.vals)
      st.dirty = False
    delta = known_h & ~st.known_h
    if delta:
      st.fpos[:] = _mask(vals_h & delta, pipe.Nw)
      st.fneg[:] = _mask(delta & ~vals_h, pipe.Nw)
      pipe.k_apply(*pipe.grid(pipe.W), (pipe.occr, pipe.posr, pipe.negr,
                                        pipe.narrow, st.fpos, st.fneg,
                                        st.sat, st.c0, st.c1, st.ovf,
                                        st.known, st.vals, pipe.W, pipe.Nw))
      st.known_h, st.vals_h = known_h, vals_h
  while True:
    # One launch stream + ONE sync per round. status/wide/extract/fcheck/
    # apply run unconditionally (extract/apply no-op on empty masks); if a
    # conflict is flagged, apply's writes are discarded by the caller's
    # snapshot restore.
    st.flags.fill(0)
    st.flags[1:2].fill(np.uint32(0xFFFFFFFF))
    st.fpos.fill(0)
    st.fneg.fill(0)
    pipe.k_status(*pipe.grid(pipe.W), (st.sat, st.c0, st.c1, st.ovf,
                                       pipe.narrow, pipe.maskall,
                                       st.units, st.flags, pipe.W))
    if pipe.wcount:
      pipe.k_wide(*pipe.grid(pipe.wcount), (pipe.widecl, pipe.rowoff,
                                            pipe.rowvar, pipe.rowsgn,
                                            st.known, st.sat, pipe.wcount,
                                            st.fpos, st.fneg, st.flags))
    pipe.k_extract(*pipe.grid(pipe.W), (st.units, pipe.rowoff,
                                        pipe.rowvar, pipe.rowsgn,
                                        st.known, st.fpos, st.fneg,
                                        st.flags, pipe.W))
    pipe.k_fcheck(*pipe.grid(pipe.Nw), (st.fpos, st.fneg, pipe.Nw,
                                        st.flags))
    pipe.k_apply(*pipe.grid(pipe.W), (pipe.occr, pipe.posr, pipe.negr,
                                      pipe.narrow, st.fpos, st.fneg,
                                      st.sat, st.c0, st.c1, st.ovf,
                                      st.known, st.vals, pipe.W, pipe.Nw))
    fl = cp.asnumpy(st.flags)               # the round's single sync
    if not fl[0] & 1:
      st.known_h = _int(st.known)
      st.vals_h = _int(st.vals)
      st.dirty = False
      return st.known_h, st.vals_h, 0      # SAT
    if fl[1] != 0xFFFFFFFF:
      confl[0] = int(fl[1]) - 1
      return None                           # empty clause
    if fl[3]:                               # double force: conflict
      confl[0] = -1
      return None
    if fl[4]:                               # units forced this round
      st.dirty = True                       # device ahead of host mirror
      continue
    # BCP stalled -> host-side linear forcing over the fresh mirror
    st.known_h = _int(st.known)
    st.vals_h = _int(st.vals)
    st.dirty = False
    new_k = new_v = 0
    if root:  # full re-elimination over the substituted basis rows
      out = J.linear_step(masks, rhs_bits, st.known_h, st.vals_h, n)
      if out is None:
        confl[0] = -1
        return None
      new_k, new_v = out
    else:    # lazy scan of the basis rows over the host mirror
      if st.lin_seen < 0:
        aff = (1 << len(masks)) - 1
      else:
        aff = 0
        t = st.known_h & ~st.lin_seen
        while t:
          lb = t & -t
          aff |= col[lb.bit_length() - 1]
          t &= t - 1
      st.lin_seen = st.known_h
      t = aff
      while t:
        lb = t & -t
        ri = lb.bit_length() - 1
        em = masks[ri]
        un = em & ~st.known_h
        if un == 0:
          if ((em & st.vals_h).bit_count() & 1) != (rhs_bits >> ri) & 1:
            confl[0] = -1                   # GF(2) contradiction
            return None
        elif un & (un - 1) == 0:
          need = ((rhs_bits >> ri) & 1) ^ \
              ((em & st.known_h & st.vals_h).bit_count() & 1)
          if new_k & un and bool(new_v & un) != bool(need):
            confl[0] = -1                   # rows force both ways
            return None
          new_k |= un
          if need:
            new_v |= un
        t &= t - 1
    if new_k == 0 and pb is not None:
      pres = pb(st.known_h, st.vals_h)      # pseudo-Boolean plugin
      if pres is None:
        confl[0] = -3
        return None
      new_k, new_v = pres
      if new_k & st.known_h:
        return None                         # plugin re-forced a known var
    if new_k == 0:                          # genuine stall
      unsat_h = ((1 << pipe.m) - 1) & ~_int(st.sat)
      return st.known_h, st.vals_h, unsat_h
    # apply host-forced vars (GF(2) / plugin) on device
    st.fpos[:] = _mask(new_v & new_k, pipe.Nw)
    st.fneg[:] = _mask(new_k & ~new_v, pipe.Nw)
    pipe.k_apply(*pipe.grid(pipe.W), (pipe.occr, pipe.posr, pipe.negr,
                                      pipe.narrow, st.fpos, st.fneg,
                                      st.sat, st.c0, st.c1, st.ovf,
                                      st.known, st.vals, pipe.W, pipe.Nw))
    st.known_h |= new_k
    st.vals_h = (st.vals_h & ~new_k) | (new_v & new_k)


def solve(pos, neg, all_c, n, newton_steps=6, leaf_vars=16, stats=None,
          use_xor=True, pb=None, force_gpu=False):
  """Full pipeline, drop-in for jacsat.solve with the GPU propagation
  core. Identical argument and return contract (host bigint witness or
  None); identical deterministic tree (see the parity contract in the
  module docstring). Instances under ~4k clauses lose to CPU bigints
  (launch latency dominates); those delegate to jacsat.solve unless
  force_gpu=True (used by the parity harness to exercise the GPU path
  at small widths)."""
  _bootstrap()
  m0 = all_c.bit_count()
  if not force_gpu and m0 < 4096:
    return J.solve(pos, neg, all_c, n, newton_steps, leaf_vars, stats,
                   use_xor, pb)
  if stats is not None:
    stats.update(nodes=0, max_depth=0, newton_calls=0, leaf_calls=0)
  if isinstance(pos, list):  # never mutate inputs
    pos, neg = pos[:], neg[:]
  lin = (J.xor_basis(J.recover_xors(pos, neg, all_c.bit_count()), n)
         if use_xor else ([], 0, [0] * n, 1))
  if lin is None:
    return None
  if J.counting_contradiction(pos, neg, all_c, n):
    return None
  orig = (1 << m0) - 1
  rows, _wide0 = J.build_rows(pos, neg, m0)
  occ_h = [pos[v] | neg[v] for v in range(n)]  # host, for newton
  all_v = (1 << n) - 1
  pipe = Pipe(pos, neg, m0, n)
  confl = [-1]
  phase = [True] * n
  decs = []
  if J.CHB:
    act = [0.0] * n
    chb_n = [0]

    def chb_bump(vs):
      chb_n[0] += 1
      for v in vs:
        act[v] += 1.0
      if chb_n[0] % J.CHB_DECAY == 0:
        for i in range(n):
          act[i] *= 0.5

  sys.setrecursionlimit(max(sys.getrecursionlimit(), 2 * n + 1000))

  def search(known, vals, st, depth):
    if stats is not None:
      stats['nodes'] += 1
      stats['max_depth'] = max(stats['max_depth'], depth)
    while True:
      confl[0] = -2
      out = gpu_propagate(pipe, st, known, vals, lin,
                          depth < J.LIN_DEPTH, confl, pb)
      if out is None:
        if depth == 0:
          return None
        if J.CHB:
          if confl[0] >= 0:
            chb_bump([v for v, _sgn in rows[confl[0]]])
          else:
            chb_bump([v for v, _b in decs])
        return ("BJ", depth - 1)  # chronological retreat
      known, vals, unsat = out
      if unsat == 0:
        return vals & known
      if newton_steps and (depth == 0 or (unsat & orig).bit_count() <= 24):
        if stats is not None:
          stats['newton_calls'] += 1
        w = J.newton(pos, neg, orig, n, known, vals, newton_steps, rows,
                     occ_h)
        if w is not None:
          return w
      free = all_v & ~known
      if free.bit_count() <= leaf_vars:
        if stats is not None:
          stats['leaf_calls'] += 1
        r = J.leaf(pos, neg, unsat & orig, free, n)
        if r is not None:
          return (vals & known) | r
        if depth == 0:
          return None
        if J.CHB:
          chb_bump([v for v, _b in decs])
        return ("BJ", depth - 1)
      sample = 0  # <=64 unsatisfied clauses stand in for the full mask
      t = unsat & orig
      for _ in range(64):
        if not t:
          break
        sample |= t & -t
        t &= t - 1
      cand = free
      if J.BRANCH_HOOK:
        boost = J.BRANCH_HOOK(free, known, vals, unsat & orig, depth, None)
        if boost:
          cand = free & boost or free
      elif sample:
        sv = 0
        t = sample
        while t:
          lb = t & -t
          for sv_v, _sgn in rows[lb.bit_length() - 1]:
            sv |= 1 << sv_v
          t &= t - 1
        cand = free & sv
      best, score = 0, -1
      t = cand
      while t:
        lb = t & -t
        v = lb.bit_length() - 1
        s = ((pos[v] | neg[v]) & sample).bit_count()
        if s > score:
          best, score = lb, s
        t &= t - 1
      if J.CHB:
        best, score = 0, -1.0
        t = cand
        while t:
          lb = t & -t
          a = act[lb.bit_length() - 1]
          if a > score:
            best, score = lb, a
          t &= t - 1
      snap = st.snapshot()
      bv = best.bit_length() - 1
      if J.DECIDE_HOOK:
        J.DECIDE_HOOK(bv, depth)
      for bval in ((phase[bv], not phase[bv]) if J.PHASE_SAVE
                   else (True, False)):
        phase[bv] = bval
        decs.append((bv, bval))
        r = search(known | best, (vals | best) if bval else (vals & ~best),
                   st, depth + 1)
        decs.pop()
        if isinstance(r, int):
          return r
        st.restore(snap)
        if r is None:
          return None
        if r[1] < depth:
          return r  # backjump target is above this frame
        # r[1] == depth: this polarity's subtree is dead; try the other
      return None if depth == 0 else ("BJ", depth - 1)

  r = search(0, 0, State(pipe), 0)
  while isinstance(r, tuple):  # defensive: never taken with LEARN off
    r = search(0, 0, State(pipe), 0)
  return r
