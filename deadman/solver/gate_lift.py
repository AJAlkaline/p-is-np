"""gate_lift.py — exact quadratic rows for Tseitin-encoded Boolean gates.

A detected gate relates literals L_i = x_i ^ p_i by L_z = L_u * L_v.
Its three-clause CNF encoding is

    (~L_z | L_u)  and  (~L_z | L_v)  and  (L_z | ~L_u | ~L_v).

recover_and_gates() recognizes that encoding for every polarity, hence AND,
NAND, OR and NOR. Each gate yields the exact GF(2) consequence

    x_u*x_v ^ p_v*x_u ^ p_u*x_v ^ x_z = p_z ^ (p_u*p_v).

The row is entailed by the clauses, not assumed from variable names. Multiplying
it by x_u or x_v preserves degree because Boolean variables are idempotent.
These rows can augment anf_lift's native clause equations; they are never SAT
witnesses by themselves. Only RREF contradictions and degree-1 units are read
back into propagation.
"""


def recover_and_gates(rows):
  """Return sorted unique (z, u, v, pz, pu, pv) gates from clause rows.

  rows is jacsat's clause -> [(variable, positive_sign)] representation.
  Support/pattern dictionaries make construction O(number of literals), with
  at most three output choices per ternary pattern.
  """
  binary = {}
  ternary = {}
  for clause in rows:
    if len(clause) not in (2, 3):
      continue
    ordered = sorted((v, int(not sign)) for v, sign in clause)
    support = tuple(v for v, _neg in ordered)
    pattern = tuple(neg for _v, neg in ordered)
    index = binary if len(clause) == 2 else ternary
    index.setdefault(support, set()).add(pattern)

  gates = set()
  for support, patterns in ternary.items():
    for pattern in patterns:
      for zi in range(3):
        ui, vi = (zi + 1) % 3, (zi + 2) % 3
        z, u, v = support[zi], support[ui], support[vi]
        pz = pattern[zi]
        pu, pv = pattern[ui] ^ 1, pattern[vi] ^ 1
        for w, pw in ((u, pu), (v, pv)):
          if z < w:
            key, required = (z, w), (pz ^ 1, pw)
          else:
            key, required = (w, z), (pw, pz ^ 1)
          if required not in binary.get(key, ()):
            break
        else:
          if u > v:
            u, v, pu, pv = v, u, pv, pu
          gates.add((z, u, v, pz, pu, pv))
  return sorted(gates)


def gate_row(gate):
  """(monomial variable masks, rhs) for one exact quadratic gate equation."""
  z, u, v, pz, pu, pv = gate
  monos = [(1 << u) | (1 << v), 1 << z]
  if pv:
    monos.append(1 << u)
  if pu:
    monos.append(1 << v)
  return monos, pz ^ (pu & pv)


def multiply_row(row, variable):
  """Multiply an ANF equation by one Boolean variable, folding x^2=x."""
  monos, rhs = row
  bit = 1 << variable
  parity = set()
  for mon in monos:
    mon |= bit
    if mon in parity:
      parity.remove(mon)
    else:
      parity.add(mon)
  if rhs:
    if bit in parity:
      parity.remove(bit)
    else:
      parity.add(bit)
  return sorted(parity), 0


def gate_rows(gate, multiples=True):
  """Gate equation plus its degree-preserving x_u/x_v consequences."""
  base = gate_row(gate)
  if not multiples:
    return [base]
  _z, u, v, _pz, _pu, _pv = gate
  return [base, multiply_row(base, u), multiply_row(base, v)]


def augment_system(built, extra_rows, max_cols=1 << 16):
  """Append monomial equations to anf_lift.build_system's packed result.

  Existing RHS bits are moved to the new final column. Column order is stable;
  no equation or monomial is truncated unless max_cols is exceeded.
  """
  rows, col_mono, ncols = built
  if rows in ("SATED_EMPTY", "TOOBIG"):
    return built
  col_of = {mon: i for i, mon in enumerate(col_mono)}
  prepared = []
  for monos, rhs in extra_rows:
    mask = 0
    for mon in monos:
      col = col_of.get(mon)
      if col is None:
        col = len(col_mono)
        col_of[mon] = col
        col_mono.append(mon)
        if len(col_mono) > max_cols:
          return "TOOBIG", None, 0
      mask ^= 1 << col
    prepared.append((mask, rhs))
  new_cols = len(col_mono)
  old_mask = (1 << ncols) - 1
  packed = [(row & old_mask) | (((row >> ncols) & 1) << new_cols)
            for row in rows]
  packed.extend(mask | (rhs << new_cols) for mask, rhs in prepared)
  return packed, col_mono, new_cols


def forced_units(rows, col_mono, ncols):
  """RREF already performed: None on 0=1, else {variable: forced_value}."""
  rhs = 1 << ncols
  mask = rhs - 1
  forced = {}
  for row in rows:
    lhs = row & mask
    if not lhs:
      if row & rhs:
        return None
      continue
    if lhs & (lhs - 1):
      continue
    mon = col_mono[lhs.bit_length() - 1]
    if mon and not (mon & (mon - 1)):
      forced[mon.bit_length() - 1] = int(bool(row & rhs))
  return forced


def gate_clauses(gate):
  """The three CNF clauses for a gate; used by validators and encoders."""
  z, u, v, pz, pu, pv = gate
  return [[(z, not (pz ^ 1)), (u, not pu)],
          [(z, not (pz ^ 1)), (v, not pv)],
          [(z, not pz), (u, not (pu ^ 1)), (v, not (pv ^ 1))]]


def validate():
  """Exhaustively verify recovery and equations for all eight polarities."""
  for pz in (0, 1):
    for pu in (0, 1):
      for pv in (0, 1):
        gate = (2, 0, 1, pz, pu, pv)
        clauses = gate_clauses(gate)
        found = recover_and_gates(clauses)
        assert gate in found, (gate, found)
        for candidate in found:
          z, u, v, cz, cu, cv = candidate
          for x in range(8):
            literal = lambda var, p: ((x >> var) & 1) ^ p
            actual = literal(z, cz) == (literal(u, cu) & literal(v, cv))
            encoded = all(any(bool((x >> var) & 1) == sign for var, sign in clause)
                          for clause in gate_clauses(candidate))
            assert actual == encoded, (candidate, x)
        monos, rhs = gate_row(gate)
        for x in range(8):
          parity = rhs
          for mon in monos:
            parity ^= int((x & mon) == mon)
          valid = (((x >> 2) & 1) ^ pz) == ((((x >> 0) & 1) ^ pu) & (((x >> 1) & 1) ^ pv))
          assert parity == int(not valid), (gate, x, monos, rhs)
  print("gate recovery/equations: all polarities and assignments passed")


if __name__ == "__main__":
  validate()
