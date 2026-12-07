#!/usr/bin/env python3
"""
hnp_sweep.py — map the HNP lattice phase boundary on a synthetic corpus:
for each (nonce bits, #signatures) cell, can the lattice recover d?
Renders hnp_phase.png with the theoretical boundary overlaid.

Theory: the box constraint k_i < 2^kbits is recoverable roughly when
2^kbits < N^(m/(m+2)), i.e. kbits < 256*m/(m+2). LLL's approximation
factor blurs the line in practice — measuring it is the point.

  python hnp_sweep.py        # ~13 min, pure-python exact LLL
"""
import hashlib, sys, time
sys.path.insert(0, ".")
from synthlab import N, gen_corpus, atk_hnp, pubx

GRID_KBITS = [64, 96, 128, 160, 192]
GRID_M = [4, 6, 8, 10]

def main():
    d = int.from_bytes(hashlib.sha256(b"synthetic-lab master key").digest(), "big") % N
    qx = pubx(d)
    cells = {}
    for kb in GRID_KBITS:
        for m in GRID_M:
            rows = gen_corpus(d, "short", m, seed=1, kbits=kb)
            t0 = time.time()
            rec = atk_hnp(rows, kb, qx)
            el = time.time() - t0
            cells[(kb, m)] = (rec == d, el)
            print("kbits=%3d m=%2d: %s [%.0fs]"
                  % (kb, m, "recovered" if rec == d else "failed   ", el), flush=True)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(8, 5.5))
    for (kb, m), (ok, el) in cells.items():
        ax.scatter([m], [kb], marker="s", s=1500, edgecolors="black", linewidths=0.6,
                   c="#1a9850" if ok else "#d73027", alpha=0.85, zorder=3)
    ms = [i / 20 for i in range(1, 400)]
    ax.plot(ms, [256 * mm / (mm + 2) for mm in ms], "k--", lw=1.3, zorder=2,
            label="theory: kbits = 256·m/(m+2)")
    ax.set_xlabel("signatures available (m)")
    ax.set_ylabel("nonce size k (bits)")
    ax.set_title("HNP lattice phase boundary — synthetic secp256k1, 1 seed/cell\n"
                 "green = d recovered, red = failed")
    ax.set_xlim(2.5, 11.5)
    ax.set_ylim(40, 210)
    ax.set_xticks(GRID_M)
    ax.set_yticks(GRID_KBITS)
    ax.legend(loc="lower right")
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig("hnp_phase.png", dpi=150)
    print("saved hnp_phase.png")

if __name__ == "__main__":
    main()
