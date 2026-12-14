import sqlite3, tempfile
import vcgtest
from contextlib import closing
from pathlib import Path
from vercinggtorix_core import quarantine as q, security
ns = vars(q)
assert ns["quarantine_severity"](ns["STAT_REASON"]+"taille de l'annonce")[0]=="À vérifier"
assert ns["quarantine_severity"](ns["SEVERAL_REASON"]+"a ; b")[0]=="À vérifier"
assert ns["quarantine_severity"]("Unicode ou contrôle suspect")[0]=="À vérifier"
assert ns["quarantine_severity"]("Séquence de contrôle terminal")[0]=="Élevée"
tmp = tempfile.mkdtemp()
cat = Path(tmp) / "c.db"
with closing(sqlite3.connect(cat)) as db, db:
    db.executescript("""
    CREATE TABLE vcggtx_announcements(event_id PRIMARY KEY,pubkey);
    CREATE TABLE torrents(id INTEGER PRIMARY KEY,info_hash TEXT);
    CREATE TABLE torrent_uploads(id INTEGER PRIMARY KEY AUTOINCREMENT,torrent_id REFERENCES torrents(id) ON DELETE CASCADE,nostr_event_id UNIQUE,uploader_npub);
    CREATE TABLE vcggtx_details(event_id PRIMARY KEY,raw BLOB);
    CREATE TRIGGER vcggtx_details_delete AFTER DELETE ON vcggtx_announcements BEGIN DELETE FROM vcggtx_details WHERE event_id=old.event_id; END;
    """)
vcgtest.security_fixture(cat)
with closing(security.connect()) as db:
    db.execute("PRAGMA foreign_keys=ON")
    author="a"*64; other="b"*64; e="1"*64; f="2"*64; g="3"*64
    db.executemany("INSERT INTO torrents VALUES(?,?)",[(1,"a"*40),(2,"b"*40)])
    db.executemany("INSERT INTO torrent_uploads(torrent_id,nostr_event_id,uploader_npub) VALUES(?,?,?)",[(1,e,author),(2,f,other)])
    db.executemany("INSERT INTO vcggtx_announcements VALUES(?,?)",[(e,author),(f,other)])
    vcgtest.engine_tables(db)  # columns and tables of the engine read when a shared torrent is taken again
    assert ns["moderation_sql"](db,e,author,"ban")==1
    assert db.execute("SELECT pubkey FROM vcggtx_banned_authors").fetchone()==(author,)
    # The ban covers the author: its events are listed as members, not excluded one by one.
    assert db.execute("SELECT count(*) FROM vcggtx_excluded_events").fetchone()[0]==0
    assert set(db.execute("SELECT event_id FROM vcggtx_moderation_members WHERE author=?",(author,)))=={(e,)}
    assert db.execute("SELECT id FROM torrents").fetchall()==[(2,)]
    ns["moderation_sql"](db,e,author,"delete","independent")
    ns["lift_moderation"](db,"ban",author)
    assert db.execute("SELECT pubkey FROM vcggtx_banned_authors").fetchall()==[]
    assert db.execute("SELECT event_id FROM vcggtx_excluded_events").fetchall()==[(e,)]
    ns["lift_moderation"](db,"delete",e)
    assert db.execute("SELECT event_id FROM vcggtx_excluded_events").fetchall()==[]
    # the independent « delete » is lifted last: nothing is stored back, the relays replay what they hold
    assert db.execute("SELECT count(*) FROM torrents").fetchone()[0]==1
    # --- the three scopes, on one torrent announced by two authors (events x,z by A; y by B) ---
    H3="c"*40
    def fresh():
        db.execute("DELETE FROM torrent_uploads WHERE torrent_id=3"); db.execute("DELETE FROM vcggtx_announcements WHERE pubkey IN (?,?)",(author,other))
        db.execute("DELETE FROM torrents WHERE id=3"); db.execute("INSERT INTO torrents(id,info_hash) VALUES(3,?)",(H3,))
        db.executemany("INSERT INTO torrent_uploads(torrent_id,nostr_event_id,uploader_npub) VALUES(3,?,?)",[(X,author),(Y,other),(Z,author)])
        db.executemany("INSERT INTO vcggtx_announcements(event_id,pubkey) VALUES(?,?)",[(X,author),(Y,other),(Z,author)])
        db.executemany("INSERT OR REPLACE INTO vcggtx_details VALUES(?,?)",[(X,b"rx"),(Y,b"ry"),(Z,b"rz")])
    X,Y,Z="4"*64,"5"*64,"6"*64
    events=lambda:sorted(r[0] for r in db.execute("SELECT nostr_event_id FROM torrent_uploads WHERE torrent_id IN (SELECT id FROM torrents WHERE info_hash=?)",(H3,)))
    details=lambda:sorted(r[0] for r in db.execute("SELECT event_id FROM vcggtx_details WHERE event_id IN (?,?,?)",(X,Y,Z)))
    def reset():
        for table in ("vcggtx_banned_authors","vcggtx_banned_hashes","vcggtx_excluded_events","vcggtx_moderation","vcggtx_moderation_members","vcggtx_decisions","vcggtx_operations"): db.execute("DELETE FROM sec."+table)
        fresh()
    reset()
    # an excluded author: all their events leave, the other author's event and the torrent stay
    ns["moderation_sql"](db,X,author,"ban")
    assert events()==[Y] and details()==[Y]
    # one deleted event: only that one, never the others of the same author
    reset(); ns["moderation_sql"](db,X,author,"delete")
    assert events()==sorted([Y,Z]) and details()==sorted([Y,Z])
    # an excluded infohash: every event that carries it, the torrent included
    reset(); ns["moderation_sql"](db,H3,"","hash")
    assert events()==[] and details()==[] and db.execute("SELECT count(*) FROM torrents WHERE info_hash=?",(H3,)).fetchone()[0]==0
    # the result does not depend on the order of the measures: nothing is left for the hash, one registry line per measure
    for order in (("delete","hash"),("ban","hash"),("hash","delete"),("hash","ban"),("hash",)):
        reset()
        for kind in order:
            if kind=="hash": ns["moderation_sql"](db,H3,"","hash")
            else: ns["moderation_sql"](db,X,author,kind)
        assert events()==[] and details()==[], order
        assert sorted(r[0] for r in db.execute("SELECT action FROM vcggtx_moderation"))==sorted(order), order
        # lifting one measure keeps the others in force
        ns["lift_moderation"](db,"hash",H3)
        assert db.execute("SELECT count(*) FROM vcggtx_banned_hashes").fetchone()[0]==0
        assert sorted(r[0] for r in db.execute("SELECT action FROM vcggtx_moderation"))==sorted(k for k in order if k!="hash"), order

print("OK: severity and persistent author ban")

# --- each announcement has its own verdict: the others of the same info hash stay in the quarantine ---
with closing(security.connect()) as db:
    db.executemany("INSERT INTO sec.vcggtx_quarantine(event_id,pubkey,info_hash,raw) VALUES(?,?,?,X'7B7D')",[("ea","p","h1"),("eb","p","h1"),("ec","p","h2")])
with closing(q.ro(vcgtest.config.FACET_DB)) as db:
    assert ns["quarantine_siblings"](db,"ea")==1
    assert ns["quarantine_siblings"](db,"ec")==0
    assert ns["quarantine_siblings"](db,"absent")==0
assert "Rien n'a été supprimé" in ns["moderation_outcome"]("delete",0)
assert "restent en quarantaine" in ns["moderation_outcome"]("delete",1,1)
assert ns["moderation_outcome"]("delete",1)=="1 événement exclu et supprimé des bases."
print("ok")
