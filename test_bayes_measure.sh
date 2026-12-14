#!/usr/bin/env bash
# The python measure of the Bayesian filter (status, health) gives the numbers of the Go one (stats_test.go).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; work="$(mktemp -d)"; trap 'rm -rf -- "${work:?}"' EXIT
VPY="${VPY:-python3}"
python3 - "$here/vercinggtorix.sh" <<'PY'
import re, sqlite3, sys
text = open(sys.argv[1], encoding="utf-8").read()
code = re.search(r"BAYES_PY=\"\$\(cat <<'PYBAYES'\n(.*?)\nPYBAYES\n", text, re.S).group(1)
ns = {}; exec(code, ns)
def run(agreed, checked, good, abuse):
    db = sqlite3.connect(":memory:")
    db.executescript("CREATE TABLE vcggtx_bayes(token,class,count); CREATE TABLE vcggtx_bayes_check(class,agreed,count);")
    db.execute("INSERT INTO vcggtx_bayes VALUES('','bon',?),('','abus',?)", (good, abuse))
    if agreed: db.execute("INSERT INTO vcggtx_bayes_check VALUES('abus',1,?)", (agreed,))
    if checked - agreed: db.execute("INSERT INTO vcggtx_bayes_check VALUES('abus',0,?)", (checked - agreed,))
    return ns["bayes_measure"](db, {"vcggtx_bayes", "vcggtx_bayes_check"})
m = run(34, 34, 90, 10); assert m["needed"] == 35 and not m["votes"], m
m = run(35, 35, 90, 10); assert m["votes"], m
m = run(3, 3, 3, 3); assert not m["votes"] and m["needed"] == 4, m
m = run(4, 4, 3, 3); assert m["votes"], m
m = run(50, 50, 40, 0); assert not m["votes"] and m["needed"] == 0, m
assert abs(ns["bayes_measure"].__globals__["math"].sqrt(4) - 2) < 1e-9
print("OK: mesure bayésienne identique à celle du Go")
PY
