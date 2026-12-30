"""Independent review probes for the consolidation API and trace verifiers."""

from lab.rfc6979lab.consolidation import (
    FALSE,
    ProofTrace,
    Relation,
    ResidualTrace,
    Step,
    consolidate,
    factor_relation,
    solve_cnf,
    verify_residual_trace,
    verify_trace,
)


def forged_traces():
    """Inject an unrelated false relation into a trace for the SAT formula x."""
    source = ((1,),)
    relation = Relation((0,), 2)  # x is true
    table = ProofTrace(
        relations=(relation, FALSE),
        input_ids=(0,),
        steps=(Step("and", (1,), None, 1),),
        result_id=1,
        order=(0,),
        nvars=1,
        model=None,
        sat=False,
        clause_inputs=source,
    )
    residual = ResidualTrace(
        relations=(relation, FALSE),
        input_ids=(0,),
        steps=(Step("and", (1,), None, 1),),
        result_id=1,
        order=(0,),
        step_widths=(),
        schedule_cost=0,
    )
    print("forged table UNSAT trace accepted:", verify_trace(table))
    print("forged residual trace accepted:", verify_residual_trace(residual))


def iterator_input():
    """A one-shot iterable is consumed once for metadata and again for solving."""
    try:
        solve_cnf(1, iter(((1,), (-1,))))
    except RuntimeError as exc:
        print("iterator with verification:", type(exc).__name__, str(exc))
    result = solve_cnf(1, iter(((1,), (-1,))), verify=False)
    print("iterator UNSAT input returned:", "SAT" if result.sat else "UNSAT", result.model)


def unsorted_tuple_scope():
    """The public relation constructor rejects unsorted tuple scopes."""
    try:
        consolidate([((1, 0), 0b0100)], boundary=(0, 1))
    except ValueError as exc:
        print("unsorted tuple scope rejected:", str(exc))
    else:
        raise AssertionError("unsorted scope should have been rejected")


if __name__ == "__main__":
    forged_traces()
    iterator_input()
    unsorted_tuple_scope()
