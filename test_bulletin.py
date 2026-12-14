"""Read-only catalogue selection and NIP-23 formatting, no external relay."""
import ast, re, sqlite3, unicodedata
import vcgtest
from pathlib import Path
from datetime import datetime, timezone
tree=vcgtest.tree()
names={"alphabet_allowed","bulletin_rows","bulletin_event","bulletin_nevent","clean","human_size","nip49_bits","nip49_polymod","sanction_free"}
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names or isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in {"FAMILIES","_UNSAFE","NIP49_ALPHABET","SANCTION_FREE"} for t in n.targets)]
ns=dict(globals())
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=nodes,type_ignores=[]),"<bulletin>","exec"),ns)
with sqlite3.connect(":memory:") as db:
    db.executescript("""CREATE TABLE torrents_nonlatin(torrent_id); CREATE TABLE torrents(id,name,title,category,info_hash,size);
    CREATE TABLE torrent_uploads(torrent_id,nostr_event_id,uploader_npub);
    CREATE TABLE vcggtx_announcements(event_id,created_at,pubkey);
    CREATE TABLE vcggtx_excluded_events(event_id); CREATE TABLE vcggtx_nip09(event_id,pubkey);""")
    # Security database (sanctions and purges), as the engine attaches it: bulletin_rows reads it (fail closed).
    db.execute("ATTACH DATABASE ':memory:' AS sec")
    db.executescript("""CREATE TABLE sec.vcggtx_banned_hashes(info_hash); CREATE TABLE sec.vcggtx_banned_authors(pubkey);
    CREATE TABLE sec.vcggtx_excluded_events(event_id); CREATE TABLE sec.vcggtx_operations(state,target_type,target);""")
    stamp=int(datetime(2025,1,1,tzinfo=timezone.utc).timestamp())
    for i,cat,offset in [(1,4020,0),(2,4020,30),(3,3040,86399),(4,4020,86400),(5,4020,-1)]:
        h="a"*40 if i in (1,2) else f"{i:040x}"
        ev=f"{i:064x}"
        db.execute("INSERT INTO torrents VALUES(?,?,?,?,?,?)",(i,"Name","[Title]",cat,h,1234))
        db.execute("INSERT INTO torrent_uploads(torrent_id,nostr_event_id) VALUES(?,?)",(i,ev))
        db.execute("INSERT INTO vcggtx_announcements VALUES(?,?,?)",(ev,stamp+offset,"p"))
    rejected=[]
    rows=ns["bulletin_rows"](db,"2025-01-01",rejected=rejected)
    assert len(rejected)==1 and rejected[0]["reason"]=="Doublon infohash"
    assert len(rows)+len(rejected)==3
    assert len(rows)==2 and rows[1]["event_id"]==f"{2:064x}"
    db.execute("INSERT INTO torrents_nonlatin VALUES(2)")
    assert ns["bulletin_rows"](db,"2025-01-01")[1]["event_id"]==f"{1:064x}"
    assert ns["bulletin_rows"](db,"2025-01-01",latin_only=False)[1]["event_id"]==f"{2:064x}"
    assert ns["bulletin_rows"](db,"2025-01-01",include="missing")==[]
    assert ns["bulletin_rows"](db,"2025-01-01",exclude="title")==[]
    rejected=[]
    ns["bulletin_rows"](db,"2025-01-01",rejected=rejected)
    assert rejected[0]["reason"]=="Alphabet non sélectionné"
    approved={(f"{2:064x}","Alphabet non sélectionné")}
    assert ns["bulletin_rows"](db,"2025-01-01",approved=approved)[1]["event_id"]==f"{2:064x}"
    rejected=[]
    assert ns["bulletin_rows"](db,"2025-01-01",approved=approved,rejected=rejected,global_scope=True)[1]["event_id"]==f"{1:064x}"
    assert not rejected
    assert ns["bulletin_rows"](db,"2025-01-01",approved=approved,blocked={f"{2:064x}"})[1]["event_id"]==f"{1:064x}"
    db.execute("DELETE FROM torrents_nonlatin")
    assert len(ns["bulletin_rows"](db,"2025-01-01",4000))==1
    assert len(ns["bulletin_rows"](db,"2025-01-01",(3000,4000)))==2
    assert len(ns["bulletin_rows"](db,"2025-01-01",(3000,)))==1
    assert ns["bulletin_rows"](db,"2025-01-01",())==[]
    assert ns["bulletin_rows"](db,"2025-01-01",(0,))==[]
    db.execute("UPDATE torrents SET title=? WHERE id=2",("x UNION SELECT y",))
    rejected=[]
    ns["bulletin_rows"](db,"2025-01-01",rejected=rejected)
    assert "SQL suspect" in rejected[0]["reason"]
    approved={(f"{2:064x}","Motif SQL suspect (heuristique)")}
    assert ns["bulletin_rows"](db,"2025-01-01",approved=approved)[1]["event_id"]==f"{2:064x}"
    db.execute("UPDATE torrents SET title=? WHERE id=2",("bad\u202e.exe",))
    assert ns["bulletin_rows"](db,"2025-01-01")[1]["event_id"]==f"{1:064x}"
    assert ns["bulletin_rows"](db,"2025-01-01",approved=approved|{(f"{2:064x}","Unicode ou contrôle suspect")})[1]["event_id"]==f"{1:064x}"
    db.execute("INSERT INTO vcggtx_excluded_events VALUES(?)",(f"{1:064x}",))
    assert len(ns["bulletin_rows"](db,"2025-01-01"))==1
    # 0.33.7: the catalogue holds admitted announcements only (verdict at the entry): no security cache to read.
    ev=ns["bulletin_event"]("2025-01-01",rows)
    assert ev["kind"]==30023 and ["d","torrents-2025-01-01"] in ev["tags"]
    assert "nostr:nevent1" in ev["content"] and "magnet:?xt=urn:btih:" in ev["content"]
    assert "Lossless" in ev["content"] and "ISO" in ev["content"]
    assert len([t for t in ev["tags"] if t[0]=="e"])==2
print("OK: UTC, dédoublonnage, catégories, références et liens NIP-23")

for ch in ("\x1b","\x9b","\u061c","\u00ad","\u034f","\u3164","\U000e0001"):
    assert ch not in ns["clean"](ch)
assert ns["clean"]("Été")=="Été"
assert len(ns["clean"]("a"*100000))==65537
assert ns["alphabet_allowed"]("Été 2026",["Latin"])
assert not ns["alphabet_allowed"]("Été 日本",["Latin"])
assert ns["alphabet_allowed"]("日本語",["Japonais"])
assert ns["alphabet_allowed"]("한국",["Coréen"])
