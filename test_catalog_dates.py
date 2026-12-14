"""Standalone regression test for catalogue SQL, without Textual."""
import ast
import vcgtest
import sqlite3
import tempfile
import re
import unicodedata
from pathlib import Path
from collections import Counter
from contextlib import closing
src=vcgtest.source()
tree=vcgtest.parse(src)
names={"ro","words","conditions","query_index","sanction_free"}
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names or isinstance(n,ast.Assign) and getattr(n.targets[0],"id","")=="SANCTION_FREE"]
ns=dict(globals(),FACET_DB="",PAGE_SIZE=100,FIELDS=range(8))
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=nodes,type_ignores=[]),"<catalog>","exec"),ns)
with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp)/"test.db"
    with sqlite3.connect(path) as db:
        db.executescript("""
        CREATE TABLE torrents(id INTEGER PRIMARY KEY,name,title,category,size,first_seen_at,updated_at,magnet_uri,imdb_id,trust_score);
        CREATE TABLE torrents_nonlatin(torrent_id);
        CREATE TABLE vcggtx_publications(id INTEGER PRIMARY KEY,first_at,last_at);
        INSERT INTO torrents VALUES(1,'Old','',2000,10,'2026-12-09','2026-12-09','magnet:','tt1234567',0),
          (2,'New','',2000,20,'2026-12-01','2026-12-01','magnet:',NULL,0),
          (3,'Unknown','',2000,30,'2026-12-10','2026-12-10','magnet:',NULL,0);
        INSERT INTO vcggtx_publications VALUES(1,100,200),(2,50,300);
        ALTER TABLE torrents ADD COLUMN info_hash;
        CREATE TABLE torrent_uploads(torrent_id,nostr_event_id,uploader_npub);
        INSERT INTO torrent_uploads VALUES(1,'e1','p'),(2,'e2','p'),(3,'e3','p');
        """)
    vcgtest.security_fixture(path)
    for sort, expected in [(0,[2,1,3]),(1,[3,1,2]),(4,[1,2,3]),(5,[3,1,2])]:
        page,total,_=ns["query_index"]("",[""]*8,counts=False,path=path,sort=sort)
        assert [r["id"] for r in page]==expected, (sort,page)
        assert total==3
    page,_,_=ns["query_index"]("",[""]*8,offset=1,limit=1,counts=False,path=path)
    assert page[0]["id"]==1
    assert page[0]["imdb_id"]=="tt1234567"
    print("OK: global date sorting, unknown dates, pagination and IMDb field")
