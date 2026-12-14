"""Shared info hash and interrupted purge (audit of the 0.33.7, A1 and A2; scenarios 04 and 06).

A1: after the eviction of an author or of an event, the data a torrent row derives from its announcements are taken
again from the announcements still admitted: the evicted title no longer reaches the list, the search, the sheet or
the bulletin. A2: between the sanction and the end of its purge, nothing of the torrent is read (list, sheet,
bulletin, quarantine), even from a new process; the purge is replayed at the start of the service (resume_purges,
idempotent), and a failure is written to the journal while the reads stay blocked. The local quarantine loses the
lines of a sanctioned event. The engine side (search API, Torznab, after a restart) is checked by the recette
TestRecetteBuild / TestRecetteServe and by internal/database (SanctionFreeCondition)."""
import io, json, os, sqlite3, tempfile, zlib
import vcgtest
from contextlib import closing, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from vercinggtorix_core import catalogue, config, publication, quarantine, security

tmp = Path(tempfile.mkdtemp())
cat = tmp / "vercinggtorix.db"
H = "0123456789abcdef0123456789abcdef01234567"
A, B = "a" * 64, "b" * 64
ALPHA, BRAVO = "1" * 64, "2" * 64
now = int(datetime.now(timezone.utc).timestamp())


def packed(title, description, keyword, extra=()):
    event = {"kind": 2003, "content": description,
             "tags": [["title", title], ["x", H], ["file", "temoin.mkv", "10"], ["t", keyword], *extra]}
    return zlib.compress(json.dumps(event).encode())


def build():
    """Two authors announce the same info hash; Alpha (older) gave the torrent row its name, keyword and media id."""
    if cat.exists():
        cat.unlink()
    for suffix in ("-wal", "-shm"):
        Path(str(cat) + suffix).unlink(missing_ok=True)
    with closing(sqlite3.connect(cat)) as db, db:
        db.executescript("""CREATE TABLE torrents(id INTEGER PRIMARY KEY AUTOINCREMENT,info_hash TEXT UNIQUE NOT NULL);
        CREATE TABLE torrent_uploads(id INTEGER PRIMARY KEY AUTOINCREMENT,torrent_id INTEGER REFERENCES torrents(id) ON DELETE CASCADE,
          uploader_npub TEXT,nostr_event_id TEXT UNIQUE,relay_url TEXT);
        CREATE TABLE vcggtx_announcements(event_id TEXT PRIMARY KEY,pubkey TEXT);
        CREATE TABLE vcggtx_details(event_id TEXT PRIMARY KEY,raw BLOB);
        CREATE TRIGGER vcggtx_details_delete AFTER DELETE ON vcggtx_announcements BEGIN DELETE FROM vcggtx_details WHERE event_id=old.event_id; END;""")
        vcgtest.engine_tables(db)
        db.execute("INSERT INTO torrents(id,info_hash,name,size,category,title,imdb_id) VALUES(1,?,'Titre Alpha',10,2000,'Alpha (TMDB)','tt0000001')", (H,))
        db.executemany("INSERT INTO torrent_uploads(torrent_id,uploader_npub,nostr_event_id,relay_url) VALUES(1,?,?,'wss://r')", [(A, ALPHA), (B, BRAVO)])
        db.executemany("INSERT INTO vcggtx_announcements(event_id,pubkey,created_at,category,explicit) VALUES(?,?,?,?,0)",
                       [(ALPHA, A, now - 100, 2000), (BRAVO, B, now - 50, 5000)])
        db.executemany("INSERT INTO vcggtx_details VALUES(?,?)", [
            (ALPHA, packed("Titre Alpha", "Description Alpha", "alphamot", [["i", "imdb:tt0000001"]])),
            (BRAVO, packed("Titre Bravo", "Description Bravo", "bravomot"))])
        db.execute("INSERT INTO vcggtx_publications VALUES(1,?,?)", (now - 100, now - 50))
        db.execute("INSERT INTO vcggtx_facet_metadata VALUES(1,'alphamot imdb:tt0000001','')")
        db.execute("INSERT INTO vcggtx_media_ids VALUES(1,'imdb:tt0000001')")
        db.execute("INSERT INTO vcggtx_facets VALUES(1,0,'2000')")
    sec = cat.with_name("security.sqlite3")
    sec.unlink(missing_ok=True)
    vcgtest.security_fixture(cat)


