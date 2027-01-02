import sqlite3, io, sys, os
sys.stdout=io.TextIOWrapper(sys.stdout.buffer,encoding="utf-8")
c=sqlite3.connect("open-webui-data/webui.db")
out=r"C:\Users\AJAlk\AppData\Local\Temp\opencode\chats"
os.makedirs(out, exist_ok=True)
for cid,title,ct in c.execute("select id,title,created_at from chat order by created_at asc").fetchall():
    rows=c.execute("select role,created_at,content from chat_message where chat_id=? order by created_at asc",(cid,)).fetchall()
    fn=os.path.join(out, f"{cid[:8]}_{title.replace(' ','_').replace('/','-')[:30]}.txt")
    with open(fn,"w",encoding="utf-8") as f:
        f.write(f"CHAT {cid} {title}\n"+"="*80+"\n")
        for role,t,content in rows:
            content=content or ""
            f.write(f"\n---- {role} [{t}] ----\n{content}\n")
    print(fn, os.path.getsize(fn))
