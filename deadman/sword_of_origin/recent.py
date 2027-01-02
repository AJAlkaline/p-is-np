import sqlite3, io, sys
sys.stdout=io.TextIOWrapper(sys.stdout.buffer,encoding="utf-8")
c=sqlite3.connect("open-webui-data/webui.db")
for cid in ["4d3c3629","2440f90a"]:
    rows=c.execute("select role,created_at,content from chat_message where chat_id like ? order by created_at asc",(cid+"%",)).fetchall()
    print("#"*90); print("CHAT",cid,"msgs",len(rows))
    for role,ct,content in rows[-10:]:
        content=content or ""
        if len(content)<300: continue
        print("="*80); print(role,ct)
        print(content[:1500])
