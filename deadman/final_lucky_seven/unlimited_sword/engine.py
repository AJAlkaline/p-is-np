"""``UnlimitedSword``: the hybrid PB + F_2 + Coppersmith step engine, driven
by a **layered recursive lifter** (``layered.LayeredLifter``).

Propagation core.  The circuit is advanced one 2-adic lift at a time: at
precision level ``k`` the mod-2 Jacobian rows of every gate whose residual
sits at that level are assembled into a single F_2 system and solved at
once (the "matrix layer"), forced bits are fixed, and the next level is
attacked.  Residuals are maintained incrementally -- fixing a bit only
re-substitutes the equations that contain it -- so the whole ladder costs
O(sum of gate sizes) instead of O(depth * circuit).

Around that core:

* **Store B** (F_2 RREF) is shared with the lifter; non-affine residuals in
  <= ``lattice_max_vars`` variables are resolved locally by Coppersmith shift
  rows (``coppersmith.resolve``) and the resulting parity relations injected.
* **Store A** (PB) propagates slack on lifted adders / McCormick envelopes;
  every lifter assignment is mirrored into it, and short F_2 rows are lifted
  back into it as ``sum x_j - 2*sigma = b``.

When propagation stalls the engine branches (DPLL, chronological
backtracking; state snapshotted per decision).
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, Iterator, List, Optional, Set, Tuple

from . import coppersmith
from .circuit import Circuit
from .gf2 import GF2Conflict, GF2System, affine_relations, bits_of
from .layered import LayeredLifter, LiftConflict
from .pb import PBConflict, PBStore


class Conflict(Exception):
    pass


@dataclass
class State:
    gf2: GF2System
    pb: PBStore
    lifter: LayeredLifter
    bridged: Set[Tuple[int, int]] = field(default_factory=set)
    next_aux: int = 0
    depth: int = 0

    @property
    def assignment(self) -> Dict[int, int]:
        return self.lifter.assignment


class UnlimitedSword:
    def __init__(
        self,
        circuit: Circuit,
        *,
        local_max_vars: int = 8,
        lattice_max_vars: int = 4,
        coppersmith_t: int = 2,
        coppersmith_s: int = 0,
        use_lattice: bool = True,
        bridge_max_support: int = 6,
        use_pb: bool = True,
        verbose: bool = False,
    ):
        self.c = circuit
        self.local_max_vars = local_max_vars
        self.lattice_max_vars = lattice_max_vars
        self.t = coppersmith_t
        self.s = coppersmith_s
        self.use_lattice = use_lattice
        self.bridge_max_support = bridge_max_support
        self.use_pb = use_pb
        self.verbose = verbose
        self.stats: Counter = Counter()
        self.last_coppersmith: List[coppersmith.ShiftResult] = []

    # ------------------------------------------------------------------
    def _log(self, *a):
        if self.verbose:
            print("[unlimited_sword]", *a)

    # -- resolver bridged into the lifter -------------------------------
    def _resolver(self, step: "coppersmith.Poly", r: int):
        """Return F_2 rows implied by a non-affine residual, or None/[]"""
        vars_ = step.variables()
        if len(vars_) > self.local_max_vars:
            self.stats["nonlinear_skipped"] += 1
            return None
        self.stats["coppersmith_calls"] += 1
        res = coppersmith.resolve(
            step, r, self.t, self.s,
            use_lattice=self.use_lattice and len(vars_) <= self.lattice_max_vars,
            enum_max_vars=self.local_max_vars,
        )
        self.stats[f"coppersmith_{res.method}"] += 1
        self.last_coppersmith.append(res)
        if res.solutions is None:
            return None
        if not res.solutions:
            raise LiftConflict("no Boolean root of residual")
        vmask = 0
        for j in vars_:
            vmask |= 1 << j
        vecs = []
        for sol in res.solutions:
            m = 0
            for j, b in sol.items():
                if b:
                    m |= 1 << j
            vecs.append(m)
        return affine_relations(vecs, vmask)

    # ------------------------------------------------------------------
    def _mirror_to_pb(self, var: int, val: int) -> None:
        if self.use_pb:
            try:
                self.pb_active.fix(var, val)
            except PBConflict as e:
                raise LiftConflict(f"PB rejects x{var}={val}: {e}")

    def _initial_state(self) -> State:
        gf2 = GF2System()
        pb = PBStore()
        if self.use_pb:
            for a, b, s, q in self.c.pb_adders:
                pb.add_lifted_adder(a, b, s, q)
            for a, b, z in self.c.pb_ands:
                pb.add_mccormick_and(a, b, z)
            for v in range(self.c.nvars):
                pb.declare(v)
        self.pb_active = pb
        lifter = LayeredLifter(
            self.c.equations, gf2,
            resolver=self._resolver, on_assign=self._mirror_to_pb,
        )
        st = State(gf2, pb, lifter, next_aux=self.c.nvars)
        try:
            for mask, rhs in self.c.f2_rows:
                self._add_f2(st, mask, rhs)
            for v, val in self.c.fixed.items():
                self._assign(st, v, val)
        except (Conflict, LiftConflict):
            raise ValueError("circuit constraints are inconsistent at the root")
        return st

    def _snapshot(self, st: State) -> State:
        gf2 = st.gf2.copy()
        pb = st.pb.copy()
        self.pb_active = pb
        lifter = st.lifter.copy(gf2)
        lifter.resolver = self._resolver
        lifter.on_assign = self._mirror_to_pb
        return State(gf2, pb, lifter, set(st.bridged), st.next_aux, st.depth)

    # ------------------------------------------------------------------
    def _assign(self, st: State, var: int, val: int) -> None:
        self.pb_active = st.pb
        if var in st.lifter.assignment:
            if st.lifter.assignment[var] != val:
                raise Conflict(f"x{var}: {st.lifter.assignment[var]} vs {val}")
            return
        # Record the decision variable explicitly (it may not be derived by GF2)
        st.lifter.assign(var, val)
        try:
            units = st.gf2.add_row(1 << var, val)
            for v, b in units:
                st.lifter.assign(v, b)
        except (GF2Conflict, LiftConflict, PBConflict) as e:
            raise Conflict(str(e))

    def _add_f2(self, st: State, mask: int, rhs: int) -> bool:
        if st.gf2.implies(mask, rhs):
            return False
        self.pb_active = st.pb
        try:
            units = st.gf2.add_row(mask, rhs)
            for v, b in units:
                st.lifter.assign(v, b)
        except (GF2Conflict, LiftConflict, PBConflict) as e:
            raise Conflict(str(e))
        return True

    # ------------------------------------------------------------------
    def _pb_sweep(self, st: State) -> bool:
        if not self.use_pb:
            return False
        self.pb_active = st.pb
        try:
            newly = st.pb.propagate(st.assignment)
        except PBConflict as e:
            raise Conflict(f"PB: {e}")
        changed = False
        for v, val in newly:
            if v < self.c.nvars and v not in st.assignment:
                self.stats["pb_units"] += 1
                self._assign(st, v, val)
                changed = True
        return changed

    def _bridge_f2_to_pb(self, st: State) -> bool:
        if not self.use_pb or self.bridge_max_support < 2:
            return False
        changed = False
        for mask, rhs in st.gf2.small_rows(self.bridge_max_support):
            key = (mask, rhs)
            if key in st.bridged:
                continue
            st.bridged.add(key)
            sigma = st.next_aux
            st.next_aux += 1
            st.pb.add_parity(bits_of(mask), rhs, sigma)
            self.stats["bridged_parities"] += 1
            changed = True
        return changed

    def _propagate(self, st: State) -> bool:
        self.pb_active = st.pb
        try:
            while True:
                changed = st.lifter.lift()
                for rep in st.lifter.layers:
                    self.stats["lift_layers"] += 1
                    self.stats["hensel_rows"] += rep.gate_rows
                    self.stats["coppersmith_rows_new"] += rep.coppersmith_rows
                st.lifter.layers.clear()
                changed |= self._pb_sweep(st)
                if not changed:
                    changed |= self._bridge_f2_to_pb(st)
                    if changed:
                        changed = self._pb_sweep(st)
                if not changed:
                    return True
        except (Conflict, LiftConflict) as e:
            self.stats["conflicts"] += 1
            self._log("conflict:", e)
            return False

    # ------------------------------------------------------------------
    def _verify(self, assignment: Dict[int, int]) -> bool:
        for poly, mexp, _ in self.c.equations:
            if poly.evaluate(assignment) % (1 << mexp):
                return False
        for mask, rhs in self.c.f2_rows:
            par = 0
            for j in bits_of(mask):
                par ^= assignment[j]
            if par != rhs:
                return False
        for v, val in self.c.fixed.items():
            if assignment[v] != val:
                return False
        return True

    def _choose(self, st: State) -> Optional[int]:
        order = self.c.decision_order or range(self.c.nvars)
        for v in order:
            if v not in st.assignment:
                return v
        for v in range(self.c.nvars):
            if v not in st.assignment:
                return v
        return None

    def solutions(self, limit: Optional[int] = None) -> Iterator[Dict[int, int]]:
        root = self._initial_state()
        stack: List[State] = [root]
        found = 0
        while stack:
            st = stack.pop()
            self.pb_active = st.pb
            if not self._propagate(st):
                continue
            var = self._choose(st)
            if var is None:
                if self._verify(st.assignment):
                    found += 1
                    self.stats["solutions"] += 1
                    yield dict(st.assignment)
                    if limit is not None and found >= limit:
                        return
                else:  # pragma: no cover
                    self.stats["verify_rejects"] += 1
                continue
            self.stats["decisions"] += 1
            for val in (1, 0):
                child = self._snapshot(st)
                child.depth += 1
                try:
                    self._assign(child, var, val)
                except Conflict:
                    self.stats["conflicts"] += 1
                    continue
                stack.append(child)

    def solve(self) -> Optional[Dict[int, int]]:
        return next(self.solutions(limit=1), None)

    def propagate_only(self) -> Optional[State]:
        st = self._initial_state()
        return st if self._propagate(st) else None
