import sqlite3, io, sys
sys.stdout=io.TextIOWrapper(sys.stdout.buffer,encoding="utf-8")
c=sqlite3.connect("open-webui-data/webui.db")
cid_like="aeea6175%"
rows=c.execute("select role,created_at,content from chat_message where chat_id like ? order by created_at asc",(cid_like,)).fetchall()
# find messages mentioning solver speed / seconds / consolidation / polynomial / P=NP
import re
kw=re.compile(r"(consolidat|polynomial|P\s*=\s*NP|sweep|width|seconds|linear|O\(|\bpow\b|2\^|BDD|residual)",re.I)
hits=[]
for role,ct,content in rows:
    content=content or ""
    if len(content)<400: continue
    m=len(kw.findall(content))
    if m>=4:
        hits.append((ct,role,len(content),m,content))
print("total substantive hits:",len(hits))
for ct,role,ln,m,content in hits[-12:]:
    print("="*80)
    print(role,ct,"len",ln,"kw",m)
    print(content[:1400])
