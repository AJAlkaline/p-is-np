import d_pipeline as dp
import successive_fixedpoint as sf
from d_pipeline import FAKE_D, conv_a_k, N
import hashlib
M32 = 0xFFFFFFFF
M256 = (1 << 256) - 1

d = FAKE_D
d32 = d.to_bytes(32, "big")
z = int.from_bytes(hashlib.sha256(b"fake tx 0").digest(), "big")
z32 = z.to_bytes(32, "big")

# TRUE nonce (the conv-A digest, full 256-bit, before mod N)
k_full = conv_a_k(d32, z32)
print("conv_a_k (256-bit digest):", hex(k_full)[:20], " >=N?" , k_full >= N)
k_mod = k_full % N
r = None

# Reconstruct what the pipeline's forward window_out + S1 feed-forward yields.
K2, V2 = sf.ctx(d32, z32)
st8 = dp.b2_entry_state(d32, z32)
S1 = dp.compress_once(dp.IV, dp.words_of(b"\x36" * 32 + K2))
raw = sf.window_out(st8, V2, d32)
fed = [(S1[w] + raw[w]) & M32 for w in range(8)]
fed_int = 0
for w in fed:
    fed_int = (fed_int << 32) | w
print("window_out+feedforward digest:", hex(fed_int)[:20])
print("matches conv_a_k full:", fed_int == k_full)
print("matches conv_a_k mod N:", (fed_int % N) == k_mod)

# Is the nonce the digest directly, or digest mod N, or truncated? Print
print("conv_a_k >= N:", k_full >= N, " (if so, nonce = k_full - N presumably)")
print("fed_int >= N:", fed_int >= N)
# b2_entry_state / ctx: is V2 the state going INTO the '08' block?
print("V2:", V2.hex()[:16], "st8:", [hex(x) for x in st8])
