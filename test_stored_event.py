"""0.29.5: the interface reads the magnet link, the files, the description and the tags
from the single compressed copy of the announcement, exactly as the service does."""
import ast,ipaddress,json,re,sqlite3,tempfile,urllib.parse,zlib
import vcgtest
from contextlib import closing
from pathlib import Path
src=vcgtest.source()
tree=vcgtest.parse(src)
names={"ro","unpack_event","stored_event","build_magnet","valid_tracker","tracker_host","tracker_hostile","tracker_disguised","tracker_internal","magnet_ok","content_magnet","parse_announcement","announcement_meta","torrent_origin","fill_origin","service_alphabets","alphabet_left_out","wanted_alphabets"}
body=[n for n in tree.body if (isinstance(n,ast.FunctionDef) and n.name in names) or (isinstance(n,ast.Assign) and getattr(n.targets[0],"id","") in {"EVENT_LIMIT","SCRIPT_CHOICES","LOCAL_NETWORKS","TRACKER_INJECTION","TRACKER_ACTIVE","MAGNET_LINK","MAGNET_PARAMS","INFO_HASH"})]
ns=dict(globals(),FACET_DB="")
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=body,type_ignores=[]),"<stored>","exec"),ns)
HASH="0123456789abcdef0123456789abcdef01234567"
event={"id":"e"*64,"pubkey":"a"*64,"created_at":10,"kind":2003,"content":"Une description","sig":"f"*128,"tags":[
 ["title","Some.Film.2024.1080p"],["x",HASH],["file","Some.Film/film.mkv","1000"],["file","Some.Film/notes.nfo","24"],
 ["tracker","udp://tracker.example:1337/announce"],["i","newznab:2040"],["t","movie"]]}
# Same literal as internal/indexer/details_test.go.
MAGNET="magnet:?xt=urn:btih:"+HASH+"&dn=Some.Film.2024.1080p&tr=udp%3A%2F%2Ftracker.example%3A1337%2Fannounce"
parsed=ns["parse_announcement"](event)
assert parsed["magnet_uri"]==MAGNET,parsed["magnet_uri"]
assert json.loads(parsed["files"])==[{"name":"Some.Film/film.mkv","size":1000},{"name":"Some.Film/notes.nfo","size":24}]
assert parsed["description"]=="Une description"
assert ns["parse_announcement"]({"content":"magnet:?xt=urn:btih:"+HASH.upper()+"&dn=x","tags":[]})["info_hash"]==HASH
# 0.29.11: nothing is added to an announcement without tracker.
assert ns["build_magnet"](HASH,"A b&c",0,())=="magnet:?xt=urn:btih:"+HASH+"&dn=A+b%26c"
assert ns["unpack_event"](zlib.compress(b"[1]")) is None and ns["unpack_event"](b"\x00garbage") is None and ns["unpack_event"](None) is None
assert ns["unpack_event"](json.dumps(event))==event
with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp)/"test.db"
    with closing(sqlite3.connect(path)) as db,db:
        db.executescript("""
        CREATE TABLE torrents(id INTEGER PRIMARY KEY,info_hash,name,size,magnet_uri,files);
        CREATE TABLE torrent_uploads(torrent_id,nostr_event_id);
        CREATE TABLE vcggtx_announcements(event_id TEXT PRIMARY KEY,pubkey,created_at,category,explicit);
        CREATE TABLE vcggtx_details(event_id TEXT PRIMARY KEY,raw BLOB);
        CREATE TABLE vcggtx_alphabets(name TEXT PRIMARY KEY);
        INSERT INTO vcggtx_alphabets VALUES('Latin');
        INSERT INTO torrents VALUES(1,'%s','Some.Film.2024.1080p',1024,'',''),(2,'%s','Seul',5,'','');
        INSERT INTO torrent_uploads VALUES(1,'%s');
        """%(HASH,"1"*40,event["id"]))
        db.execute("INSERT INTO vcggtx_announcements VALUES(?,?,?,?,1)",(event["id"],event["pubkey"],10,2040))
        db.execute("INSERT INTO vcggtx_details VALUES(?,?)",(event["id"],zlib.compress(json.dumps(event).encode(),9)))
    sec=vcgtest.security_fixture(path)  # the counters of the service live in the security database
    with closing(sqlite3.connect(sec)) as db, db:
        db.execute("UPDATE vcggtx_counters SET value=7 WHERE key='alphabet'")
    with closing(ns["ro"](path)) as db:
        assert ns["stored_event"](db,event["id"])==event
        meta=ns["announcement_meta"](db,event["id"])
        assert meta["description"]=="Une description" and json.loads(meta["tags"])==event["tags"] and meta["signed"] and meta["category"]==2040
        assert ns["announcement_meta"](db,"0"*64) is None
        row=ns["fill_origin"](db,{"id":1,"info_hash":HASH,"name":"Some.Film.2024.1080p","size":1024,"magnet_uri":"","files":""})
        assert row["magnet_uri"]==MAGNET and len(json.loads(row["files"]))==2
        # No stored announcement: a plain link from the info hash, no file list.
        alone=ns["fill_origin"](db,{"id":2,"info_hash":"1"*40,"name":"Seul","size":5,"magnet_uri":"","files":""})
        assert alone["magnet_uri"]=="magnet:?xt=urn:btih:"+"1"*40+"&dn=Seul" and alone["files"]=="[]"
    assert ns["service_alphabets"](path)=={"Latin"} and ns["alphabet_left_out"](path)==7
    assert ns["service_alphabets"](Path(tmp)/"absent.db") is None
assert ns["wanted_alphabets"]({})==["Latin"] and ns["wanted_alphabets"]({"alphabets":["Grec","Latin"]})==["Latin","Grec"]
print("stored event OK")
