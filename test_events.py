"""Standard output events: every code emitted anywhere is documented, the document is the generated one."""
import re
import sys
from pathlib import Path

import vcgtest

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here / "vercinggtorix_core"))
import events  # noqa: E402

CODE = r"[A-Z]{2,8}\.[A-Z0-9_]{2,16}"
# emission sites: ev CODE (shell), ("CODE", {...}) (Python), ev("CODE" (Go), printed with a leading code
SITE = re.compile(rf"""(?:\bev(?:_err)? +|\bev_emit +[0-9] +|\(\s*["']|\bev\("|evProgress\("|evErr\("|outevents\.(?:New|Err)\(")({CODE})\b""")
sources = [p for p in here.glob("*.sh") if not p.name.startswith("test_")]
sources += [p for p in here.glob("vercinggtorix_*/*.py") if p.name != "events.py"]
sources += [here / "vercinggtorix", here / "verifier-decouverte.py"]
patch = (here / "vercinggtorix.patch").read_text(errors="replace")
sources_text = {str(p): p.read_text(errors="replace") for p in sources if p.exists()}
sources_text["go"] = "\n".join(l[1:] for l in patch.splitlines() if l.startswith("+") and not l.startswith("+++"))

used = {}
for name, text in sources_text.items():
    for match in SITE.finditer(text):
        used.setdefault(match.group(1), name)
unknown = {c: n for c, n in used.items() if not events.is_documented(c)}
assert not unknown, f"codes émis mais non documentés : {unknown}"
unused = [c for c in events.CATALOGUE if c not in used]
assert not unused, f"codes documentés jamais émis : {unused}"

doc = (here / "docs" / "EVENTS.md").read_text()
assert doc == events.documentation(), "docs/EVENTS.md périmé : python3 vercinggtorix_core/events.py doc > docs/EVENTS.md"

# renderings
import io
buf = io.StringIO()
events.emit([("SANTE.CTRL", {"etat": "OK", "controle": "api", "valeur": "répond phrase", "limite": ""})], "kv", buf)
assert buf.getvalue() == 'SANTE.CTRL etat=OK controle=api valeur="répond phrase" limite=""\n', buf.getvalue()
buf = io.StringIO()
events.emit([("SANTE.CTRL", {"etat": "OK"})], "json", buf)
assert buf.getvalue() == '{"code": "SANTE.CTRL", "etat": "OK"}\n'
out, err = io.StringIO(), io.StringIO()
events.emit([("ERR.REFUS", {"regle": "tor"}), ("SANTE.AUCUN", {})], "kv", out, err)
assert err.getvalue().startswith("ERR.REFUS") and out.getvalue().startswith("SANTE.AUCUN")
for bad in (("INCONNU.X", {}), ("SANTE.CTRL", {"phrase": "x"})):
    try:
        events.emit([bad], "kv", io.StringIO())
    except ValueError:
        pass
    else:
        raise AssertionError(f"{bad} aurait dû être refusé")
print("ok")