def reads():
    """What the interface serves of the torrent: list, sheet, bulletin of the day (titles)."""
    page, total, _ = catalogue.query_index("", [None] * len(config.FIELDS), alphabets=["Latin"], path=config.FACET_DB)
    try:
        sheet = publication.torrent_details({"id": 1})[0]["name"]
    except ValueError:
        sheet = None
    with closing(security.open_ro()) as db:
        db.row_factory = sqlite3.Row
        day = datetime.now(timezone.utc).date().isoformat()
        bulletin = [r["title"] for r in quarantine.bulletin_rows(db, day, latin_only=False)]
    return [r["name"] for r in page], sheet, bulletin


home = tmp / "home"
home.mkdir()
with patch.dict(os.environ, {"HOME": str(home)}), patch("pathlib.Path.home", return_value=home):
    # --- A1, sanction of the event Alpha, then of the author Alpha: the row is taken again from Bravo alone.
    for action, target in (("delete", ALPHA), ("ban", A)):
        build()
        assert reads() == (["Titre Alpha"], "Titre Alpha", ["Alpha (TMDB)"]), reads()
        with closing(security.connect()) as db:
            assert quarantine.moderation_sql(db, ALPHA, A, action, "test") == 1
            row = db.execute("SELECT name,size,category,title,imdb_id,upload_count FROM torrents").fetchone()
            assert row == ("Titre Bravo", 10, 5000, None, None, 1), (action, row)  # enriched fields of Alpha's name emptied
            assert db.execute("SELECT tags FROM vcggtx_facet_metadata").fetchone() == ("bravomot",)
            assert db.execute("SELECT count(*) FROM vcggtx_media_ids").fetchone() == (0,)
            assert db.execute("SELECT first_at,last_at FROM vcggtx_publications").fetchone() == (now - 50, now - 50)
            assert db.execute("SELECT count(*) FROM vcggtx_facets").fetchone() == (0,)
            assert db.execute("SELECT id FROM vcggtx_facet_dirty").fetchall() == [(1,)]  # the service computes them again
        names, sheet, bulletin = reads()
        assert names == ["Titre Bravo"] and sheet == "Titre Bravo" and bulletin == ["Titre Bravo"], (action, names, sheet, bulletin)
        page, _, _ = catalogue.query_index("Alpha", [None] * len(config.FIELDS), alphabets=["Latin"], path=config.FACET_DB)
        assert page == []
        # The signed event of Bravo is not touched.
        with closing(security.open_ro()) as db:
            kept = zlib.decompress(db.execute("SELECT raw FROM vcggtx_details WHERE event_id=?", (BRAVO,)).fetchone()[0])
        assert json.loads(kept)["tags"][0] == ["title", "Titre Bravo"]

    # --- A2, interruption after the sanction is written and before the purge, for each target.
    for action, target in (("delete", ALPHA), ("ban", A), ("hash", H)):
        build()
        with closing(sqlite3.connect(cat)) as db, db:
            db.execute("INSERT INTO torrents(id,info_hash,name) VALUES(2,?,'Autre')", ("f" * 40,))
            db.execute("INSERT INTO torrent_uploads(torrent_id,uploader_npub,nostr_event_id) VALUES(2,?,?)", (B, "3" * 64))
        with closing(security.connect()) as db:
            db.execute("INSERT INTO sec.vcggtx_passages(id,event_id,pubkey,verified,level,outcome,policy) VALUES(9,?,?,1,'N3','quarantaine','p')", ("4" * 64, A))
            db.execute("INSERT INTO sec.vcggtx_motifs(passage_id,rule,level,field,effect,reason) VALUES(9,'N3.ecritures-melangees','N3','title','quarantaine','Écritures mélangées dans un mot')")
            db.execute("INSERT INTO sec.vcggtx_quarantine(event_id,pubkey,info_hash,title,raw,passage_id) VALUES(?,?,?,'q',?,9)",
                       ("4" * 64, A, H, packed("Doute Alpha", "x", "t")))
            ref, author = (H, "") if action == "hash" else (ALPHA, A)
            orig, written = db.execute, []

            class Stop(Exception):
                pass

            def broken(sql, *a):
                if sql.startswith("BEGIN IMMEDIATE") and written:
                    raise Stop()
                if sql.startswith("COMMIT"):
                    written.append(1)
                return orig(sql, *a)

            class Proxy:
                def __getattr__(self, name):
                    return broken if name == "execute" else getattr(db, name)

            try:
                quarantine.moderation_sql(Proxy(), ref, author, action, "test")
            except Stop:
                pass
            else:
                raise AssertionError("purge not interrupted")
            assert db.execute("SELECT count(*) FROM sec.vcggtx_operations WHERE state='attente'").fetchone() == (1,)
            assert db.execute("SELECT name FROM torrents WHERE id=1").fetchone() == ("Titre Alpha",)  # not purged yet
        # New connections, as after a restart: nothing of the torrent is read, the other torrent still is.
        names, sheet, bulletin = reads()
        assert names == ["Autre"] and sheet is None and "Titre Alpha" not in bulletin, (action, names, sheet, bulletin)
        assert not publication.still_catalogued(1) and publication.still_catalogued(2)
        quarantine.sync_security_quarantine()
        with closing(quarantine.quarantine_db()) as q:
            # Held event of the same author and hash: hidden while an author or hash purge waits, not for an event one.
            assert q.execute("SELECT count(*) FROM rejects WHERE event_id=?", ("4" * 64,)).fetchone() == ((1,) if action == "delete" else (0,))
            q.execute("INSERT INTO rejects(day,event_id,reason,title) VALUES('d',?,'Doublon infohash','Titre Alpha')", (ALPHA,))
            q.commit()
        assert quarantine.evict_sanctioned_rejects() == 1  # the line of Alpha, sanctioned in every case
        # Start of the service: the purge is replayed once, then nothing more (idempotent).
        out = io.StringIO()
        with redirect_stdout(out):
            assert quarantine.resume_purges("kv") == 0
            assert quarantine.resume_purges("kv") == 0
        lines = out.getvalue().splitlines()
        assert lines[0].startswith("OP.BILAN operation=reprise-purges etat=OK") and "1 purge(s)" in lines[0], lines
        assert "0 purge(s) en attente reprise(s), 0 événement(s)" in lines[1], lines
        names, sheet, bulletin = reads()
        expected = ["Autre"] if action == "hash" else ["Autre", "Titre Bravo"]
        assert sorted(names) == expected and sheet == (None if action == "hash" else "Titre Bravo"), (action, names, sheet)
        with closing(security.open_ro()) as db:
            # The held event of the same author and hash leaves with an author or hash sanction, not with an event one.
            assert db.execute("SELECT count(*) FROM sec.vcggtx_quarantine").fetchone() == ((1,) if action == "delete" else (0,))

    # --- A failure of the resumption is written to the journal (state ECHEC, exit 1) and the reads stay blocked.
    build()
    with closing(security.connect()) as db:
        db.execute("INSERT INTO sec.vcggtx_operations(action,target_type,target) VALUES('purge','event',?)", (ALPHA,))
    out = io.StringIO()
    with redirect_stdout(out), patch.object(quarantine, "run_operations", side_effect=sqlite3.OperationalError("database is locked")):
        assert quarantine.resume_purges("kv") == 1
    assert "etat=ECHEC" in out.getvalue() and "database is locked" in out.getvalue() and "bloquées" in out.getvalue()
    assert reads()[0] == [] and reads()[1] is None
    # Without security database (first start of the service), nothing to replay.
    cat.with_name("security.sqlite3").unlink()
    out = io.StringIO()
    with redirect_stdout(out):
        assert quarantine.resume_purges("kv") == 0
    assert "rien à reprendre" in out.getvalue()

# The unit starts the resumption under the account of the service, before the engine, and a failure does not stop it.
unit = (Path(__file__).parent / "vercinggtorix.service").read_text()
assert "ExecStartPre=-/usr/local/bin/vercinggtorix --resume-purges\nExecStart=/usr/local/bin/vcggtx" in unit
assert "User=vercinggtorix" in unit
source = (Path(__file__).parent / "vercinggtorix").read_text()
assert "    if args.resume_purges:\n        return resume_purges(\"kv\")" in source
assert source.index("if args.resume_purges") < source.index("if os.geteuid() == 0:\n        return run_as_interface_user()")
print("OK: infohash partagé repris des annonces restantes ; lectures bloquées entre sanction et purge ; reprise au démarrage idempotente, échec journalisé")
