"""Alphabet scope of the quarantine: the titles of the events held in the security database, classified by the
alphabets of the settings, reversibly."""
import ast, sqlite3
import vcgtest
tree = vcgtest.tree()
ns = dict(globals(), EVENT_LIMIT=16 << 20)
ns.setdefault("config", vcgtest.config)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in {"alphabet_allowed", "quarantine_alphabet_scope"}], type_ignores=[]), "<scope>", "exec"), ns)
target = sqlite3.connect(":memory:")
rows = {("e1", "漢字"), ("e2", "Latin"), ("e3", "")}
scope = ns["quarantine_alphabet_scope"]
scope(rows, target, {})
assert dict(target.execute("SELECT * FROM quarantine_scope")) == {"e1": "filtered", "e2": "eligible", "e3": "unknown"}
scope(rows, target, {"alphabets": ["Latin", "Han"]})
assert dict(target.execute("SELECT * FROM quarantine_scope"))["e1"] == "eligible"
scope(rows, target, {"latin_only": False})
assert target.execute("SELECT count(*) FROM quarantine_scope").fetchone()[0] == 0
print("OK: reversible alphabet scope of the quarantine")
