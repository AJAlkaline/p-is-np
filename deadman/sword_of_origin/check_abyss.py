import json, os, glob

S = "/workspace/hf_cache/models--MoonMath-ai--DeepSeek-V4.1-Flash-1017-uncensored/snapshots/2d64120eee6db1904a2394cd158d1d9470a42e10"
files = sorted(glob.glob(S + "/model-*.safetensors"))
print("shards", len(files))
tot = 0
bad = 0
for f in files:
    tot += os.path.getsize(f)
    with open(f, "rb") as fh:
        n = int.from_bytes(fh.read(8), "little")
        hdr = json.loads(fh.read(n))
    if "__metadata__" not in hdr:
        bad += 1
print("total bytes", tot, "expected 510304178606 ok", abs(tot - 510304178606) < 10**7, "badhdr", bad)
cfg = json.load(open(S + "/config.json"))
print("arch", cfg.get("architectures"), "dtype", cfg.get("dtype"),
      "quant", cfg.get("quantization_config", {}).get("quant_method"))
print("files in snapshot", len(os.listdir(S)))
