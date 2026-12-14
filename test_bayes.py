"""Learning of the classifier: one contribution per decision of the user, hashed tokens identical to the engine,
the prediction recorded at the entry compared with the decision, a replay that never learns twice, a cancellation
that takes the counts back; and the journal of dropped messages."""
import json, sqlite3, tempfile, zlib
import vcgtest
from contextlib import closing
from pathlib import Path
from vercinggtorix_core import security as s
from vercinggtorix_core.quarantine import oversize_lines, security_reintegrable, STAT_REASON, SEVERAL_REASON

# Same cut and same hashed tokens as the engine (stats_test.go: TestWords, TestTokenParity).
assert s.words("The.Film-2024 [VOSTFR] é a " + "x" * 41) == ["the", "film", "2024", "vostfr"]
assert s.event_tokens({"tags": [["title", "Ünïcode Casino 2024 x"], ["t", "Movie"]]}, ["§bloc-opaque"]) == [
    "h:b8be8967e4de3eb2", "h:405e6e0273215dab", "h:6557739a67283a8d", "h:d272d6b01dce5df3", "h:40ec3a033b83b4fc"]
assert s.hash_token("") == "h:e3b0c44298fc1c14"

with tempfile.TemporaryDirectory() as tmp:
    cat = Path(tmp) / "c.db"
    with closing(sqlite3.connect(cat)) as db:
        db.executescript("CREATE TABLE vcggtx_details(event_id TEXT PRIMARY KEY,raw BLOB);")
        raw = lambda t: json.dumps({"tags": [["title", t], ["t", "Movie"]], "content": ""}).encode()
        db.execute("INSERT INTO vcggtx_details VALUES('e2',?)", (zlib.compress(raw("Casino Bonus")),))
        db.execute("INSERT INTO vcggtx_details VALUES('e3',?)", (raw("Le Film"),))
        db.commit()
    vcgtest.security_fixture(cat)
    with closing(s.connect()) as db:
        db.execute("INSERT INTO sec.vcggtx_passages(id,event_id,level,outcome,policy,score) VALUES(1,'e1','N3','quarantaine','p',0.9),(2,'e2','N3','catalogue','p',0.2),(3,'e3','N3','catalogue','p',NULL)")
        db.execute("INSERT INTO sec.vcggtx_motifs(passage_id,rule,level,effect) VALUES(1,'N3.ecritures-melangees','N3','quarantaine'),(1,'N3.hors-norme-taille','N3','indice'),(1,'N2.iframe','N2','rejet')")
        db.execute("INSERT INTO sec.vcggtx_quarantine(event_id,pubkey,info_hash,raw,passage_id) VALUES('e1','p','h',?,1)", (zlib.compress(raw("Casino Bonus")),))
        db.commit()
        # Marks of the verdict: the N3 motifs of quarantine and clue, as the engine gave them to the classifier.
        assert s.verdict_marks(db, "e1") == (["§ecritures-melangees", "§hors-norme-taille"], 0.9)
        d1 = s.record_decision(db, "sanction", "event", "e1", event_ref="e1", state="active")
        d2 = s.record_decision(db, "sanction", "event", "e2", event_ref="e2", state="active")
        d3 = s.record_decision(db, "reintegration", "event", "e3", event_ref="e3", learn=True, state="attente")
        assert s.learn(db, d1, "sanction", "e1", s.ABUSE) and s.learn(db, d2, "sanction", "e2", s.ABUSE)
        assert s.learn(db, d3, "reintegration", "e3", s.GOOD)
        assert not s.learn(db, d1, "sanction", "e1", s.ABUSE)  # a replay never learns twice
        assert not s.learn(db, 99, "sanction", "absent", s.ABUSE)  # unreadable event: nothing learnt
        counts = {(t, c): n for t, c, n in db.execute("SELECT token,class,count FROM sec.vcggtx_bayes")}
        h = s.hash_token
        assert counts[("", "abus")] == 2 and counts[("", "bon")] == 1 and counts[(h("casino"), "abus")] == 2
        assert counts[(h("§ecritures-melangees"), "abus")] == 1 and (h("§iframe"), "abus") not in counts
        # No text and no identifier of an event in the model: only hashed tokens.
        assert all(t == "" or (t.startswith("h:") and len(t) == 18) for t, _ in counts)
        # The prediction recorded at the entry is compared with each decision (none for e3).
        assert dict(((c, a), n) for c, a, n in db.execute("SELECT class,agreed,count FROM sec.vcggtx_bayes_check")) == {("abus", 1): 1, ("abus", 0): 1}
        assert s.model_version(db) == "m3.3"
        # Cancellation: the counts go back, the contribution stays recorded as cancelled.
        assert s.unlearn(db, d1) and not s.unlearn(db, d1)
        counts = {(t, c): n for t, c, n in db.execute("SELECT token,class,count FROM sec.vcggtx_bayes")}
        assert counts[("", "abus")] == 1 and counts[(h("casino"), "abus")] == 1 and (h("§ecritures-melangees"), "abus") not in counts
        assert db.execute("SELECT state FROM sec.vcggtx_learning WHERE decision_id=?", (d1,)).fetchone()[0] == "annulee"
        try:
            s.learn(db, 50, "x", "e2", "autre"); raise SystemExit("unknown class accepted")
        except ValueError:
            pass
        db.execute("INSERT INTO sec.vcggtx_oversize(at,relay,size,capped,event_id) VALUES(1700000000,'wss://r',2000000,0,''),(1700000100,'wss://s',70000000,1,?)", ("a" * 64,))
        db.commit()
    lines = oversize_lines()
    assert len(lines) == 2 and lines[0][1] == "wss://s" and lines[0][3] == 1 and lines[0][4] == "a" * 64 and lines[1][2] == 2000000, lines
    assert oversize_lines(str(Path(tmp) / "absent.db")) == []
# Every clue may be lifted by the user; a certain refusal may not.
for reason in ("Lien de redirection (observation)", "Écritures mélangées dans un mot", STAT_REASON + "taille de l'annonce", SEVERAL_REASON + "a ; b"):
    assert security_reintegrable(reason), reason
# A local tracker is rejected in N2: never lifted from the quarantine.
assert not security_reintegrable("Tracker visant une destination locale")
assert not security_reintegrable("Séquence de contrôle terminal") and not security_reintegrable("Motif SQL suspect (heuristique)")
print("Filtre bayésien : une contribution par décision, jetons hachés identiques au moteur, prédiction comparée, annulation ; journal des abandons OK")
