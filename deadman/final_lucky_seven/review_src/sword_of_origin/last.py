import sqlite3, io, sys
sys.stdout=io.TextIOWrapper(sys.stdout.buffer,encoding="utf-8")
c=sqlite3.connect("open-webui-data/webui.db")
rows=c.execute("select role,created_at,substr(content,1,600) from chat_message where chat_id like ? order by created_at asc",("aeea6175%",)).fetchall()
print("LAST 16 msgs of big chat (role, time, snippet):")
for role,ct,content in rows[-16:]:
    print("="*70); print(role,ct); print((content or "")[:600])
