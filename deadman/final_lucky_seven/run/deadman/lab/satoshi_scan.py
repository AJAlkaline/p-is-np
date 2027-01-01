#!/usr/bin/env python3
"""satoshi_scan.py -- extract signatures from Patoshi-era (2009-2010) P2PK
spends: the historical test spends plus the December 2026 sweep wave.

Row format matches the whale/collect corpus convention:
  {r, s, z, txid, vin, h, pk, scheme}

Two modes:
  --validate   End-to-end proof: block 170 (the Hal Finney spend, 10 BTC out,
               40 BTC change back to the block-9 coinbase key).  Fetches the
               block, finds the spend tx, pulls the block-9 coinbase pubkey,
               recomputes the legacy sighash, then proves z correct by ECDSA
               pubkey recovery (recid search) against the on-chain key.
  --scan A B   Scan blocks [A,B): every input whose scriptSig is a BARE DER
               signature (single push, no pubkey = P2PK spend pattern) gets
               its prevout fetched; if the prevout is a 50 BTC P2PK output
               from a coinbase at height <= 33,000, extract the row.

API discipline: mempool.space, 429 backoff with jitter, checkpoint resume.
"""
import sys, json, time, random, hashlib, gzip, ssl, urllib.request, urllib.error

API = "https://mempool.space/api"
N  = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
P  = 2**256 - 2**32 - 977
Gx = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
Gy = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8
REWARD_SATS = 5_000_000_000
PATOSHI_MAX_H = 33_000
OUT = "satoshi_sigs.jsonl"


def dsha(b):
    return hashlib.sha256(hashlib.sha256(b).digest()).digest()


def get(path, tries=8):
    for i in range(tries):
        try:
            req = urllib.request.Request(
                API + path, headers={"User-Agent": "satoshi-scan/1",
                                     "Accept-Encoding": "identity"})
            try:
                opener = urllib.request.build_opener()
            except Exception:
                opener = urllib.request.build_opener()
            with opener.open(req, timeout=60) as r:
                data = r.read()
            if data[:2] == b"\x1f\x8b":  # server gzipped anyway
                data = gzip.decompress(data)
            return data
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep((2 ** i) + random.uniform(0, 1))
                continue
            raise
        except (urllib.error.URLError, ssl.SSLError) as e:
            if i == tries - 2:
                try:  # last-resort unverified context; blocks self-verify
                    ctx = ssl._create_unverified_context()
                    req = urllib.request.Request(API + path)
                    with urllib.request.urlopen(req, timeout=60, context=ctx) as r:
                        data = r.read()
                    if data[:2] == b"\x1f\x8b":
                        data = gzip.decompress(data)
                    return data
                except Exception:
                    pass
            time.sleep(2 + random.uniform(0, 2))
    raise RuntimeError("get failed: " + path)


def get_json(path):
    return json.loads(get(path).decode())


# --------------------------------------------------------------- tx parser
def _varint(b, o):
    n = b[o]
    if n < 0xfd:
        return n, o + 1
    if n == 0xfd:
        return int.from_bytes(b[o+1:o+3], "little"), o + 3
    if n == 0xfe:
        return int.from_bytes(b[o+1:o+5], "little"), o + 5
    return int.from_bytes(b[o+1:o+9], "little"), o + 9


def parse_txs(block_hex):
    """Parse all txs from a bare block hex; txids rebuilt witness-stripped."""
    b = bytes.fromhex(block_hex)
    o = 80
    txs = []
    txcount, o = _varint(b, o)
    for _ in range(txcount):
        start = o
        ver = b[o:o+4]; o += 4
        nins, o = _varint(b, o)
        ins = []
        for _ in range(nins):
            prev = b[o:o+32]; o += 32
            idx = int.from_bytes(b[o:o+4], "little"); o += 4
            slen, o = _varint(b, o)
            ss = b[o:o+slen]; o += slen
            seq = b[o:o+4]; o += 4
            ins.append({"prev": prev.hex(), "idx": idx, "ss": ss.hex(), "seq": seq})
        nouts, o = _varint(b, o)
        outs = []
        for _ in range(nouts):
            val = int.from_bytes(b[o:o+8], "little"); o += 8
            plen, o = _varint(b, o)
            spk = b[o:o+plen]; o += plen
            outs.append({"value": val, "spk": spk.hex()})
        marker = b[o:o+2]
        if marker == b"\x00\x01":  # segwit marker+flag
            o += 2
            for i in range(nins):
                wl, o = _varint(b, o)
                o += wl
        lock = b[o:o+4]; o += 4
        end = o
        txid = dsha(dsha(b[start:end])).hex()[::-1]
        txs.append({"txid": txid, "ver": ver, "ins": ins, "outs": outs,
                    "lock": lock, "segwit": marker == b"\x00"})
    return txs


