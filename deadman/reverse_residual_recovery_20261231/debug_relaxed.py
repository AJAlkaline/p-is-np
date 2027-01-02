import sys
sys.dont_write_bytecode = True
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "sword_of_origin"))
from test_sword_of_origin import php_exact3
from reverse_sword import ReverseSwordOfOrigin
nvars, clauses = php_exact3(4)
clauses = tuple(c for c in clauses if all(abs(l) != 29 for l in c))
solver = ReverseSwordOfOrigin(nvars, clauses, time_limit=120, branch_clause_limit=1)
result = solver.solve()
print("status", result.status, "steps", result.steps, "max", result.max_total)
print("shared", solver.shared)
print("model", result.model)
