"""Laissez-passer (« Corriger un faux positif », scenario 05): for one event and the one rule of N3 that
rejected it, identified from the trace; refused without a trace, for a rule of N2, twice; no learning choice; it
reaches no other event and no other rule; it can be withdrawn."""
import sqlite3, tempfile
import vcgtest
from contextlib import closing
from pathlib import Path
from vercinggtorix_core import security
from vercinggtorix_core.quarantine import derogation_engine, rejected_passages

E1, E2, A = "1" * 64, "2" * 64, "a" * 64
tmp = Path(tempfile.mkdtemp())
sqlite3.connect(tmp / "c.db").close()
vcgtest.security_fixture(tmp / "c.db")
with closing(security.connect()) as db:
    db.execute("INSERT INTO sec.vcggtx_passages(id,event_id,pubkey,verified,level,outcome,policy) VALUES(1,?,?,1,'N3','rejet','p'),(2,?,?,1,'N2','rejet','p')", (E1, A, E2, A))
    db.execute("INSERT INTO sec.vcggtx_motifs(passage_id,rule,level,field,effect,reason) VALUES(1,'N3.bidi','N3','title','rejet','Renversement'),(2,'N2.iframe','N2','content','rejet','Iframe')")
assert [(r[0], r[2]) for r in rejected_passages()] == [(E1, "N3.bidi")]  # the trace offers N3 rejections only
for event, rule, why in ((E1, "N3.controle", "Aucune trace"), (E2, "N2.iframe", "règle N3"), ("zz", "N3.bidi", "règle N3")):
    try:
        derogation_engine(event, rule); raise SystemExit("accepted: " + rule)
    except ValueError as exc:
        assert why in str(exc), exc
decision = derogation_engine(E1, "N3.bidi", "faux positif vérifié")
with closing(security.open_ro()) as db:
    assert db.execute("SELECT event_id,rule FROM sec.vcggtx_derogations").fetchall() == [(E1, "N3.bidi")]
    assert db.execute("SELECT kind,learn,rule FROM sec.vcggtx_decisions WHERE id=?", (decision,)).fetchone() == ("derogation", None, "N3.bidi")
    assert db.execute("SELECT count(*) FROM sec.vcggtx_learning").fetchone()[0] == 0
try:
    derogation_engine(E1, "N3.bidi"); raise SystemExit("granted twice")
except ValueError as exc:
    assert "déjà" in str(exc)
assert rejected_passages()[0][7] == 1
derogation_engine(E1, "N3.bidi", lift=True)
with closing(security.open_ro()) as db:
    assert db.execute("SELECT count(*) FROM sec.vcggtx_derogations").fetchone()[0] == 0
    assert db.execute("SELECT state FROM sec.vcggtx_decisions WHERE id=?", (decision,)).fetchone()[0] == "levee"
print("Laissez-passer : un événement, une règle N3 tracée, sans apprentissage, retrait possible OK")
