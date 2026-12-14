"""After a sanction nothing is sent (first sending and resending): relay_accepts refuses, the queue of publications
to resend is emptied, a bulletin that cites an evicted torrent is refused, the local user space loses what the
sanction forbids. Fail closed: with an unreadable registry nothing is sent and nothing is deleted."""
import json, os, sqlite3, tempfile
import vcgtest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

home = tempfile.mkdtemp(); os.environ["HOME"] = home
from vercinggtorix_core import publication as p, security

db_path = Path(home) / "x.db"
with closing(sqlite3.connect(db_path)) as db, db:
    db.execute("CREATE TABLE torrents(id INTEGER PRIMARY KEY,info_hash TEXT)")
    db.execute("CREATE TABLE torrent_uploads(torrent_id INTEGER,nostr_event_id TEXT,uploader_npub TEXT)")  # read by SANCTION_FREE
sec = vcgtest.security_fixture(db_path)
reg = sqlite3.connect(sec); reg.isolation_level = None
H = "0123456789abcdef0123456789abcdef01234567"; E1 = "1" * 64; E2 = "2" * 64
ann = dict(kind=2003, id=E1, pubkey="b" * 64, tags=[["x", H], ["title", "t"]], content="")
legacy = dict(kind=2003, id=E2, pubkey="b" * 64, tags=[["title", "t"]], content="magnet:?xt=urn:btih:" + H.upper() + "&dn=t")
unsigned = dict(kind=2003, tags=[["x", H], ["title", "brouillon"]], content="")
bulletin = dict(kind=30023, id="3" * 64, pubkey="c" * 64, tags=[["d", "torrents-2026-12-10"], ["e", E1]], content="")
deletion = dict(kind=5, id="4" * 64, pubkey="b" * 64, tags=[["e", E1]], content="")
with patch.object(Path, "home", return_value=Path(home)):
    for ev in (ann, legacy, bulletin, unsigned):
        assert p.sanction_reason(ev) == "", ev  # nothing forbids them yet
    for ev in (ann, bulletin):
        p.save_pending_publication(ev, ["wss://r"], [], ("", ""))
    assert len(p.pending_publications()) == 2
    # Local user space: a draft and a journal line of the same object.
    drafts = p.drafts_folder(); drafts.mkdir(parents=True, exist_ok=True)
    (drafts / "d1.json").write_text(json.dumps({"event": unsigned}))
    (drafts / "d2.json").write_text(json.dumps({"event": dict(unsigned, tags=[["x", "f" * 40]])}))
    p.remember_upload(ann, ["wss://r"], "", "")
    # Unreadable registry: everything is blocked, nothing is deleted (fail closed).
    sec.rename(sec.with_suffix(".off"))
    assert p.sanction_reason(ann) == p.SANCTION_UNREADABLE and not p.sanctioned(p.SANCTION_UNREADABLE)
    assert p.relay_accepts(ann, "wss://r") is False
    assert p.evict_sanctioned_local() == {"reprises": 0, "brouillons": 0, "journal": 0}
    assert p.purge_sanctioned_pending() == 0 and len(p.pending_publications()) == 2
    sec.with_suffix(".off").rename(sec)
    # Sanction of the info hash: tags, legacy magnet content and an unsigned draft (first sending) are blocked.
    reg.execute("INSERT INTO vcggtx_banned_hashes VALUES(?)", (H,))
    for ev in (ann, legacy, unsigned):
        assert "infohash" in p.sanction_reason(ev), ev
    assert p.sanction_reason(bulletin) == ""  # cites E1, not evicted yet
    reg.execute("INSERT INTO vcggtx_moderation_members VALUES(?,?)", ("hash:" + H, E1))
    assert "cité" in p.sanction_reason(bulletin)
    assert p.sanction_reason(deletion) == ""  # a deletion request is never blocked
    assert p.relay_accepts(ann, "wss://r") is False  # zero call to the transport
    counts = p.evict_sanctioned_local()
    assert counts == {"reprises": 2, "brouillons": 1, "journal": 1}, counts
    assert p.pending_publications() == [] and sorted(x.name for x in drafts.glob("*.json")) == ["d2.json"]
    assert p.upload_journal() == {}
    p.save_pending_publication(ann, ["wss://r"], [], ("", ""))
    assert p.pending_publications() == []  # nothing is queued again
    reg.execute("DELETE FROM vcggtx_banned_hashes"); reg.execute("DELETE FROM vcggtx_moderation_members")
    reg.execute("INSERT INTO vcggtx_banned_authors VALUES(?)", ("b" * 64,))
    assert "auteur" in p.sanction_reason(ann)
    reg.execute("DELETE FROM vcggtx_banned_authors"); reg.execute("INSERT INTO vcggtx_excluded_events VALUES(?,0)", (E1,))
    assert "événement exclu" in p.sanction_reason(ann)
    reg.execute("DELETE FROM vcggtx_excluded_events")
    reg.execute("INSERT INTO vcggtx_operations(action,target_type,target) VALUES('purge','event',?)", (E1,))
    assert "en cours" in p.sanction_reason(ann)  # purge not finished: blocked as well
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("INSERT INTO torrents VALUES(7,?)", (H,))
        db.execute("INSERT INTO torrent_uploads VALUES(7,?,?)", (E2, "d" * 64))  # a catalogued torrent has an announcement
    assert p.still_catalogued(7) and not p.still_catalogued(8)
print("OK: aucune annonce ni bulletin sanctionné envoyé (premier envoi, reprise) ; registre illisible : rien envoyé, rien supprimé ; espace local évincé")
