import d_pipeline as dp
import successive_fixedpoint as sf
import random
M32 = 0xFFFFFFFF


def fwd(st, W16):
    Wf = dp.sched(W16)
    a, b, c, d, e, f, g, h = st
    for t in range(64):
        T1 = (h + dp.s1(e) + dp.CH(e, f, g) + dp.KK[t] + Wf[t]) & M32
        T2 = (dp.s0(a) + dp.MAJ(a, b, c)) & M32
        h, g, f = g, f, e
        e = (d + T1) & M32
        d = c; c = b; b = a; a = (T1 + T2) & M32
    return [a, b, c, d, e, f, g, h]


random.seed(1)
ok = bad = 0
for _ in range(30):
    st = [random.getrandbits(32) for _ in range(8)]
    W16 = [random.getrandbits(32) for _ in range(16)]
    out = fwd(st, W16)
    back = sf.invert_block_full(out, W16)
    if back == st:
        ok += 1
    else:
        bad += 1
        if bad == 1:
            print("MISMATCH example:")
            print(" in ", st)
            print(" back", back)
print(f"invert_block_full exact: {ok} of {ok+bad}")

# also: does dp.compress_once match fwd with feed-forward? test the b2_entry_state path
# check that forward(window_out) + S1 feedforward reproduces the digest for the true d
