"""Extraction of the automatic rejections (command rejects): table and CSV, only the rejections, no content."""
import csv, io, sqlite3, subprocess, sys, tempfile
import os as _os
from pathlib import Path as _P
EVENV = {**_os.environ, "VCGGTX_EVENTS": str(_P(__file__).resolve().parent / "vercinggtorix_core"), "VCGGTX_MODE": "table"}
_os.environ.update(EVENV)
from pathlib import Path
script = Path(__file__).with_name("vercinggtorix.sh").read_text()
code = script.split("<<'PYREJECTS'", 1)[1].split("\n", 1)[1].split("\nPYREJECTS\n", 1)[0]
tmp = Path(tempfile.mkdtemp())
(tmp / "r.py").write_text(code)
db = str(tmp / "security.sqlite3")
sys.path.insert(0, str(_P(__file__).resolve().parent))
from vercinggtorix_core import security as _sec
_sec.create(db)
with sqlite3.connect(db) as con:
    # A rejection with a verified author, a rejection of form (author not proven), a quarantine and a catalogue entry.
    con.execute("INSERT INTO vcggtx_passages(id,event_id,pubkey,verified,level,outcome,policy,last_at) VALUES(1,?,?,1,'N3','rejet','p',1000)", ("1" * 64, "a" * 64))
    con.execute("INSERT INTO vcggtx_motifs(passage_id,rule,level,field,effect,reason) VALUES(1,'N3.terminal','N3','content','rejet','Séquence de contrôle terminal')")
    con.execute("INSERT INTO vcggtx_passages(id,event_id,pubkey,verified,level,outcome,policy,last_at) VALUES(2,?,?,0,'N2','rejet','p',1001)", ("3" * 64, "b" * 64))
    con.execute("INSERT INTO vcggtx_motifs(passage_id,rule,level,field,effect,reason) VALUES(2,'N2.tracker-local','N2','tracker','rejet','Tracker visant une destination locale')")
    con.execute("INSERT INTO vcggtx_passages(id,event_id,pubkey,verified,level,outcome,policy,last_at) VALUES(3,?,?,1,'N3','quarantaine','p',1002)", ("2" * 64, "a" * 64))
    con.execute("INSERT INTO vcggtx_motifs(passage_id,rule,level,field,effect,reason) VALUES(3,'N3.ecritures-melangees','N3','title','quarantaine','x')")
def run(fmt):
    out = subprocess.run([sys.executable, "-I", str(tmp / "r.py"), db, fmt], capture_output=True, text=True, env=EVENV)
    assert out.returncode == 0, out.stderr
    return out.stdout
rows = list(csv.reader(io.StringIO(run("csv"))))
import sys as _s; _s.path.insert(0, str(_P(__file__).resolve().parent / "vercinggtorix_core")); import events as _ev
assert tuple(rows[0]) == _ev.CSV_EXPORTS["rejects --csv"]
assert rows[0] == ["date", "evenement", "auteur", "indices"] and len(rows) == 3, rows
# Most recent first; the author only when the signature was verified.
assert rows[1][1] == "3" * 64 and rows[1][2] == "" and rows[1][3] == "N2.tracker-local (Tracker visant une destination locale)", rows
assert rows[2][1] == "1" * 64 and rows[2][2] == "a" * 64 and rows[2][3] == "N3.terminal (Séquence de contrôle terminal)", rows
text = run("table")
assert "FILTRE.REJETS" in text and "N3.terminal" in text and "2" * 64 not in text, text
print("extraction des rejets : ok")
