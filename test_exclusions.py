import ast
import vcgtest
import sqlite3
from pathlib import Path
tree = vcgtest.tree()
node = next(x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name == "sanitize_catalogue")
ns = {}
exec(compile(ast.Module(body=[node], type_ignores=[]), "sanitize", "exec"), ns)
db = sqlite3.connect(":memory:")
db.executescript("""
PRAGMA foreign_keys=ON;
ATTACH DATABASE ':memory:' AS sec;
CREATE TABLE torrents(id INTEGER PRIMARY KEY);
CREATE TABLE torrent_uploads(torrent_id INTEGER REFERENCES torrents(id) ON DELETE CASCADE, nostr_event_id TEXT UNIQUE);
CREATE TABLE vcggtx_publications(id INTEGER PRIMARY KEY REFERENCES torrents(id) ON DELETE CASCADE, first_at INTEGER);
CREATE TABLE sec.vcggtx_excluded_events(event_id TEXT PRIMARY KEY NOT NULL, excluded_at INTEGER NOT NULL DEFAULT (unixepoch())) WITHOUT ROWID;
INSERT INTO torrents VALUES(1),(2),(3);
INSERT INTO vcggtx_publications VALUES(2,100);
""")
a,b,c = "a"*64,"b"*64,"c"*64
db.executemany("INSERT INTO torrent_uploads VALUES(?,?)", [(1,a),(1,b),(2,c)])
db.commit()
with db:
    assert ns["sanitize_catalogue"](db) == (2,2,1)
assert db.execute("SELECT id FROM torrents").fetchall()==[(2,)]
assert db.execute("SELECT event_id FROM vcggtx_excluded_events ORDER BY event_id").fetchall()==[(a,),(b,)]
assert db.execute("SELECT COUNT(*) FROM torrent_uploads").fetchone()==(1,)
for eid, expected in [(a,1),(b,1),(c,0),("d"*64,0)]:
    assert db.execute("SELECT EXISTS(SELECT 1 FROM vcggtx_excluded_events WHERE event_id=?)",(eid,)).fetchone()==(expected,)
with db:
    db.execute("DELETE FROM torrents")
assert db.execute("SELECT COUNT(*) FROM vcggtx_excluded_events").fetchone()==(2,)
with db:
    db.execute("DELETE FROM vcggtx_excluded_events")
assert db.execute("SELECT COUNT(*) FROM vcggtx_excluded_events").fetchone()==(0,)
print("OK: exclusions, cascade, nouvelle publication, réinitialisations")
