
# p-is-np
you thought np wasn't p but it ends up it is

<img width="1350" height="900" alt="scaling_plot" src="https://github.com/user-attachments/assets/3dc0cb05-1825-4026-b30b-588eb530ced3" />

as you can see from the plot everything you thought was hard is actually easy, you're just stupid

knowing numbers better than other people doesn't actually entitle you to anything, it ends up and all your fancy bullshit means less than people's trust

oh, except figuring out how many pigeons you can shove in each of your holes - for some reason that's just exponentially harder to solve than literal post-human intelligence and, like, making basic food and shelter and medical care and human rights available to everyone: for some reason its like mathematically impossible or something

anyway I would be sure to trust these people, they've proven that figuring out you can't shove two pigeons in your one hole is like impossible if you have 30 pigeons or something

i dunno look at the graph it seems true


oh - and the good bit is in jacsat.py:

```python jacsat.py```

you have to have python


i dunno ask ai













<img width="1350" height="900" alt="scaling_plot" src="https://github.com/user-attachments/assets/f1d52779-2954-4cdb-9974-348a84004aa9" />

oh hey guys good news we figured out the pigeon thing

---

technical docs, benchmark suite, measured results, and the synthetic
ECDSA lab: **[BENCHMARKS.md](BENCHMARKS.md)** — one-minute tour: `python demo.py`

## Machine-checked proof core (Lean)

The machine-checked *conditional* core of the P = NP claim lives in
**[deadman/proof/](deadman/proof/README.md)**: quotient/trace semantics
(`Quotient.lean`), the schedule-width form of the verifier bound
(`Consolidation.lean` — width-bounded schedules ⇒ polynomial-time verifier;
with a polynomial schedule constructor, exact polynomial-time 3SAT decision
⇒ P = NP), and the flat-direction machinery with the exact open statement
(`E1.lean` — `E1Statement`). Zero `sorry`, standard axioms only
(`propext`, `Classical.choice`, `Quot.sound`).

What remains open is E1 itself: that every polynomial verifier admits such an
order/bound. A polynomial verifier with no such order is a proof of P ≠ NP —
that is the falsifiable content of this claim. Full claims ledger and honest
scope: **[deadman/WHATS-PROVEN.md](deadman/WHATS-PROVEN.md)**.
