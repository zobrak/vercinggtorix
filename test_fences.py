"""Thresholds of the statistical filter: the code run by the maintenance
(block PYFENCE of vercinggtorix.sh), without any library, on a synthetic
catalogue. The medcouple is checked against reference values obtained with
statsmodels 0.15.0 (exact algorithm) on the same series, and against
statsmodels itself when it happens to be installed."""
import json, random, sqlite3, subprocess, sys, tempfile
import os as _os
from pathlib import Path as _P
EVENV = {**_os.environ, "VCGGTX_EVENTS": str(_P(__file__).resolve().parent / "vercinggtorix_core"), "VCGGTX_MODE": "table"}
_os.environ.update(EVENV)
from pathlib import Path
script = Path(__file__).with_name("vercinggtorix.sh").read_text()
lib = script.split("<<'PYLIB'", 1)[1].split("\n", 1)[1].split("\nPYLIB\n", 1)[0]
code = lib + "\n" + script.split("<<'PYFENCE'", 1)[1].split("\n", 1)[1].split("\nPYFENCE\n", 1)[0]
assert "import numpy" not in code and "statsmodels" not in code
ns = {}
exec(compile(code.rsplit("\nmain(sys.argv[1], sys.argv[2])", 1)[0], "<fences>", "exec"), ns)
medcouple, fences = ns["medcouple"], ns["fences"]
# Reference: statsmodels.stats.stattools.medcouple on the same series.
assert abs(medcouple(sorted([1.0, 2, 3, 4, 5, 6, 7, 8, 9])) - 0.0) < 1e-12
assert abs(medcouple(sorted([1.0, 2, 2, 3, 4, 8, 16, 32, 64, 200])) - 0.7333333333333333) < 1e-12
assert abs(medcouple(sorted([1.0] * 97 + [2, 5, 49])) - 1.0) < 1e-12
assert abs(medcouple(sorted([0.0, 0, 1, 1, 1, 1, 2, 2, 3, 9])) - 0.5555555555555556) < 1e-12
try:
    import numpy
    from statsmodels.stats.stattools import medcouple as reference
    random.seed(3)
    for make in (lambda: round(random.lognormvariate(7.7, 1.2)), lambda: min(int(random.expovariate(.6)), 20), lambda: 1 if random.random() < .97 else random.randint(2, 49), lambda: random.randint(10, 255)):
        for n in (2000, 1999, 501):
            v = sorted(float(make()) for _ in range(n))
            assert abs(medcouple(v) - float(reference(numpy.array(v), use_fast=False))) < 1e-9, n
    compared = "comparé à statsmodels"
except ImportError:
    compared = "valeurs de référence seules (statsmodels absent)"
random.seed(7)
def run(count):
    values = lambda mu, sigma: [int(random.lognormvariate(mu, sigma)) for _ in range(count)]
    data = {"annonces": count,
            "grandeurs": {"taille": values(7.7, 1.0), "description": values(6.7, 1.3), "titre": [min(255, v) for v in values(4.3, 0.4)], "bloc": values(4.3, 0.6),
                          "mots_cles": [min(int(random.expovariate(.6)), 20) for _ in range(count)], "tag_repete": [1] * (count - 3) + [2, 5, 49]},
            "signaux": {"auteur_jour": {"1": count // 2, "5": count // 2 - 40, "40": 40}, "doublons": {"1": 10}}}
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "dump.json").write_text(json.dumps(data))
        (Path(tmp) / "fence.py").write_text(code)
        db = str(Path(tmp) / "t.db")
        # A table left by 0.30.0 (column "floor") is replaced.
        with sqlite3.connect(db) as con:
            con.execute("CREATE TABLE vcggtx_fences(metric TEXT PRIMARY KEY NOT NULL,threshold REAL NOT NULL,inner_fence REAL NOT NULL,outer_fence REAL NOT NULL,floor REAL NOT NULL,sample INTEGER NOT NULL,computed_at INTEGER NOT NULL) WITHOUT ROWID")
            con.execute("INSERT INTO vcggtx_fences VALUES('ancien',1,1,1,1,1,1)")
        con.close()
        out = subprocess.run([sys.executable, "-I", str(Path(tmp) / "fence.py"), db, str(Path(tmp) / "dump.json")], capture_output=True, text=True, env=EVENV)
        assert out.returncode == 0, out.stderr
        con = sqlite3.connect(db)
        rows = {r[0]: r[1:] for r in con.execute("SELECT metric,threshold,inner_fence,outer_fence,above,sample FROM vcggtx_fences")} if "above" in {r[1] for r in con.execute("PRAGMA table_info(vcggtx_fences)")} else {"ancien": None}
        con.close()
        return data, rows, out.stdout
# Too small a catalogue: nothing is computed, nothing is written.
data, rows, text = run(1999)
assert rows == {"ancien": None} and "FILTRE.INSUFFISANT" in text and "2000" in text, text
data, rows, text = run(40000)
assert set(rows) == {"taille", "description", "titre", "bloc", "mots_cles", "tag_repete", "auteur_jour"}, rows.keys()
for key in ("taille", "description", "titre", "bloc", "mots_cles"):
    threshold, inner, outer, above, sample = rows[key]
    # The threshold is the outer fence and nothing else; what lies above is counted.
    assert threshold == outer and inner <= outer and sample == 40000, (key, rows[key])
    assert above == sum(1 for v in data["grandeurs"][key] if v > threshold), key
# No spread (interquartile range zero): there is no norm to leave, the quantity is "non mesurable"
# (threshold 0, never an indicator) and the output says so.
assert rows["tag_repete"][0] == 0 and rows["tag_repete"][3] == 0, rows["tag_repete"]
assert "tag_repete" in text and "non mesurable" in text, text
assert fences([1.0] * 100 + [2.0, 5.0, 49.0]) is None
assert rows["auteur_jour"][4] == 40000
print(f"Seuils statistiques : calcul direct OK, {compared}")
