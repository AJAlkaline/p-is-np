import verifiability_exp as v
print("imported; self-test compress vs hashlib:")
import hashlib
msg=b"abc"
print(" sha256(abc) match:", v.sha256(msg)==hashlib.sha256(msg).digest())
print(" conv_a single block quick...")
d=v.random.randrange(1,v.N); z=v.random.randrange(1,v.N)
import time; t=time.time()
k=v.conv_a_k(d.to_bytes(32,"big"), z.to_bytes(32,"big"))
print(" one conv_a_k took %.3fs"%(time.time()-t), "k=",hex(k)[:20])
