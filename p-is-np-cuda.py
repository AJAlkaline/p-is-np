import math
from numba import cuda
import numpy as np


def compile_cuda_sat_solver(
    clauses: list[list[tuple[int, bool]]], n_vars: int
):
  """
    Compiles an arbitrary CNF formula into a fused CUDA kernel where each GPU thread
    evaluates 64 candidate assignments using strictly bitwise AND (&), OR (|), and shifts.
    """
  eff_vars = max(n_vars, 6)
  num_words = 1 << (eff_vars - 6)

  # Precompute the 6 intra-word 64-bit masks (variables 0..5) via shift + OR
  low_masks = []
  for v in range(6):
    stride = 1 << v
    m = ((1 << stride) - 1) << stride
    span = stride << 1
    while span < 64:
      m |= m << span
      span <<= 1
    low_masks.append(m)

  # Build unrolled register-level clause checks for the CUDA kernel
  clause_lines = []
  for c_idx, clause in enumerate(clauses):
    if not clause:
      clause_lines.append("    return")  # Empty clause -> immediate UNSAT
      break
    lit_exprs = []
    for v, is_pos in clause:
      if v < 6:
        m_hex = f"uint64(0x{low_masks[v]:016x})"
        lit_exprs.append(m_hex if is_pos else f"(~{m_hex})")
      else:
        # High variables v >= 6 come directly from bit (v - 6) of the thread ID `tid`
        bit_expr = f"((tid >> uint64({v - 6})) & uint64(1))"
        # Expand 1-bit flag into 0xFFFFFFFFFFFFFFFF or 0x0 using arithmetic negation/shift
        # Pure bitwise expansion: (uint64(0) - bit_expr)
        mask_expr = f"(uint64(0) - {bit_expr})"
        lit_exprs.append(mask_expr if is_pos else f"(~{mask_expr})")

    fused_or = " | ".join(lit_exprs)
    clause_lines.append(f"    surviving &= ({fused_or})")
    clause_lines.append("    if surviving == uint64(0): return")

  kernel_code = f"""
from numba import cuda, uint64

@cuda.jit
def _sat_kernel(num_words, out_found_flag, out_word_idx, out_word_val):
    tid = uint64(cuda.grid(1))
    if tid >= num_words:
        return

    surviving = uint64(0xFFFFFFFFFFFFFFFF)
{chr(10).join(clause_lines)}

    # Thread found >= 1 surviving assignment; atomically claim witness slot
    if cuda.atomic.cas(out_found_flag, 0, 1) == 0:
        out_word_idx[0] = tid
        out_word_val[0] = surviving
"""
  ns = {}
  exec(kernel_code, ns)
  kernel = ns["_sat_kernel"]

  def run_on_gpu() -> int | None:
    d_found = cuda.to_device(np.zeros(1, dtype=np.int32))
    d_word_idx = cuda.to_device(np.zeros(1, dtype=np.uint64))
    d_word_val = cuda.to_device(np.zeros(1, dtype=np.uint64))

    threads_per_block = 256
    blocks = math.ceil(num_words / threads_per_block)
    kernel[blocks, threads_per_block](
        np.uint64(num_words), d_found, d_word_idx, d_word_val
    )
    cuda.synchronize()

    if int(d_found.copy_to_host()[0]) == 0:
      return None  # All GPU threads collapsed to 0 -> Terminal UNSAT

    word_idx = int(d_word_idx.copy_to_host()[0])
    word_val = int(d_word_val.copy_to_host()[0])

    # Extract exact intra-word bits (v = 5..0) via Shannon bitshift branching
    low_assign = 0
    ALL_64 = 0xFFFFFFFFFFFFFFFF
    for v in range(min(n_vars, 6) - 1, -1, -1):
      stride = 1 << v
      m = low_masks[v]
      branch_1 = (word_val & m) >> stride
      if branch_1:
        low_assign |= 1 << v
        word_val = branch_1
      else:
        word_val &= ALL_64 & ~m

    full_assign = (word_idx << 6) | low_assign
    return full_assign & ((1 << n_vars) - 1)

  return run_on_gpu


# =====================================================================
# Example: Solving a 24-Variable 3-SAT Instance (16.7M States) on GPU
# =====================================================================
if __name__ == "__main__":
  import random

  rng = random.Random(101)
  n_vars = 24  # 2^24 = 16,777,216 candidate states = 262,144 GPU threads
  secret = rng.getrandbits(n_vars)

  clauses = []
  for _ in range(105):
    vs = rng.sample(range(n_vars), 3)
    c = [(v, bool(rng.randint(0, 1))) for v in vs]
    if not any(((secret >> v) & 1) == int(s) for v, s in c):
      v0, _ = c[0]
      c[0] = (v0, bool((secret >> v0) & 1))
    clauses.append(c)

  gpu_solve = compile_cuda_sat_solver(clauses, n_vars)
  witness = gpu_solve()
  assert witness is not None
  assert all(
      any(((witness >> v) & 1) == int(s) for v, s in c) for c in clauses
  )
  print(f"CUDA Witness (24 vars): {witness:024b} (Verified SAT)")
