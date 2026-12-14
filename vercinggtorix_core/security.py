# SPDX-License-Identifier: GPL-3.0-or-later
"""Security database (security.sqlite3): sanctions, decisions, quarantine, learning, operations.

The engine (vcggtx) creates the file beside the catalogue and attaches it to every connection under the schema
``sec``; the interface does the same. Unqualified names resolve in the catalogue first, then in ``sec``: a security
table never exists in the catalogue. Every decision of the user is written here through the root operations
(admin.py); the catalogue is only purged, through the operations queue (``vcggtx_operations``), because SQLite
in WAL mode does not commit two files atomically.
"""

import hashlib
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from . import config

# Copy of securitySchema (internal/database/securitydb.go in vercinggtorix.patch); test_security.py checks that
# both are identical.
SECURITY_SCHEMA = """-- Sanctions N1, decided by the user: independent, cumulative, revocable.
CREATE TABLE IF NOT EXISTS sec.vcggtx_banned_authors(pubkey TEXT PRIMARY KEY NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS sec.vcggtx_banned_hashes(info_hash TEXT PRIMARY KEY NOT NULL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS sec.vcggtx_excluded_events(event_id TEXT PRIMARY KEY NOT NULL,excluded_at INTEGER NOT NULL DEFAULT (unixepoch())) WITHOUT ROWID;
-- Active measures as the interface lists them (action ban, delete, hash).
CREATE TABLE IF NOT EXISTS sec.vcggtx_moderation(action TEXT,target TEXT,author TEXT,reason TEXT,created_at INTEGER DEFAULT (unixepoch()),PRIMARY KEY(action,target));
CREATE TABLE IF NOT EXISTS sec.vcggtx_moderation_members(author TEXT,event_id TEXT,PRIMARY KEY(author,event_id));
-- Journal of the decisions of the user: one line per decision, kept after a lift.
--   kind: sanction, levee, reintegration, derogation, annulation
--   target_type: event, author, hash
--   event_ref: event from which the user decided (unit of learning), '' if none
--   learn: choice « Utiliser cette décision pour l'apprentissage » (1, 0), NULL when not applicable
--   state: active, levee, attente, appliquee, refusee
CREATE TABLE IF NOT EXISTS sec.vcggtx_decisions(id INTEGER PRIMARY KEY,at INTEGER NOT NULL DEFAULT (unixepoch()),origin TEXT NOT NULL DEFAULT 'utilisateur',kind TEXT NOT NULL,target_type TEXT NOT NULL,target TEXT NOT NULL,event_ref TEXT NOT NULL DEFAULT '',rule TEXT NOT NULL DEFAULT '',justification TEXT NOT NULL DEFAULT '',learn INTEGER,state TEXT NOT NULL,related INTEGER,outcome TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS sec.vcggtx_decisions_target ON vcggtx_decisions(kind,state,target_type,target);
-- Laissez-passer: one event, one rule; every other check still applies.
CREATE TABLE IF NOT EXISTS sec.vcggtx_derogations(event_id TEXT NOT NULL,rule TEXT NOT NULL,decision_id INTEGER NOT NULL,PRIMARY KEY(event_id,rule)) WITHOUT ROWID;
-- Policies: version of the rules and thresholds a verdict was given with.
CREATE TABLE IF NOT EXISTS sec.vcggtx_policies(version TEXT PRIMARY KEY NOT NULL,rules TEXT NOT NULL,thresholds TEXT NOT NULL,model TEXT NOT NULL,first_at INTEGER NOT NULL DEFAULT (unixepoch())) WITHOUT ROWID;
-- Passages: one line per traced reception of an identified event, counted
-- once whatever the number of motifs; a reception seen again with the same
-- issue under the same policy only raises its count.
CREATE TABLE IF NOT EXISTS sec.vcggtx_passages(id INTEGER PRIMARY KEY,event_id TEXT NOT NULL,pubkey TEXT NOT NULL DEFAULT '',verified INTEGER NOT NULL DEFAULT 0,relay TEXT NOT NULL DEFAULT '',level TEXT NOT NULL,outcome TEXT NOT NULL,policy TEXT NOT NULL,score REAL,first_at INTEGER NOT NULL DEFAULT (unixepoch()),last_at INTEGER NOT NULL DEFAULT (unixepoch()),count INTEGER NOT NULL DEFAULT 1,UNIQUE(event_id,level,outcome,policy));
CREATE INDEX IF NOT EXISTS sec.vcggtx_passages_at ON vcggtx_passages(last_at);
-- Motifs of a passage: rule, field, measure and threshold compared, effect.
--   effect: rejet, quarantaine, indice
CREATE TABLE IF NOT EXISTS sec.vcggtx_motifs(passage_id INTEGER NOT NULL,rule TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 1,level TEXT NOT NULL,field TEXT NOT NULL DEFAULT '',measure REAL,threshold REAL,effect TEXT NOT NULL,reason TEXT NOT NULL DEFAULT '',PRIMARY KEY(passage_id,rule,field)) WITHOUT ROWID;
-- Quarantine: verified events that passed the preferences; a decision of
-- the user closes the entry. state: attente, liberation (release asked,
-- applied by the service).
CREATE TABLE IF NOT EXISTS sec.vcggtx_quarantine(event_id TEXT PRIMARY KEY NOT NULL,pubkey TEXT NOT NULL,info_hash TEXT NOT NULL,title TEXT NOT NULL DEFAULT '',raw BLOB NOT NULL,relay TEXT NOT NULL DEFAULT '',received_at INTEGER NOT NULL DEFAULT (unixepoch()),passage_id INTEGER,score REAL,state TEXT NOT NULL DEFAULT 'attente',decision_id INTEGER) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS sec.vcggtx_quarantine_author ON vcggtx_quarantine(pubkey);
CREATE INDEX IF NOT EXISTS sec.vcggtx_quarantine_hash ON vcggtx_quarantine(info_hash);
-- Learning: one contribution per decision (UNIQUE: a replay never learns
-- twice), reversible. tokens are hashed: no text of an event is kept.
CREATE TABLE IF NOT EXISTS sec.vcggtx_learning(id INTEGER PRIMARY KEY,decision_id INTEGER NOT NULL UNIQUE,source TEXT NOT NULL,event_id TEXT NOT NULL,class TEXT NOT NULL,tokens TEXT NOT NULL,model TEXT NOT NULL,state TEXT NOT NULL DEFAULT 'appliquee',at INTEGER NOT NULL DEFAULT (unixepoch()),undone_at INTEGER);
-- Counts of the classifier (sum of the applied contributions), and the
-- comparison of its prediction with each decision, by origin.
CREATE TABLE IF NOT EXISTS sec.vcggtx_bayes(token TEXT NOT NULL,class TEXT NOT NULL,count INTEGER NOT NULL,PRIMARY KEY(token,class)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS sec.vcggtx_bayes_check(class TEXT NOT NULL,agreed INTEGER NOT NULL,count INTEGER NOT NULL,PRIMARY KEY(class,agreed)) WITHOUT ROWID;
-- Operations between the two files (purge of a sanction in the catalogue).
-- No copy of a forbidden content. Never creates a verdict.
CREATE TABLE IF NOT EXISTS sec.vcggtx_operations(id INTEGER PRIMARY KEY,action TEXT NOT NULL,target_type TEXT NOT NULL,target TEXT NOT NULL,decision_id INTEGER,state TEXT NOT NULL DEFAULT 'attente',created_at INTEGER NOT NULL DEFAULT (unixepoch()),done_at INTEGER);
CREATE INDEX IF NOT EXISTS sec.vcggtx_operations_state ON vcggtx_operations(state);
-- Measures: N0 abandons by cause, refusals of form, preference refusals
-- (aggregated, no identifier).
CREATE TABLE IF NOT EXISTS sec.vcggtx_counters(key TEXT PRIMARY KEY NOT NULL,value INTEGER NOT NULL) WITHOUT ROWID;
INSERT OR IGNORE INTO sec.vcggtx_counters VALUES('n2',0);
INSERT OR IGNORE INTO sec.vcggtx_counters VALUES('alphabet',0);
-- N3 refusal lines (author, reason, bounded escaped excerpt) and journal of
-- the messages dropped for their size (N0).
CREATE TABLE IF NOT EXISTS sec.vcggtx_refusals(scope TEXT NOT NULL,key TEXT NOT NULL,reason TEXT NOT NULL,count INTEGER NOT NULL,first_seen INTEGER NOT NULL,last_seen INTEGER NOT NULL,sample TEXT NOT NULL DEFAULT '',PRIMARY KEY(scope,key,reason)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS sec.vcggtx_oversize(id INTEGER PRIMARY KEY AUTOINCREMENT,at INTEGER NOT NULL,relay TEXT NOT NULL,size INTEGER NOT NULL,capped INTEGER NOT NULL DEFAULT 0,event_id TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS sec.vcggtx_oversize_at ON vcggtx_oversize(at);
-- Metadata: schema version and state of the classifier at creation.
CREATE TABLE IF NOT EXISTS sec.vcggtx_security_meta(key TEXT PRIMARY KEY NOT NULL,value TEXT NOT NULL) WITHOUT ROWID;
INSERT OR IGNORE INTO sec.vcggtx_security_meta VALUES('schema','1');
INSERT OR IGNORE INTO sec.vcggtx_security_meta VALUES('created_at',CAST(unixepoch() AS TEXT));
"""

