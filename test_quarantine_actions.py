"""Quarantine buttons, root side, from the action to the databases (scenario 05): reintegrate with the learning
choice in its two states (required, no default value), delete, ban."""
import json, os, sqlite3, tempfile, zlib
import vcgtest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from vercinggtorix_core import security
from vercinggtorix_core.quarantine import moderate_local, quarantine_db, reintegrate_security

tmp = Path(tempfile.mkdtemp())
main = tmp / "main.db"
E1, E2, E3, E4, E5, A = "1" * 64, "2" * 64, "3" * 64, "4" * 64, "5" * 64, "a" * 64
REASON = "Écritures mélangées dans un mot"
with closing(sqlite3.connect(main)) as db, db:
    db.executescript("""
    CREATE TABLE vcggtx_announcements(event_id PRIMARY KEY,pubkey);
    CREATE TABLE torrents(id INTEGER PRIMARY KEY,info_hash TEXT);
    CREATE TABLE torrent_uploads(id INTEGER PRIMARY KEY AUTOINCREMENT,torrent_id REFERENCES torrents(id) ON DELETE CASCADE,nostr_event_id UNIQUE,uploader_npub);
    CREATE TABLE vcggtx_details(event_id PRIMARY KEY,raw BLOB);
    INSERT INTO torrents VALUES(1,'1111111111111111111111111111111111111111');
    INSERT INTO torrent_uploads(torrent_id,nostr_event_id,uploader_npub) VALUES(1,'%s','%s');
    INSERT INTO vcggtx_announcements VALUES('%s','%s');
    """ % (E3, A, E3, A))
with closing(sqlite3.connect(main)) as db, db:
    vcgtest.engine_tables(db)  # columns and tables of the engine read when a shared torrent is taken again
vcgtest.security_fixture(main)
raw = lambda t: zlib.compress(json.dumps({"tags": [["title", t]], "content": ""}).encode())
with closing(security.connect()) as db:
    for n, event in enumerate((E1, E2, E4, E5), 1):
        db.execute("INSERT INTO sec.vcggtx_passages(id,event_id,pubkey,verified,level,outcome,policy,score) VALUES(?,?,?,1,'N3','quarantaine','p',0.7)", (n, event, A))
        db.execute("INSERT INTO sec.vcggtx_motifs(passage_id,rule,level,field,effect,reason) VALUES(?,'N3.ecritures-melangees','N3','title','quarantaine',?)", (n, REASON))
        db.execute("INSERT INTO sec.vcggtx_quarantine(event_id,pubkey,info_hash,title,raw,passage_id) VALUES(?,?,?,?,?,?)", (event, A, f"{n:040x}", "t", raw(f"Pаypal {n}"), n))
with patch.dict(os.environ, {"HOME": str(tmp)}), patch("pathlib.Path.home", return_value=tmp), patch("os.geteuid", return_value=0):
    def local(sql, *a):
        with closing(quarantine_db()) as q, q:
            return q.execute(sql, a).fetchall()
    for event in (E1, E2, E4, E5):
        local("INSERT INTO rejects(day,event_id,reason,title) VALUES('d',?,?,'t')", event, REASON)
    count = lambda q, *a: security.open_ro().execute(q, a).fetchone()[0]
    # --- Réintégrer: no default value for the learning choice.
    for missing in (None, 1, "oui"):
        try:
            reintegrate_security(E1, REASON, missing); raise SystemExit("learning choice not required")
        except ValueError as exc:
            assert "apprentissage" in str(exc)
    assert count("SELECT count(*) FROM sec.vcggtx_decisions") == 0
    # Choice « yes »: decision recorded with its choice, one contribution of class « bon », release asked.
    message = reintegrate_security(E1, REASON, True)
    assert "Réintégration demandée" in message and "utilisée pour l'apprentissage" in message, message
    assert count("SELECT learn FROM sec.vcggtx_decisions WHERE target=?", E1) == 1
    assert count("SELECT count(*) FROM sec.vcggtx_learning WHERE event_id=? AND class='bon'", E1) == 1
    assert count("SELECT state FROM sec.vcggtx_quarantine WHERE event_id=?", E1) == "liberation"
    assert local("SELECT event_id FROM rejects WHERE event_id=?", E1) == []
    # Choice « no »: decision recorded with its choice, no contribution.
    assert "non utilisée" in reintegrate_security(E2, REASON, False)
    assert count("SELECT learn FROM sec.vcggtx_decisions WHERE target=?", E2) == 0
    assert count("SELECT count(*) FROM sec.vcggtx_learning WHERE event_id=?", E2) == 0
    # Asking twice is refused, without a second decision.
    try:
        reintegrate_security(E1, REASON, True); raise SystemExit("second release accepted")
    except ValueError as exc:
        assert "déjà demandée" in str(exc)
    assert count("SELECT count(*) FROM sec.vcggtx_decisions WHERE target=?", E1) == 1
    # A certain refusal is not reintegrated, and says why; an event that is not held says so.
    try:
        reintegrate_security(E4, "Signature invalide", True); raise SystemExit("refusal accepted")
    except ValueError as exc:
        assert "Réintégration impossible" in str(exc)
    try:
        reintegrate_security(E3, REASON, True); raise SystemExit("unknown accepted")
    except ValueError as exc:
        assert "absent de la quarantaine" in str(exc)
    # --- Supprimer: the quarantined event leaves the quarantine, is excluded, one contribution « abus ».
    progress = []
    message = moderate_local(E4, A, "delete", REASON, progress.append)
    assert message.startswith("1 événement exclu et supprimé"), message
    assert count("SELECT count(*) FROM sec.vcggtx_quarantine WHERE event_id=?", E4) == 0
    assert count("SELECT count(*) FROM sec.vcggtx_excluded_events WHERE event_id=?", E4) == 1
    assert count("SELECT count(*) FROM sec.vcggtx_learning WHERE event_id=? AND class='abus'", E4) == 1
    assert local("SELECT count(*) FROM rejects WHERE event_id=?", E4) == [(0,)]
    again = moderate_local(E4, A, "delete", REASON, progress.append)
    assert again.startswith("Rien n'a été supprimé"), again
    # --- Bannir: every event of the author leaves both databases (catalogue E3, quarantine E5; E1 and E2 are
    # released already but still in the quarantine until the service applies the release).
    message = moderate_local(E5, A, "ban", REASON, progress.append)
    assert message.startswith("4 événements exclus"), message
    assert count("SELECT count(*) FROM sec.vcggtx_banned_authors WHERE pubkey=?", A) == 1
    with closing(sqlite3.connect(main)) as db:
        assert db.execute("SELECT count(*) FROM vcggtx_announcements").fetchone()[0] == 0
    assert count("SELECT count(*) FROM sec.vcggtx_quarantine") == 0
print("Quarantaine : réintégrer (choix d'apprentissage oui/non, sans défaut), supprimer, bannir, de l'action aux bases OK")
