import sqlite3, io, sys
sys.stdout=IOWrapper=io.TextIOWrapper(sys.stdout.buffer,encoding="utf-8")
c=sqlite3.connect("open-webui-data/webui.db")
# list chats
try:
    chats=c.execute("select id,title,created_at from chat order by created_at asc").fetchall()
    for cid,title,ct in chats:
        n=c.execute("select count(*) from chat_message where chat_id=?", (cid,)).fetchone()[0]
        print(ct, cid[:8], f"msgs={n}", repr(title)[:80])
except Exception as e:
    print("ERR",e)