#: State of the classifier shipped with this version (InitialModelState in Go): no example, no parameter.
INITIAL_MODEL_STATE = "vide (aucun exemple livré)"

#: Classes of the classifier.
GOOD, ABUSE = "bon", "abus"

#: Answers of sanction_target (SanctionMatch in Go).
TARGET_UNREADABLE = "registre-illisible"
SANCTION_LABELS = {
    "auteur": "auteur sanctionné",
    "evenement": "événement exclu",
    "infohash": "infohash exclu",
    "purge-en-cours": "sanction en cours d'application",
    TARGET_UNREADABLE: "registre des sanctions illisible",
}

_HEX64 = re.compile(r"[a-f0-9]{64}")


class SecurityUnavailable(RuntimeError):
    """The security database cannot be read: every output that depends on it stops (fail closed)."""


def security_path() -> Path:
    """Path of the security database: ``database: security_path:`` of config.yaml, else beside the catalogue."""
    configured = getattr(config, "SECURITY_DB", "") or ""
    return Path(configured) if configured else Path(config.FACET_DB).with_name("security.sqlite3")


def attach(db: sqlite3.Connection, writable: bool = False) -> None:
    """Attach the security database under ``sec``. Read-only unless ``writable``; raises SecurityUnavailable
    when the file does not exist (only the engine creates it, with the rights of the service)."""
    path = security_path()
    if not path.is_file():
        raise SecurityUnavailable(f"Base de sécurité absente : {path} (démarrer le service pour la créer).")
    uri = path.resolve().as_uri() + ("" if writable else "?mode=ro")
    try:
        db.execute("ATTACH DATABASE ? AS sec", (uri,))
    except sqlite3.Error as exc:
        raise SecurityUnavailable(f"Base de sécurité illisible : {exc}") from exc