# --------------------------------------------------------------- sighash
def legacy_sighash(tx, vin_idx, script_code, hashtype=1):
    ser = tx["ver"] + _varint_enc(len(tx["ins"]))
    for i, inp in enumerate(tx["ins"]):
        sc = script_code if i == vin_idx else b""
        ser += bytes.fromhex(inp["prev"]) + _u32(inp["idx"]) \
             + _varint_enc(len(sc)) + sc + inp["seq"]
    ser += _varint_enc(len(tx["outs"]))
    for out in tx["outs"]:
        ser += _u64(out["value"]) + _varint_enc(len(bytes.fromhex(out["spk"]))) \
             + bytes.fromhex(out["spk"])
    ser += tx["lock"] + _u32(hashtype)
    return int.from_bytes(dsha(ser), "big")


def _varint_enc(n):
    if n < 0xfd:
        return bytes([n])
    if n < 0x10000:
        return b"\xfd" + n.to_bytes(2, "little")
    return b"\xfe" + n.to_bytes(4, "little")


def _u32(n):
    return n.to_bytes(4, "little")


def _u64(n):
    return n.to_bytes(8, "little")


# --------------------------------------------------------------- EC + gates
def pt_add(p1, p2):
    if p1 is None: return p2
    if p2 is None: return p1
    x1, y1 = p1; x2, y2 = p2
    if x1 == x2 and (y1 + y2) % P == 0: return None
    if p1 == p2:
        lam = (3 * x1 * x1) * pow(2 * y1, -1, P) % P
    else:
        lam = (y2 - y1) * pow(x2 - x1, -1, P) % P
    x3 = (lam * lam - x1 - x2) % P
    return (x3, (lam * (x1 - x3) - y1) % P)


def mul(k, pt=(Gx, Gy)):
    r = None
    while k:
        if k & 1: r = pt_add(r, pt)
        pt = pt_add(pt, pt); k >>= 1
    return r


def parse_der_sig(ss_hex):
    """Return (r, s, hashtype) from a bare scriptSig DER blob."""
    ss = bytes.fromhex(ss_hex)
    assert ss[0] == len(ss) - 1, "not a bare single-push scriptSig"
    sig = ss[1:]
    assert sig[0] == 0x30 and sig[2] == 0x02
    rl = sig[3]
    r = int.from_bytes(sig[4:4+rl], "big")
    assert sig[4+rl] == 0x02
    sl = sig[5+rl]
    s = int.from_bytes(sig[6+rl:6+rl+sl], "big")
    return r, s, sig[6+rl+sl]


