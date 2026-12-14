"""Shared synthetic states for the exploratory tests: one set of fixtures for the catalogue, the quarantine, the moderation
registry and the service. States: ``empty`` (schemas, no rows), ``full`` (hundreds of rows), ``absent`` (no database at all),
``down`` (full data, service unreachable: every API call and URL fetch fails)."""

import json, os, sqlite3, tempfile, urllib.error, urllib.request
from collections import Counter
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import vcgtest

STATES = ("empty", "full", "absent", "down")
SECURITY = [
    ("N3.ecritures-melangees", "Écritures mélangées dans un mot"),
    ("N3.redirection", "Lien de redirection (observation)"),
    ("N3.date-ancienne", "Date antérieure à BitTorrent (2001)"),
]
EDITORIAL = [
    "Alphabet non sélectionné",
    "Catégorie non sélectionnée",
    "Titre recherché absent",
    "Mot-clé exclu",
]


def hexid(n):
    """A 64-hex identifier derived from a number."""
    return f"{n:064x}"


def build_main(path, rows):
    """Catalogue and security databases as the service leaves them: admitted announcements and torrents in the
    catalogue; quarantine (one event in three, with its passage and motif) and moderation registry in the
    security database beside it."""
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
        CREATE TABLE vcggtx_announcements(event_id PRIMARY KEY,pubkey,created_at INTEGER);
        CREATE TABLE torrents(id INTEGER PRIMARY KEY,name TEXT,title TEXT,info_hash TEXT,category INTEGER,size INTEGER);
        CREATE TABLE torrent_uploads(id INTEGER PRIMARY KEY AUTOINCREMENT,torrent_id,nostr_event_id UNIQUE,uploader_npub);
        CREATE TABLE vcggtx_details(event_id PRIMARY KEY,raw BLOB);
        CREATE TABLE vcggtx_facet_dirty(id INTEGER PRIMARY KEY);
        CREATE TABLE torrents_nonlatin(id INTEGER PRIMARY KEY);
        """)
        for i in range(1, rows + 1):
            event, author = hexid(i), hexid(1000 + i % 7)
            db.execute(
                "INSERT INTO torrents VALUES(?,?,?,?,?,?)",
                (i, f"Titre {i}", f"Titre {i}", f"{i:040x}", 2000 + i % 5, i * 1000),
            )
            db.execute(
                "INSERT INTO torrent_uploads(torrent_id,nostr_event_id,uploader_npub) VALUES(?,?,?)",
                (i, event, author),
            )
            db.execute(
                "INSERT INTO vcggtx_announcements VALUES(?,?,?)",
                (event, author, 1765000000 + i),
            )
    vcgtest.security_fixture(path)
    from vercinggtorix_core import security

    with closing(security.connect()) as db, db:
        for i in range(3, rows + 1, 3):
            rule, reason = SECURITY[(i // 3) % 3]
            event = hexid(9000 + i)
            raw = json.dumps({"id": event, "pubkey": hexid(1000 + i % 7), "tags": [["title", f"Douteux {i}"]], "content": ""})
            db.execute(
                "INSERT INTO sec.vcggtx_passages(id,event_id,pubkey,verified,level,outcome,policy,first_at,last_at) VALUES(?,?,?,1,'N3','quarantaine','p',?,?)",
                (i, event, hexid(1000 + i % 7), 1765000000 + i, 1765000000 + i),
            )
            db.execute(
                "INSERT INTO sec.vcggtx_motifs(passage_id,rule,level,effect,reason) VALUES(?,?,'N3','quarantaine',?)",
                (i, rule, reason),
            )
            db.execute(
                "INSERT INTO sec.vcggtx_quarantine(event_id,pubkey,info_hash,title,raw,received_at,passage_id) VALUES(?,?,?,?,?,?,?)",
                (event, hexid(1000 + i % 7), f"{9000 + i:040x}", f"Douteux {i}", raw.encode(), 1765000000 + i, i),
            )
        for i in range(1, min(rows, 12) + 1):
            db.execute(
                "INSERT INTO sec.vcggtx_moderation VALUES(?,?,?,?,?)",
                (
                    ("ban", "delete", "hash")[i % 3],
                    hexid(2000 + i) if i % 3 != 2 else f"{i:040x}",
                    hexid(1000 + i % 7),
                    "motif",
                    1765000000 + i,
                ),
            )


def fill_quarantine(rows):
    """Editorial rejects in the private quarantine database of the user (HOME)."""
    m = vcgtest.load()
    with closing(m.quarantine_db()) as db, db:
        for i in range(rows):
            db.execute(
                "INSERT OR IGNORE INTO rejects(day,event_id,reason,title) VALUES(?,?,?,?)",
                (
                    "2026-12-12",
                    hexid(5000 + i),
                    EDITORIAL[i % 4],
                    f"Rejet éditorial {i}",
                ),
            )


def catalogue_rows(n):
    """Rows as ``query_index`` returns them."""
    return [
        dict(
            id=i,
            name=f"Titre {i}",
            info_hash=f"{i:040x}",
            category=2000 + i % 5,
            size=i * 10**6,
            first_seen_at="2026-12-01",
            updated_at="2026-12-02",
            magnet_uri=f"magnet:?xt=urn:btih:{i:040x}",
            title=f"Titre {i}",
            imdb_id=None,
            first_publication="2026-12-01",
            last_publication="2026-12-02",
        )
        for i in range(1, n + 1)
    ]


class Swap:
    """Replaces a name of the test facade (it applies to every module holding it) and restores it on ``stop``."""

    def __init__(self, target, name, value):
        self.target, self.name, self.value, self.old = target, name, value, None

    def start(self):
        """Replaces the name."""
        self.old = getattr(self.target, self.name)
        setattr(self.target, self.name, self.value)

    def stop(self):
        """Puts the original back."""
        setattr(self.target, self.name, self.old)


def apply(state, m, home=None):
    """Sets HOME, the database and the patches for ``state`` on the facade ``m`` of the test (the one whose application
    runs); returns the list of patchers to stop (``stop(patchers)``)."""
    home = home or tempfile.mkdtemp()
    os.environ["HOME"] = home
    rows = {"empty": 0, "full": 300, "absent": 0, "down": 300}[state]
    patchers = [patch("pathlib.Path.home", return_value=Path(home))]
    main = Path(home) / "main.db"
    if state != "absent":
        build_main(main, rows)
        fill_quarantine(rows)
    m.config.FACET_DB = str(main) if state != "absent" else str(Path(home) / "missing.db")
    m.config.SECURITY_DB = ""
    page = catalogue_rows(min(rows, 50))
    if state == "absent":

        def index(*a, **k):
            raise sqlite3.OperationalError("unable to open database file")
    else:

        def index(*a, **k):
            return (
                page,
                rows,
                [
                    Counter({"Films": rows}),
                    Counter({"Action": rows}),
                    Counter(),
                    Counter(),
                    Counter(),
                    Counter(),
                    Counter(),
                    Counter(),
                ],
            )

    patchers.append(Swap(m, "query_index", index))
    if state in ("down", "absent"):

        def refuse(*a, **k):
            raise urllib.error.URLError("service injoignable")

        patchers.append(patch("urllib.request.OpenerDirector.open", refuse))
        patchers.append(patch("urllib.request.urlopen", refuse))
    if state == "full":
        patchers.append(
            patch(
                "urllib.request.urlopen",
                side_effect=urllib.error.URLError("hors ligne"),
            )
        )
    for p in patchers:
        p.start()
    return patchers


def stop(patchers):
    """Stops the patchers started by ``apply``."""
    for p in reversed(patchers):
        p.stop()
