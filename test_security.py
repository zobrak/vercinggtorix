"""Security database: the schema written by the interface is the one of the engine (vercinggtorix.patch,
securitydb.go), the initial state of the model is the same text, and the paths of both databases are read from the
``database:`` block of config.yaml as the engine reads them."""
import re, tempfile
from pathlib import Path
import vcgtest  # noqa: F401  (puts the sources on the path)
from vercinggtorix_core import config
from vercinggtorix_core import security as s

ROOT = Path(__file__).resolve().parent
patch = (ROOT / "vercinggtorix.patch").read_text(encoding="utf-8")
added = "\n".join(line[1:] for line in patch.splitlines() if line.startswith("+") and not line.startswith("+++"))
schema = re.search(r"const securitySchema = `(.*?)`", added, re.S)
assert schema, "securitySchema not found in vercinggtorix.patch"


def statements(text: str) -> list:
    """SQL statements without comments, white space normalised."""
    text = re.sub(r"--[^\n]*", "", text)
    return sorted(" ".join(part.split()) for part in text.split(";") if part.strip())


assert statements(schema.group(1)) == statements(s.SECURITY_SCHEMA), "schema of the interface differs from the engine"
model = re.search(r'const InitialModelState = "([^"]*)"', added)
assert model and model.group(1) == s.INITIAL_MODEL_STATE, model

with tempfile.TemporaryDirectory() as tmp:
    # A fresh security database holds every table, empty, and the initial state of the model.
    path = Path(tmp) / "security.sqlite3"
    s.create(path)
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(path)) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"vcggtx_quarantine", "vcggtx_passages", "vcggtx_motifs", "vcggtx_learning", "vcggtx_bayes"} <= tables, tables
        assert db.execute("SELECT value FROM vcggtx_security_meta WHERE key='model_initial'").fetchone()[0] == s.INITIAL_MODEL_STATE
    # Paths: database.path and database.security_path, comments and quotes ignored; another block is not read.
    conf = Path(tmp) / "config.yaml"
    conf.write_text("server:\n  path: /nope\ndatabase:\n  path: \"/srv/cat.db\"  # catalogue\n  security_path: /srv/sec.sqlite3\n", encoding="utf-8")
    saved = config.CONFIG
    try:
        config.CONFIG = str(conf)
        assert config.configured_database("path", "d") == "/srv/cat.db"
        assert config.configured_database("security_path", "") == "/srv/sec.sqlite3"
        conf.write_text("database:\n  path: /srv/cat.db\n", encoding="utf-8")
        assert config.configured_database("security_path", "") == ""
        config.CONFIG = str(Path(tmp) / "absent.yaml")
        assert config.configured_database("path", "d") == "d"
    finally:
        config.CONFIG = saved
    # Without security_path, the security database sits beside the catalogue.
    saved_facet, saved_sec = config.FACET_DB, config.SECURITY_DB
    try:
        config.FACET_DB, config.SECURITY_DB = "/srv/x/cat.db", ""
        assert s.security_path() == Path("/srv/x/security.sqlite3")
        config.SECURITY_DB = "/elsewhere/sec.db"
        assert s.security_path() == Path("/elsewhere/sec.db")
    finally:
        config.FACET_DB, config.SECURITY_DB = saved_facet, saved_sec
print("test_security: OK")
