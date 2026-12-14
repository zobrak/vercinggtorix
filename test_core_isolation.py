"""The core does not import Textual or Rich (directly or not); the display file holds no SQL, no sudo and no subprocess."""
import ast, subprocess, sys
from pathlib import Path
here = Path(__file__).resolve().parent
FORBIDDEN = ("textual", "rich")
core_files = sorted((here / "vercinggtorix_core").glob("*.py")) + sorted((here / "vercinggtorix_cli").glob("*.py")) \
    + sorted((here / "vercinggtorix_platform").glob("*.py"))
assert len(core_files) > 15, core_files

# 1. No module of the core, of the command-line menus or of the platform layer imports Textual, Rich or the display.
for path in core_files:
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) and node.level == 0 else []
        for name in names:
            assert name.split(".")[0] not in FORBIDDEN + ("vercinggtorix",), f"{path.name} imports {name}"

# 2. Importing every module with Textual and Rich made unavailable works, and neither is loaded afterwards.
probe = f'''
import sys, importlib
sys.modules["textual"] = None; sys.modules["rich"] = None   # any import of them raises ImportError
sys.path.insert(0, {str(here)!r})
for name in {[("vercinggtorix_core." if p.parent.name == "vercinggtorix_core" else p.parent.name + "." ) + p.stem for p in core_files if p.stem != "__init__"]!r}:
    importlib.import_module(name)
loaded = [m for m in sys.modules if m.split(".")[0] in ("textual", "rich") and sys.modules[m] is not None]
assert not loaded, loaded
print("imports ok")
'''
result = subprocess.run([sys.executable, "-I", "-c", probe], capture_output=True, text=True)
assert result.returncode == 0 and "imports ok" in result.stdout, result.stderr[-800:]

# 3. The display file holds no query, no sudo, no subprocess and no direct database access.
display = ast.parse((here / "vercinggtorix").read_text(encoding="utf-8"))
banned_attrs = {"execute", "executemany", "executescript"}
banned_calls = {("sqlite3", "connect"), ("subprocess", "run"), ("subprocess", "Popen"), ("subprocess", "call"),
                ("subprocess", "check_call"), ("subprocess", "check_output"), ("os", "system")}
found = []
for node in ast.walk(display):
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr in banned_attrs: found.append((node.lineno, node.func.attr))
        if isinstance(node.func.value, ast.Name) and (node.func.value.id, node.func.attr) in banned_calls:
            found.append((node.lineno, node.func.value.id + "." + node.func.attr))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("admin_call", "ro", "quarantine_db"):
        found.append((node.lineno, node.func.id))
assert not found, "logic in the display file: " + str(found)
print("OK: cœur sans Textual ni Rich, affichage sans requête ni sudo")
