"""Old timestamped backups are purged; the Tor setting fails closed."""
import ast, re, tempfile
import vcgtest
from pathlib import Path

source=vcgtest.source()
tree = vcgtest.parse(source)
names = {"backups_kept", "purge_backups", "tor_endpoint"}
ns = {"Path": Path, "re": re}
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names], type_ignores=[]), "t", "exec"), ns)

with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    files = [d / f"catalogue-2026121{i}-101010-000001.db" for i in range(1, 7)]
    for f in files: f.write_text("x")
    (d / "vercinggtorix.db").write_text("script backup")
    (d / "notes.txt").write_text("other")
    (d / "catalogue-evil.db").write_text("not ours")
    conf = d / "maintenance.conf"
    assert ns["backups_kept"](conf) == 3                      # default
    conf.write_text("BACKUP_DIR=/x\nKEEP_BACKUPS=2\n")
    assert ns["backups_kept"](conf) == 2
    conf.write_text("KEEP_BACKUPS=abc\n")
    assert ns["backups_kept"](conf) == 3
    assert ns["purge_backups"](d, files[-1], keep=0) == 0     # 0: keep everything
    assert all(f.exists() for f in files)
    assert ns["purge_backups"](d, files[-1], keep=2) == 4
    assert [f.exists() for f in files] == [False] * 4 + [True] * 2
    for name in ("vercinggtorix.db", "notes.txt", "catalogue-evil.db"):
        assert (d / name).exists(), name                      # never touched
    # The backup just written is never removed, even if it sorts first.
    older = d / "catalogue-20200101-000000-000001.db"; older.write_text("x")
    assert ns["purge_backups"](d, older, keep=1) == 1
    assert older.exists()

# Tor: a missing setting refuses instead of meaning "direct".
class Missing:
    def __init__(self, *_): pass
    def read_text(self): raise FileNotFoundError
ns["Path"] = Missing
try:
    ns["tor_endpoint"]()
    raise SystemExit("réglage Tor absent accepté")
except ValueError:
    pass
class Value:
    text = "off"
    def __init__(self, *_): pass
    def read_text(self): return self.text
ns["Path"] = Value
assert ns["tor_endpoint"]() is None
Value.text = "127.0.0.1:9050\n"
assert ns["tor_endpoint"]() == ("127.0.0.1", 9050)
print("OK: purge des sauvegardes horodatées, réglage Tor explicite obligatoire")
