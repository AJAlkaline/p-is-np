import sys, itertools
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
import streaming
from rfc6979lab import sha256_cnf as sha_mod

class Tiny(streaming.MinimalGates, sha_mod.CNF):
    pass

# 1) encoding check
for av, bv, cv in itertools.product((0, 1), repeat=3):
    c = Tiny()
    a, b, d = c.var(), c.var(), c.var()
    o = c.XOR3(a, b, d)
    model = {a: bool(av), b: bool(bv), d: bool(cv)}
    # determine o from clauses by checking both possible values
    good = []
    for ov in (False, True):
        m = dict(model); m[o] = ov
        if all(any(m[abs(l)] == (l > 0) for l in cl) for cl in c.clauses):
            good.append(ov)
    assert good == [bool(av ^ bv ^ cv)], (av, bv, cv, good)
print("XOR3 encoding OK", flush=True)

# 2) gate elimination expansion check (direct call to _gate_eliminate)
for av, bv, cv in itertools.product((0, 1), repeat=3):
    solver = streaming.StreamingSword.__new__(streaming.StreamingSword)
    # minimal init
    from array import array
    solver.nvars = 10; solver.total_clauses = 100; solver.last_use = array('i', [-1]*11)
    solver.clause_index = 0; solver.local_check_budget = 0; solver.local_checks = 0
    solver.unsat = False; solver.clauses = {}; solver.clause_set = set()
    solver.occ_pos = {}; solver.occ_neg = {}; solver.next_id = 0
    solver.history = []; solver.head = array('i', [-1])*101; solver.next_var = array('i', [-1])*11
    solver.prefix_vars = set(); solver.boundary = {2,3,4,5,6}
    solver.prefix_ladder = []; solver.prefix_map = {}; solver.max_boundary = 0
    solver.max_active_clauses = 0; solver.cleanup_threshold = 10**9; solver.cleanup_events = 0
    solver.ready_vars = set(); solver.blocked_vars = set(); solver.ready_batch = 64
    solver.gate_def = {}; solver.gate_users = {}; solver.gate_pending = {}
    solver.assignments = {}; solver.introduced_flag = bytearray(11); solver.total_limit = 10**9
    solver.tracking_step = False; solver.step_added = 0; solver.max_step_new = 0
    solver.relaxed_steps = 0; solver.residual_steps = 0
    a, b, d, o, u = 2, 3, 4, 5, 6
    # register gate & add defs manually
    solver.gate_def[o] = None
    def_clauses = []
    defs = []
    kind_inputs = ("xor3", (a, b, d))
    # reuse register_gate
    for v in solver.boundary:
        pass
    # emulate register_gate
    solver.gate_def = {}
    solver.gate_users = {}
    solver.register_gate(o, "xor3", a, b, d)
    gate = solver.gate_def[o]
    for cl in gate[2]:
        t = tuple(sorted(cl, key=lambda x: (abs(x), x < 0)))
        solver._add_active(t)
    # add a use clause: (-o or u) and (o or -u)? use one: (o or u)
    solver._add_active(tuple(sorted((o, u), key=lambda x: (abs(x), x < 0))))
    incident = set(solver.occ_pos.get(o, ())) | set(solver.occ_neg.get(o, ()))
    ok = solver._gate_eliminate(o, gate, incident)
    assert ok
    # evaluate resulting clauses over a,b,d,u: should be (XOR3(a,b,d) or u)
    for av2, bv2, dv2, uv in itertools.product((0, 1), repeat=4):
        m = {a: bool(av2), b: bool(bv2), d: bool(dv2), u: bool(uv)}
        sat = all(any(m[abs(l)] == (l > 0) for l in cl) for cl in solver.clauses.values())
        expect = bool(av2 ^ bv2 ^ dv2) or bool(uv)
        assert sat == expect, (av2, bv2, dv2, uv, sat, expect)
print("XOR3 gate elimination OK", flush=True)
