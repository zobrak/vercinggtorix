"""Overview counts reconcile with actual catalogue eligibility."""
import ast
import vcgtest
import sqlite3
import tempfile
from pathlib import Path
from contextlib import closing
from collections import Counter
import re
import unicodedata
src=vcgtest.source()
names={"ro","words","conditions","query_index","alphabet_allowed","progress_snapshot","torrent_origin","unpack_event","parse_announcement","build_magnet","sanction_free"}
ns=dict(globals(),FACET_DB="",PAGE_SIZE=100,FIELDS=range(8))
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[n for n in vcgtest.parse(src).body if isinstance(n,ast.FunctionDef) and n.name in names or isinstance(n,ast.Assign) and getattr(n.targets[0],"id","")=="SANCTION_FREE"],type_ignores=[]),"<overview>","exec"),ns)
with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp)/"test.db"
    with sqlite3.connect(path) as db:
        db.executescript("""
        CREATE TABLE torrents(id INTEGER PRIMARY KEY,name,title,category,size,first_seen_at,updated_at,magnet_uri,imdb_id,trust_score);
        CREATE TABLE torrents_nonlatin(torrent_id INTEGER PRIMARY KEY);
        CREATE TABLE vcggtx_publications(id INTEGER PRIMARY KEY,first_at,last_at);
        CREATE TABLE vcggtx_facet_dirty(id INTEGER PRIMARY KEY);
        CREATE TABLE relays(url,status,enabled);
        CREATE TABLE vcggtx_history_progress(url,state,events,position);
        CREATE TABLE torrent_uploads(torrent_id,nostr_event_id,uploader_npub);
        INSERT INTO torrents VALUES
         (1,'Latin','',2000,1,1,1,'',NULL,0),
         (2,'中文','',2000,1,1,1,'',NULL,0),
         (4,'Pending','',2000,1,1,1,'',NULL,0),
         (5,'Banned','',2000,1,1,1,'',NULL,0),
         (6,'Purging','',2000,1,1,1,'',NULL,0);
        INSERT INTO torrent_uploads VALUES(1,'e1','p'),(2,'e2','p'),(4,'e4','p'),(5,'e5','banned'),(6,'e6','p');
        INSERT INTO torrents_nonlatin VALUES(2);
        INSERT INTO vcggtx_facet_dirty VALUES(4);
        INSERT INTO vcggtx_publications VALUES(1,1,1),(2,0,0);
        INSERT INTO relays VALUES('a','connected',1),('b','error',1),('c','connected',0);
        INSERT INTO vcggtx_history_progress VALUES('a','termine',10,0);
        ALTER TABLE torrents ADD COLUMN info_hash;
        """)
    # The catalogue holds admitted announcements only; the quarantine is a zone of the security database.
    # A sanction (5) or a purge not finished (6) leaves a torrent out until the purge is done.
    sec=vcgtest.security_fixture(path)
    with closing(sqlite3.connect(sec)) as db, db:
        db.execute("INSERT INTO vcggtx_banned_authors VALUES('banned')")
        db.execute("INSERT INTO vcggtx_operations(action,target_type,target) VALUES('purge','event','e6')")
        db.execute("INSERT INTO vcggtx_quarantine(event_id,pubkey,info_hash,raw) VALUES('q1','p','h',X'7B7D')")
        db.execute("INSERT INTO vcggtx_quarantine(event_id,pubkey,info_hash,raw,state) VALUES('q2','p','h',X'7B7D','liberation')")
    # A torrent only queued for its facets (4) stays visible.
    for cfg, visible, filtered in [({},2,1),({"latin_only":False},3,0),({"alphabets":["Latin","Han"]},3,0),({"alphabets":["Latin"]},2,1)]:
        counts,relays=ns["progress_snapshot"](path,cfg)
        assert counts==dict(pending=2,quarantine=1,alphabet=filtered,visible=visible,total=5,undated=4),counts
        _,total,_=ns["query_index"]("",[""]*8,counts=False,path=path,latin_only=cfg.get("latin_only",True) and "alphabets" not in cfg,alphabets=cfg.get("alphabets"))
        assert total==visible
        assert len(relays)==2 and relays[1][2]=="attente"
print("OK: overview totals, mutually exclusive exclusions, dates, relay states")