def connect(timeout: float = 30) -> sqlite3.Connection:
    """Read-write connection to the catalogue with the security database attached (root operations), in autocommit
    mode: each operation opens and closes its own transaction."""
    db = sqlite3.connect(Path(config.FACET_DB).resolve().as_uri(), uri=True, timeout=timeout)
    try:
        db.execute(f"PRAGMA busy_timeout={int(timeout * 1000)}")
        attach(db, writable=True)
        db.executescript(SECURITY_SCHEMA)
        db.execute("INSERT OR IGNORE INTO sec.vcggtx_security_meta VALUES('model_initial',?)", (INITIAL_MODEL_STATE,))
        db.commit()
    except Exception:
        db.close()
        raise
    db.isolation_level = None  # autocommit: the operations open their own transactions (BEGIN IMMEDIATE)
    return db


def create(path: str | Path) -> None:
    """Create an empty security database (tests, migration): the schema of the engine, nothing else."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("ATTACH DATABASE ? AS sec", (str(path),))
        db.executescript(SECURITY_SCHEMA)
        db.execute("INSERT OR IGNORE INTO sec.vcggtx_security_meta VALUES('model_initial',?)", (INITIAL_MODEL_STATE,))
        db.commit()


def has_table(db: sqlite3.Connection, name: str) -> bool:
    """True when the table exists in the catalogue or in the attached security database."""
    query = "SELECT 1 FROM main.sqlite_master WHERE type='table' AND name=?"
    if db.execute("SELECT 1 FROM pragma_database_list WHERE name='sec'").fetchone():
        query += " UNION ALL SELECT 1 FROM sec.sqlite_master WHERE type='table' AND name=?"
        return bool(db.execute(query, (name, name)).fetchone())
    return bool(db.execute(query, (name,)).fetchone())


def sanction_target(db: sqlite3.Connection, pubkey: str, event_id: str, hashes: Any = ()) -> str:
    """Which sanction N1 the author, the event or one of the info hashes falls under (SanctionMatch in Go):
    "auteur", "evenement", "infohash", "purge-en-cours" (purge not finished), "" when none. An unreadable or
    absent security database answers TARGET_UNREADABLE: the caller stops (fail closed)."""
    hashes = [str(h).lower() for h in hashes if h]
    query = """SELECT COALESCE((SELECT 'auteur' FROM sec.vcggtx_banned_authors WHERE pubkey=?),
 (SELECT 'evenement' FROM sec.vcggtx_excluded_events WHERE event_id=?),"""
    args: list = [pubkey, event_id]
    if hashes:
        marks = ",".join("?" * len(hashes))
        query += f" (SELECT 'infohash' FROM sec.vcggtx_banned_hashes WHERE info_hash IN ({marks}) LIMIT 1),"
        query += f" (SELECT 'purge-en-cours' FROM sec.vcggtx_operations WHERE state='attente' AND target_type='hash' AND target IN ({marks}) LIMIT 1),"
        args += hashes + hashes
    query += """ (SELECT 'purge-en-cours' FROM sec.vcggtx_operations WHERE state='attente' AND ((target_type='author' AND target=?) OR (target_type='event' AND target=?)) LIMIT 1),'')"""
    args += [pubkey, event_id]
    try:
        return db.execute(query, args).fetchone()[0]
    except sqlite3.Error:
        return TARGET_UNREADABLE


def open_ro() -> sqlite3.Connection:
    """Read-only connection to the catalogue with the security database attached."""
    db = sqlite3.connect(Path(config.FACET_DB).resolve().as_uri() + "?mode=ro", uri=True, timeout=15)
    try:
        attach(db)
    except Exception:
        db.close()
        raise
    return db


# Learning. The tokens are those of the engine (eventTokens in stats.go): the words of the title, the keywords,
# the clue marks of the verdict, each hashed (HashToken): no text of an event is kept in the model.


def words(title: Any) -> list:
    """Words of a title (Words in Go): lower case, runs of letters and numbers, 2 to 40 characters."""
    out, current = [], []
    for ch in str(title).lower() + " ":
        if ch.isalpha() or ch.isnumeric():
            current.append(ch)
            continue
        if 2 <= len(current) <= 40:
            out.append("".join(current))
        current = []
    return out


def hash_token(token: str) -> str:
    """Form under which a token is learnt (HashToken in Go): "h:" and the first 16 hex digits of its SHA-256."""
    return "h:" + hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]


def event_tokens(event: dict, marks: Any = ()) -> list:
    """Hashed tokens of an event and of its clue marks (EventTokens in Go)."""
    tags = [t for t in event.get("tags") or [] if isinstance(t, list)]
    title = next((str(t[1]) for t in tags if len(t) >= 2 and t[0] == "title"), "")
    plain = words(title) + ["t:" + str(t[1]).lower() for t in tags if len(t) >= 2 and t[0] == "t"] + list(marks)
    return [hash_token(t) for t in plain]


def verdict_marks(db: sqlite3.Connection, event_id: str) -> tuple:
    """(marks, score) of the last admission verdict of an event: the clue marks of its N3 motifs (quarantine or
    clue) as the engine gave them to the classifier, and the prediction recorded then (None when the classifier
    could not answer)."""
    row = db.execute(
        "SELECT id,score FROM sec.vcggtx_passages WHERE event_id=? AND outcome IN ('quarantaine','catalogue') ORDER BY last_at DESC,id DESC LIMIT 1",
        (event_id,),
    ).fetchone()
    if not row:
        return [], None
    marks = [
        "§" + rule[3:]
        for (rule,) in db.execute(
            "SELECT rule FROM sec.vcggtx_motifs WHERE passage_id=? AND level='N3' AND effect IN ('quarantaine','indice') ORDER BY rule",
            (row[0],),
        )
    ]
    return marks, row[1]


def reference_event(db: sqlite3.Connection, event_id: str) -> dict | None:
    """The signed event the user decided from: in the quarantine, else in the catalogue."""
    from .announce import unpack_event

    row = db.execute("SELECT raw FROM sec.vcggtx_quarantine WHERE event_id=?", (event_id,)).fetchone()
    if row is None and has_table(db, "vcggtx_details"):
        row = db.execute("SELECT raw FROM main.vcggtx_details WHERE event_id=?", (event_id,)).fetchone()
    return unpack_event(row[0]) if row else None


def model_version(db: sqlite3.Connection) -> str:
    """State of the classifier (ModelVersion in Go): number of applied contributions and highest identifier."""
    n, last = db.execute(
        "SELECT count(*),COALESCE(max(id),0) FROM sec.vcggtx_learning WHERE state='appliquee'"
    ).fetchone()
    return f"m{n}.{last}"


def learn(db: sqlite3.Connection, decision_id: int, source: str, event_id: str, label: str) -> bool:
    """One contribution for one decision, built from the event the user decided from. A replay of the same
    decision never learns twice (UNIQUE decision_id). The prediction recorded at the entry, when there is one,
    is compared with the decision (vcggtx_bayes_check). False when the event is no longer readable."""
    if label not in (GOOD, ABUSE):
        raise ValueError("classe inconnue")
    if db.execute("SELECT 1 FROM sec.vcggtx_learning WHERE decision_id=?", (decision_id,)).fetchone():
        return False
    event = reference_event(db, event_id)
    if event is None:
        return False
    marks, score = verdict_marks(db, event_id)
    tokens = event_tokens(event, marks)
    if not tokens:
        return False
    db.execute(
        "INSERT INTO sec.vcggtx_learning(decision_id,source,event_id,class,tokens,model) VALUES(?,?,?,?,?,?)",
        (decision_id, source, event_id, label, " ".join(tokens), model_version(db)),
    )
    if score is not None:
        db.execute(
            "INSERT INTO sec.vcggtx_bayes_check VALUES(?,?,1) ON CONFLICT(class,agreed) DO UPDATE SET count=count+1",
            (label, int((score > 0.5) == (label == ABUSE))),
        )
    # The empty token counts the decisions learnt in the class.
    db.executemany(
        "INSERT INTO sec.vcggtx_bayes VALUES(?,?,1) ON CONFLICT(token,class) DO UPDATE SET count=count+1",
        [(t, label) for t in tokens + [""]],
    )
    return True


def unlearn(db: sqlite3.Connection, decision_id: int) -> bool:
    """Cancel the contribution of a decision: its counts are taken back, the line is kept (state annulee)."""
    row = db.execute(
        "SELECT id,class,tokens FROM sec.vcggtx_learning WHERE decision_id=? AND state='appliquee'", (decision_id,)
    ).fetchone()
    if not row:
        return False
    ident, label, tokens = row
    for token in tokens.split() + [""]:
        db.execute("UPDATE sec.vcggtx_bayes SET count=count-1 WHERE token=? AND class=?", (token, label))
    db.execute("DELETE FROM sec.vcggtx_bayes WHERE count<=0")
    db.execute("UPDATE sec.vcggtx_learning SET state='annulee',undone_at=unixepoch() WHERE id=?", (ident,))
    return True


def record_decision(db: sqlite3.Connection, kind: str, target_type: str, target: str, **fields: Any) -> int:
    """Write one decision of the user in the journal and return its identifier. ``fields``: event_ref, rule,
    justification, learn (True, False or None when not applicable), state, related, outcome."""
    learn_choice = fields.get("learn")
    cur = db.execute(
        "INSERT INTO sec.vcggtx_decisions(kind,target_type,target,event_ref,rule,justification,learn,state,related,outcome) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            kind,
            target_type,
            target,
            fields.get("event_ref", ""),
            fields.get("rule", ""),
            str(fields.get("justification", ""))[:512],
            None if learn_choice is None else int(bool(learn_choice)),
            fields.get("state", "active"),
            fields.get("related"),
            fields.get("outcome", ""),
        ),
    )
    return int(cur.lastrowid)


__all__ = [
    "ABUSE",
    "GOOD",
    "INITIAL_MODEL_STATE",
    "SANCTION_LABELS",
    "TARGET_UNREADABLE",
    "SECURITY_SCHEMA",
    "SecurityUnavailable",
    "attach",
    "connect",
    "create",
    "event_tokens",
    "has_table",
    "hash_token",
    "learn",
    "model_version",
    "open_ro",
    "record_decision",
    "reference_event",
    "sanction_target",
    "security_path",
    "unlearn",
    "verdict_marks",
    "words",
]
