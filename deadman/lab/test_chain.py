import d_pipeline as dp
import hashlib

M32 = 0xFFFFFFFF


def chain(d32, z32, adata=bytes(32)):
    blocks, (K2, V2) = dp.conv_a_msg_blocks(d32, z32)
    st = dp.IV
    states = [st]
    for b in blocks:
        st = dp.compress_once(st, dp.words_of(b))
        states.append(st)
    digest = b"".join(x.to_bytes(4, "big") for x in st)
    return blocks, states, digest


d = bytes(range(32))  # d[0]=0x00..d[31]=0x1f
z = bytes([0x11]) * 32
blocks, states, digest = chain(d, z)
print("chained digest:", digest.hex()[:24])
# reference
K0 = bytes(32); V0 = b"\x01" * 32
K1 = hashlib.sha256((V0 + b"\x00" + d + z)).digest()  # note: hmac.mac = H((K^opad)...); placeholder
# actual conv_a_k:
ref = dp.conv_a_k(d, z)
print("conv_a_k      :", hex(ref)[2:].zfill(64)[:24])
print("chained == ref:", int.from_bytes(digest, "big") == ref)

# Where does d live?
print("d[0:6] in block1?", blocks[1].hex().find(d[:6].hex()))
print("d[31] in block2?  ", blocks[2][0] == d[31])
