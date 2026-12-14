"""Quarantine detail: one factual line per motif of the verdict (reason, rule, effect, field, measure, threshold);
the exact element is not kept, so nothing is highlighted."""
import sqlite3, tempfile
import vcgtest
from contextlib import closing
from pathlib import Path
from rich.text import Text
from vercinggtorix_core import security
from vercinggtorix_core.quarantine import clue_lines, clue_parts, highlight_pieces

with tempfile.TemporaryDirectory() as tmp:
    cat = Path(tmp) / "c.db"
    sqlite3.connect(cat).close()
    vcgtest.security_fixture(cat)
    with closing(security.connect()) as db, db:
        db.execute("INSERT INTO sec.vcggtx_passages(id,event_id,level,outcome,policy) VALUES(1,'ev1','N3','quarantaine','p')")
        db.execute("INSERT INTO sec.vcggtx_motifs VALUES(1,'N3.ecritures-melangees',1,'N3','title',NULL,NULL,'quarantaine','Écritures mélangées dans un mot')")
        db.execute("INSERT INTO sec.vcggtx_motifs VALUES(1,'N3.hors-norme-tag_repete',1,'N3','',5,3,'indice','Hors norme : même tag répété\x1b[2J')")
        db.execute("INSERT INTO sec.vcggtx_quarantine(event_id,pubkey,info_hash,raw,passage_id) VALUES('ev1','p','h',X'7B7D',1)")
    parts = clue_parts("ev1")
    assert [p[1] for p in parts] == ["", ""], parts
    assert parts[0][0] == "Écritures mélangées dans un mot (règle N3.ecritures-melangees, effet : quarantaine, champ : title)", parts
    assert "mesure : 5, seuil : 3" in parts[1][0] and "\x1b" not in parts[1][0], parts  # cleaned for the terminal
    assert clue_lines("ev1").count("\n") == 1
    ev = Text('tags: [["t","same"],["t","same"]]')
    highlight_pieces(ev, "ev1")
    assert ev.spans == []
    assert clue_parts("absent") == [] and clue_parts("") == []
print("Détail de quarantaine : une ligne par motif, nettoyée ; rien à surligner OK")
