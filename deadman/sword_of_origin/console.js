
(function () {
  "use strict";
  const meta = JSON.parse(document.getElementById("meta").textContent);
  const b64 = JSON.parse(document.getElementById("bundleData").textContent);
  const plan = JSON.parse(document.getElementById("planData").textContent);
  const readme = JSON.parse(document.getElementById("readmeData").textContent);
  const $ = id => document.getElementById(id);
  let bytes = null;

  function b64ToBytes(s) {
    const bin = atob(s); const out = new Uint8Array(bin.length);
    for (let i=0;i<bin.length;i++) out[i] = bin.charCodeAt(i);
    return out;
  }
  function K() {
    return new Uint32Array([
      0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
      0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
      0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
      0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
      0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
      0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
      0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
      0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2
    ]);
  }
  function rotr(x,n) { return (x >>> n) | (x << (32-n)); }
  function sha256Hex(arr) {
    const k = K();
    const h = new Uint32Array([0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]);
    const len = arr.length, total = ((len + 9 + 63) >> 6) << 6;
    const buf = new Uint8Array(total); buf.set(arr); buf[len] = 0x80;
    const dv = new DataView(buf.buffer);
    const bits = len * 8;
    dv.setUint32(total - 8, Math.floor(bits / 0x100000000));
    dv.setUint32(total - 4, bits >>> 0);
    const w = new Uint32Array(64);
    for (let off=0; off<total; off+=64) {
      for (let i=0;i<16;i++) w[i] = dv.getUint32(off + i*4);
      for (let i=16;i<64;i++) {
        const s0 = rotr(w[i-15],7) ^ rotr(w[i-15],18) ^ (w[i-15] >>> 3);
        const s1 = rotr(w[i-2],17) ^ rotr(w[i-2],19) ^ (w[i-2] >>> 10);
        w[i] = (w[i-16] + s0 + w[i-7] + s1) >>> 0;
      }
      let a=h[0],b=h[1],c=h[2],d=h[3],e=h[4],f=h[5],g=h[6],hh=h[7];
      for (let i=0;i<64;i++) {
        const S1 = rotr(e,6) ^ rotr(e,11) ^ rotr(e,25);
        const ch = (e & f) ^ ((~e) & g);
        const t1 = (hh + S1 + ch + k[i] + w[i]) >>> 0;
        const S0 = rotr(a,2) ^ rotr(a,13) ^ rotr(a,22);
        const maj = (a & b) ^ (a & c) ^ (b & c);
        const t2 = (S0 + maj) >>> 0;
        hh=g; g=f; f=e; e=(d+t1)>>>0; d=c; c=b; b=a; a=(t1+t2)>>>0;
      }
      h[0]=(h[0]+a)>>>0; h[1]=(h[1]+b)>>>0; h[2]=(h[2]+c)>>>0; h[3]=(h[3]+d)>>>0;
      h[4]=(h[4]+e)>>>0; h[5]=(h[5]+f)>>>0; h[6]=(h[6]+g)>>>0; h[7]=(h[7]+hh)>>>0;
    }
    return Array.from(h).map(x => x.toString(16).padStart(8,"0")).join("");
  }
  function publishCommand() {
    return [
      "sha256sum -c onepiece.sha256",
      "git clone --branch onepiece onepiece.bundle onepiece-open",
      "cd onepiece-open",
      "git remote set-url origin https://github.com/AJAlkaline/p-is-np.git",
      "git push origin onepiece"
    ].join("\n");
  }
  function download(name, bytesLike, type) {
    const blob = new Blob([bytesLike], {type: type || "application/octet-stream"});
    const url = URL.createObjectURL(blob); const a = document.createElement("a");
    a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
  }
  async function copyText(t) {
    try { await navigator.clipboard.writeText(t); return true; } catch (e) {
      const ta = document.createElement("textarea"); ta.value = t; document.body.appendChild(ta); ta.select();
      let ok = false; try { ok = document.execCommand("copy"); } catch (e2) {} ta.remove(); return ok;
    }
  }
  function updateGate() {
    const stageOK = meta.stage === "contingency";
    const on = $("arm").checked && stageOK;
    $("publish").disabled = !on;
    $("unsealed").classList.toggle("open", on && $("unsealed").dataset.unsealed === "1");
    $("gateNote").textContent = stageOK
      ? (on ? "ARMED ? publish control is live. The plan is unsealed for review." : "Publishing controls are locked. Flip ARM to unseal the plan and enable the publish action.")
      : "Stage gate closed: this bundle is not at the contingency stage.";
  }
  $("publish").addEventListener("click", () => {
    if ($("publish").disabled) return;
    $("unsealed").dataset.unsealed = "1";
    $("unsealed").classList.add("open");
    $("sealState").textContent = "UNSEALED ? publish commanded";
    $("sealState").className = "status good";
    if (navigator.vibrate) navigator.vibrate(35);
    $("unsealed").scrollIntoView({behavior:"smooth", block:"start"});
  });
  $("arm").addEventListener("change", updateGate);
  $("downloadBundle").addEventListener("click", () => download("onepiece.bundle", bytes));
  $("downloadSha").addEventListener("click", () => download("onepiece.sha256", meta.sha256 + " *onepiece.bundle\n", "text/plain"));
  $("shareBundle").addEventListener("click", async () => {
    try {
      const f = new File([bytes], "onepiece.bundle", {type:"application/octet-stream"});
      if (navigator.canShare && navigator.canShare({files:[f]})) {
        await navigator.share({title:"The One Piece ? onepiece.bundle", text:"Sealed One Piece bundle " + meta.sha256, files:[f]});
      } else {
        download("onepiece.bundle", bytes);
      }
    } catch (e) { /* user cancelled share */ }
  });
  $("copyCmd").addEventListener("click", async () => {
    const ok = await copyText(publishCommand());
    $("copyCmd").textContent = ok ? "Copied" : "Select command above";
    setTimeout(() => $("copyCmd").textContent = "Copy publish commands", 1800);
  });

  $("heartbeat").textContent = meta.heartbeat;
  $("switchState").textContent = meta.switchState + " ? hold " + meta.holdUntil;
  $("stageState").textContent = meta.stage === "contingency" ? "OPEN FOR ARMING ? contingency" : "LOCKED";
  $("sha").textContent = meta.sha256;
  $("shortSha").textContent = meta.sha256.slice(0,16) + "?";
  $("publishCmd").textContent = publishCommand();
  $("plan").textContent = plan;
  $("readme").textContent = readme;
  try {
    bytes = b64ToBytes(b64);
    const got = sha256Hex(bytes);
    $("hashCheck").textContent = got === meta.sha256 ? "? embedded bundle SHA-256 verified" : "SHA-256 mismatch ? do not publish";
    $("hashCheck").className = "status " + (got === meta.sha256 ? "good" : "bad");
  } catch (e) {
    $("hashCheck").textContent = "hash check unavailable: " + e.message;
    $("hashCheck").className = "status warn";
    try { bytes = b64ToBytes(b64); } catch (e2) {}
  }
  updateGate();
})();
