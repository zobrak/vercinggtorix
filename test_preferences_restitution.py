"""Preferences (alphabets) on every restitution (audit of the 0.33.7, A3; « Préférences » and witness with a
Latin title and a Japanese description). The engine applies them after N3 and before storage, for both destinations
(TestScenario02TwoDestinations); here, the interface applies the preferences of the moment to what is already stored:
a sheet or a held event whose prose is outside the selection is not shown, whatever was selected at admission. The
prose is the same as the engine's (proseFields): titles, description, file names, keywords; not the identifiers."""
import json, os, sqlite3, tempfile, zlib
import vcgtest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from vercinggtorix_core import announce, catalogue, publication, quarantine

H = "0123456789abcdef0123456789abcdef01234567"
E1, E2, A = "1" * 64, "2" * 64, "a" * 64

# Prose fields: what reaches the user as text; identifiers and technical fields are left out.
event = {"content": "テスト説明", "tags": [["title", "Film Latin"], ["x", H], ["file", "a.mkv", "1"], ["t", "drame"],
                                       ["summary", "résumé"], ["tracker", "udp://трекер.example:80"], ["i", "imdb:tt1"]]}
assert announce.prose_fields(event) == ["Film Latin", "a.mkv", "drame", "résumé", "テスト説明"]
magnet = {"content": "magnet:?xt=urn:btih:" + H + "&dn=Фильм", "tags": []}
assert announce.prose_fields(magnet) == ["Фильм"]  # the name of a magnet link given as content, when no title tag
assert announce.prose_fields(dict(magnet, tags=[["title", "Film"]])) == ["Film"]
assert catalogue.restitution_alphabets({}) == ("Latin",)
assert catalogue.restitution_alphabets({"latin_only": False}) is None
assert catalogue.restitution_alphabets({"alphabets": ["Latin", "Japonais"]}) == ("Latin", "Japonais")

tmp = Path(tempfile.mkdtemp())
cat = tmp / "vercinggtorix.db"
packed = lambda e: zlib.compress(json.dumps(e).encode())
with closing(sqlite3.connect(cat)) as db, db:
    db.executescript("""CREATE TABLE torrents(id INTEGER PRIMARY KEY,info_hash TEXT UNIQUE NOT NULL);
    CREATE TABLE torrent_uploads(id INTEGER PRIMARY KEY AUTOINCREMENT,torrent_id INTEGER,uploader_npub TEXT,nostr_event_id TEXT UNIQUE,relay_url TEXT);
    CREATE TABLE vcggtx_announcements(event_id TEXT PRIMARY KEY,pubkey TEXT);
    CREATE TABLE vcggtx_details(event_id TEXT PRIMARY KEY,raw BLOB);""")
    vcgtest.engine_tables(db)
    db.execute("INSERT INTO torrents(id,info_hash,name,files) VALUES(1,?,'Film Latin','[]')", (H,))
    db.execute("INSERT INTO torrent_uploads(torrent_id,uploader_npub,nostr_event_id) VALUES(1,?,?)", (A, E1))
    db.execute("INSERT INTO vcggtx_announcements(event_id,pubkey) VALUES(?,?)", (E1, A))
    db.execute("INSERT INTO vcggtx_details VALUES(?,?)", (E1, packed(dict(event, kind=2003))))
vcgtest.security_fixture(cat)
home = tmp / "home"
home.mkdir()
with patch.dict(os.environ, {"HOME": str(home)}), patch("pathlib.Path.home", return_value=home):
    # Stored under an earlier selection; Latin alone now (default): the sheet is not shown, its text never read out.
    for settings, shown in (({}, False), ({"alphabets": ["Latin"]}, False), ({"alphabets": ["Latin", "Japonais", "Cyrillique"]}, True), ({"latin_only": False}, True)):
        with patch.object(publication, "publication_settings", return_value=settings):
            try:
                details, uploads = publication.torrent_details({"id": 1})
            except ValueError as exc:
                assert not shown and "alphabets" in str(exc), (settings, exc)
            else:
                assert shown and uploads[0]["description"] == "テスト説明", settings  # given as signed, unchanged
    # The held events are classified on their whole prose, not on the title alone.
    with closing(sqlite3.connect(cat.with_name("security.sqlite3"))) as sec, sec:
        sec.execute("INSERT INTO vcggtx_passages(id,event_id,pubkey,verified,level,outcome,policy) VALUES(1,?,?,1,'N3','quarantaine','p')", (E2, A))
        sec.execute("INSERT INTO vcggtx_motifs(passage_id,rule,level,field,effect,reason) VALUES(1,'N3.ecritures-melangees','N3','title','quarantaine','Écritures mélangées dans un mot')")
        sec.execute("INSERT INTO vcggtx_quarantine(event_id,pubkey,info_hash,title,raw,passage_id) VALUES(?,?,?,'Film Latin',?,1)", (E2, A, "f" * 40, packed(dict(event, kind=2003))))
    for settings, state in (({"alphabets": ["Latin"]}, "filtered"), ({"alphabets": ["Latin", "Japonais", "Cyrillique"]}, "eligible")):
        with patch.object(quarantine, "publication_settings", return_value=settings):
            quarantine.sync_security_quarantine()
        with closing(quarantine.quarantine_db()) as q:
            assert q.execute("SELECT state FROM quarantine_scope WHERE event_id=?", (E2,)).fetchone() == (state,), settings
print("OK: préférences d'alphabet appliquées à toute la prose restituée (fiche, quarantaine), événement signé inchangé")
