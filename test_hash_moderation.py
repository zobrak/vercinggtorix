"""Sanctions N1 on both databases (scenarios 04 and 06): a sanction of event, of info hash and of author
reaches the catalogue and the quarantine, and nothing else; one decision and one contribution per decision; an
interrupted purge is replayed without doubling anything; lifting one sanction leaves the others; bad targets are
refused."""
import json, sqlite3, tempfile, zlib
import vcgtest
from contextlib import closing
from pathlib import Path
from vercinggtorix_core import security
from vercinggtorix_core.quarantine import lift_moderation, moderation_sql, run_operations

H, O = "0123456789abcdef0123456789abcdef01234567", "89abcdef0123456789abcdef0123456789abcdef"
A, B = "a" * 64, "b" * 64
E = {n: f"{n:064x}" for n in range(1, 8)}
raw = lambda title: zlib.compress(json.dumps({"tags": [["title", title]], "content": ""}).encode())

with tempfile.TemporaryDirectory() as tmp:
    cat = Path(tmp) / "c.db"
    with closing(sqlite3.connect(cat)) as db, db:
        db.executescript("""CREATE TABLE torrents(id INTEGER PRIMARY KEY AUTOINCREMENT,info_hash TEXT UNIQUE,name TEXT);
        CREATE TABLE torrent_uploads(id INTEGER PRIMARY KEY AUTOINCREMENT,torrent_id INTEGER REFERENCES torrents(id) ON DELETE CASCADE,nostr_event_id TEXT UNIQUE,uploader_npub TEXT);
        CREATE TABLE vcggtx_announcements(event_id TEXT PRIMARY KEY,pubkey TEXT);
        CREATE TABLE vcggtx_details(event_id TEXT PRIMARY KEY,raw BLOB);
        CREATE TRIGGER vcggtx_details_delete AFTER DELETE ON vcggtx_announcements BEGIN DELETE FROM vcggtx_details WHERE event_id=old.event_id; END;""")
        # Two authors share the info hash H (scenario 04); O belongs to A alone.
        db.executemany("INSERT INTO torrents(id,info_hash,name) VALUES(?,?,?)", [(1, H, "un"), (2, O, "deux")])
        db.executemany("INSERT INTO torrent_uploads(torrent_id,nostr_event_id,uploader_npub) VALUES(?,?,?)", [(1, E[1], A), (1, E[2], B), (2, E[3], A)])
        db.executemany("INSERT INTO vcggtx_announcements VALUES(?,?)", [(E[1], A), (E[2], B), (E[3], A)])
        db.executemany("INSERT INTO vcggtx_details VALUES(?,?)", [(E[1], raw("Casino un")), (E[2], raw("Film deux")), (E[3], raw("Autre"))])
        vcgtest.engine_tables(db)  # columns and tables of the engine read when a shared torrent is taken again
    vcgtest.security_fixture(cat)
    with closing(security.connect()) as db:
        db.execute("INSERT INTO sec.vcggtx_quarantine(event_id,pubkey,info_hash,title,raw) VALUES(?,?,?,?,?)", (E[4], B, H, "q", raw("Douteux")))
        db.execute("INSERT INTO sec.vcggtx_quarantine(event_id,pubkey,info_hash,title,raw) VALUES(?,?,?,?,?)", (E[5], B, "f" * 40, "q", raw("Autre doute")))
        db.commit()
        count = lambda q, *a: db.execute(q, a).fetchone()[0]

        # Sanction of one event: it alone leaves; one decision, one contribution.
        assert moderation_sql(db, E[1], A, "delete", "test") == 1
        assert count("SELECT count(*) FROM torrent_uploads") == 2 and count("SELECT count(*) FROM vcggtx_details WHERE event_id=?", E[1]) == 0
        assert count("SELECT count(*) FROM sec.vcggtx_decisions WHERE kind='sanction' AND target=?", E[1]) == 1
        assert count("SELECT count(*) FROM sec.vcggtx_learning WHERE event_id=?", E[1]) == 1
        # Asking again records nothing more: no second decision, no second contribution.
        assert moderation_sql(db, E[1], A, "delete", "test") == 0
        assert count("SELECT count(*) FROM sec.vcggtx_decisions WHERE kind='sanction'") == 1 and count("SELECT count(*) FROM sec.vcggtx_learning") == 1

        # Sanction of the info hash from the catalogue (no reference event): the other announcement of H and the
        # quarantined event of H leave; O and the other quarantine entry stay. No contribution without a reference.
        assert moderation_sql(db, H, "", "hash", "test") == 2
        assert [r[0] for r in db.execute("SELECT info_hash FROM torrents")] == [O]
        assert count("SELECT count(*) FROM sec.vcggtx_quarantine") == 1
        assert sorted(r[0] for r in db.execute("SELECT event_id FROM sec.vcggtx_moderation_members WHERE author=?", ("hash:" + H,))) == [E[2], E[4]]
        assert count("SELECT count(*) FROM sec.vcggtx_learning") == 1
        assert count("SELECT count(*) FROM sec.vcggtx_operations WHERE state='attente'") == 0

        # Scenario 06: interruption after the sanction is written and before the purge.
        orig = db.execute
        moderation_ok = []
        class Stop(Exception):
            pass
        def broken(sql, *a):
            if sql.startswith("BEGIN IMMEDIATE") and moderation_ok:
                raise Stop()
            if sql.startswith("COMMIT") and not moderation_ok:
                moderation_ok.append(1)
            return orig(sql, *a)
        class Proxy:
            def __getattr__(self, n):
                return broken if n == "execute" else getattr(db, n)
        try:
            moderation_sql(Proxy(), E[3], A, "ban", "test")
        except Stop:
            pass
        else:
            raise AssertionError("purge not interrupted")
        # The sanction and its decision are there, the purge waits: the engine and the outputs see it already.
        assert count("SELECT count(*) FROM sec.vcggtx_banned_authors WHERE pubkey=?", A) == 1
        assert count("SELECT count(*) FROM sec.vcggtx_operations WHERE state='attente' AND target_type='author'") == 1
        assert security.sanction_target(db, A, E[3]) == "auteur"
        assert count("SELECT count(*) FROM torrent_uploads WHERE uploader_npub=?", A) == 1  # not purged yet
        decisions = count("SELECT count(*) FROM sec.vcggtx_decisions")
        contributions = count("SELECT count(*) FROM sec.vcggtx_learning")
        # Replay: the purge is done once, no decision and no contribution added.
        assert run_operations(db) == 1 and run_operations(db) == 0
        assert count("SELECT count(*) FROM torrent_uploads WHERE uploader_npub=?", A) == 0
        assert count("SELECT count(*) FROM sec.vcggtx_decisions") == decisions and count("SELECT count(*) FROM sec.vcggtx_learning") == contributions
        assert count("SELECT count(*) FROM sec.vcggtx_operations WHERE state='attente'") == 0

        # Lifting one measure leaves the others; the decision is kept, marked lifted, linked to its lift.
        lift_moderation(db, "hash", H)
        assert count("SELECT count(*) FROM sec.vcggtx_banned_hashes") == 0 and count("SELECT count(*) FROM sec.vcggtx_banned_authors") == 1
        assert count("SELECT count(*) FROM sec.vcggtx_excluded_events") == 1
        assert db.execute("SELECT state FROM sec.vcggtx_decisions WHERE kind='sanction' AND target=?", (H,)).fetchone()[0] == "levee"
        assert count("SELECT count(*) FROM sec.vcggtx_decisions WHERE kind='levee' AND target=?", H) == 1
        assert security.sanction_target(db, B, E[2], [H]) == ""  # a new admission becomes possible
        # Contributions are not cancelled by a lift (separate decision).
        assert count("SELECT count(*) FROM sec.vcggtx_learning WHERE state='appliquee'") == contributions

        for bad in ("zz", "0123", "0123456789ABCDEF0123456789ABCDEF01234567", H + "0", ""):
            try:
                moderation_sql(db, bad, "", "hash"); raise SystemExit("accepted: " + bad)
            except ValueError:
                pass
        for event, author, action in ((E[6], "", "ban"), ("x", A, "delete"), (E[6], A, "reset")):
            try:
                moderation_sql(db, event, author, action); raise SystemExit("accepted: " + action)
            except ValueError:
                pass
    # Registry unreadable: answered as such, never as "no sanction" (fail closed).
    with closing(sqlite3.connect(":memory:")) as bare:
        assert security.sanction_target(bare, A, E[1]) == security.TARGET_UNREADABLE
print("Sanctions N1 : portée exacte sur les deux bases, une décision et une contribution, reprise après interruption sans doublon, levée isolée OK")
