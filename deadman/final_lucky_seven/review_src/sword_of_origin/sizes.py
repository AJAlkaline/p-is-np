import sqlite3, io, sys
sys.stdout=io.TextIOWrapper(sys.stdout.buffer,encoding="utf-8")
c=sqlite3.connect("open-webui-data/webui.db")
# total size per chat + which models/titles
chats=c.execute("select id,title,created_at from chat order by created_at asc").fetchall()
for cid,title,ct in chats:
    rows=c.execute("select role,content from chat_message where chat_id=?", (cid,)).fetchall()
    total=sum(len(x or "") for _,x in rows)
    usr=sum(len(x or "") for r,x in rows if r=="user")
    print(f"{ct} {cid[:8]} msgs={len(rows):3d} bytes={total:7d} userbytes={usr:6d} {title!r}")