def pubkey_recover(r, s, z):
    """All candidate pubkeys for the signature; z correct iff the on-chain
    key is among them.  Q = r^-1 (sR - zG), R = (r, +-y), both R signs."""
    Qs = []
    R0 = r % P
    ysq = (pow(R0, 3, P) + 7) % P
    y = pow(ysq, (P + 1) // 4, P)
    if (y * y) % P != ysq:
        return Qs
    h = z % N
    rinv = pow(r, -1, N)
    for y_cand in (y, P - y):
        R = (R0, y_cand)
        Q = pt_add(mul((rinv * s) % N, R), mul((-rinv * h) % N, (Gx, Gy)))
        if Q is not None:
            Qs.append(Q)
    return Qs


def row_valid(r, s, z, pk_bytes):
    """z gate: the on-chain pubkey is recoverable from (r, s, z)."""
    Qx = int.from_bytes(pk_bytes[1:33], "big")
    for Q in pubkey_recover(r, s, z):
        if Q[0] == Qx:
            return True
    return False


# --------------------------------------------------------------- modes
def validate():
    print("== validate: block 170 (Hal Finney spend) ==")
    h170 = get("/block-height/170").decode().strip()
    raw = get("/block/%s/raw" % h170)
    txs = parse_txs(raw.hex())
    print("block 170: %d txs" % len(txs))
    spend = None
    for t in txs:
        if t["ins"][0]["prev"] == "0" * 64:
            continue
        outs = sorted(o["value"] for o in t["outs"])
        if outs == [1_000_000_000, 4_000_000_000]:
            spend = t
    assert spend, "block-170 spend tx not found"
    print("spend txid: %s" % spend["txid"])
    prev_txid = bytes.fromhex(spend["ins"][0]["prev"])[::-1].hex()  # display order
    prev = get_json("/tx/%s" % prev_txid)
    vout = prev["vout"][spend["ins"][0]["idx"]]
    spk = bytes.fromhex(vout["scriptpubkey"])
    print("prevout: %s:%d value=%d spk=%s..." % (prev_txid[:16], spend["ins"][0]["idx"],
                                                 vout["value"], spk.hex()[:20]))
    assert vout["value"] == REWARD_SATS, "prevout not a 50 BTC reward"
    assert spk[0] == 0x21 and spk[-1] == 0xac, "prevout not P2PK"
    pk = spk[1:34]
    print("block-9 coinbase key: %s" % pk.hex())
    z = legacy_sighash(spend, 0, spk, 1)
    print("z = %064x" % z)
    r, s, ht = parse_der_sig(spend["ins"][0]["ss"])
    print("r = %064x" % r)
    print("s = %064x" % s)
    print("hashtype = %d" % ht)
    ok = row_valid(r, s, z, pk)
    print("pubkey-recovery gate: %s" % ("PASS" if ok else "FAIL"))
    if ok:
        print("VALIDATE PASS -- machinery proven end-to-end")
        return 0
    print("VALIDATE FAIL")
    return 1


def parse_one_tx(tx_hex):
    b = bytes.fromhex(tx_hex)
    o = 0
    ver = b[o:o+4]; o += 4
    nins, o = _varint(b, o)
    ins = []
    for _ in range(nins):
        prev = b[o:o+32]; o += 32
        idx = int.from_bytes(b[o:o+4], "little"); o += 4
        slen, o = _varint(b, o)
        ss = b[o:o+slen]; o += slen
        seq = b[o:o+4]; o += 4
        ins.append({"prev": prev.hex(), "idx": idx, "ss": ss.hex(), "seq": seq})
    nouts, o = _varint(b, o)
    outs = []
    for _ in range(nouts):
        val = int.from_bytes(b[o:o+8], "little"); o += 8
        plen, o = _varint(b, o)
        spk = b[o:o+plen]; o += plen
        outs.append({"value": val, "spk": spk.hex()})
    lock = b[o:o+4]; o += 4
    return {"ver": ver, "ins": ins, "outs": outs, "lock": lock}


def bare_p2pk_input(ss_hex):
    """Bare DER push of legacy length (66-74 bytes total): excludes empty
    (legacy inputs), 2-push P2PKH, and 65-byte taproot keypath signatures."""
    ss = bytes.fromhex(ss_hex)
    if not (66 <= len(ss) <= 74) or ss[0] != len(ss) - 1:
        return False
    return ss[1] == 0x30 and ss[2] == 0x02


def scan(a, b):
    print("== scan blocks [%d, %d) ==" % (a, b))
    n_rows = 0
    done = set()
    try:
        with open("satoshi_scan_state.json") as f:
            done = {int(x) for x in json.load(f)["done"]}
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    out = open(OUT, "a", encoding="utf-8")
    for h in range(a, b):
        if h in done:
            continue
        try:
            hh = get("/block-height/%d" % h).decode().strip()
            raw = get("/block/%s/raw" % hh)
            txs = parse_txs(raw.hex())
        except Exception as e:
            print("h=%d fetch/parse error: %s" % (h, e))
            time.sleep(5)
            continue
        for t in txs:
            if t["ins"][0]["prev"] == "0" * 64:
                continue
            for vi, inp in enumerate(t["ins"]):
                if not bare_p2pk_input(inp["ss"]):
                    continue
                prev_txid = bytes.fromhex(inp["prev"])[::-1].hex()  # display order
                try:
                    prev = get_json("/tx/%s" % prev_txid)
                except Exception as e:
                    print("prevout %s fetch error: %s" % (prev_txid[:16], e))
                    continue
                vout = prev["vout"][inp["idx"]]
                if vout["value"] != REWARD_SATS:
                    continue
                spk = bytes.fromhex(vout["scriptpubkey"])
                if not (spk[0] == 0x21 and spk[-1] == 0xac):
                    continue
                bh = prev.get("status", {}).get("block_height")
                if bh is None or bh > PATOSHI_MAX_H:
                    continue
                pk = spk[1:34]
                r, s, ht = parse_der_sig(inp["ss"])
                z = legacy_sighash(t, vi, spk, ht)
                row = {"r": r, "s": s, "z": z, "txid": t["txid"], "vin": vi,
                       "h": h, "pk": pk.hex(), "scheme": "p2pk-legacy",
                       "coinbase_h": bh}
                out.write(json.dumps(row) + "\n")
                out.flush()
                n_rows += 1
                print("row %d: h=%d tx=%s pk=%s coinbase_h=%d"
                      % (n_rows, h, t["txid"][:16], pk.hex()[:16], bh))
        done.add(h)
        with open("satoshi_scan_state.json", "w") as f:
            json.dump({"done": sorted(done)}, f)
    out.close()
    print("scan done: %d rows" % n_rows)


def main(argv):
    if "--validate" in argv:
        return validate()
    if "--scan" in argv:
        i = argv.index("--scan")
        scan(int(argv[i+1]), int(argv[i+2]))
        return 0
    if "--auto" in argv:
        tip = int(get("/blocks/tip/height").decode().strip())
        scan(tip - 2800, tip)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
