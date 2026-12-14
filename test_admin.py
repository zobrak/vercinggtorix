"""Root operations of the interface: fixed list, parameters checked by root."""
import ast,io,json,os,re,sys,sqlite3,subprocess
import vcgtest
from contextlib import closing,redirect_stdout
from pathlib import Path
from unittest.mock import patch
tree=vcgtest.tree()
names={"admin_main","admin_call","clean","security_reintegrable"}
consts={"SECURITY_REINTEGRABLE","STAT_REASON","SEVERAL_REASON","ADMIN_PATH","ADMIN_MAINTENANCE","ADMIN_OPERATIONS","ADMIN_DENIED"}
ns={"os":os,"re":re,"json":json,"sys":sys,"sqlite3":sqlite3,"subprocess":subprocess,"closing":closing,"Path":Path}
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[n for n in tree.body if (isinstance(n,ast.FunctionDef) and n.name in names) or (isinstance(n,ast.Assign) and getattr(n.targets[0],"id","") in consts)],type_ignores=[]),"<admin>","exec"),ns)
calls=[]
ns["maintenance"]=lambda op:calls.append(("maintenance",op)) or "fait"
ns["moderate_engine"]=lambda *a:calls.append(("moderate",)+a) or 2
ns["lift_moderation"]=lambda db,*a:calls.append(("lift",)+a)
ns["reintegrate_engine"]=lambda *a:calls.append(("reintegrate",)+a) or 1
ns["unlearn_engine"]=lambda *a:calls.append(("unlearn",)+a) or True
ns["derogation_engine"]=lambda *a:calls.append(("derogation",)+a) or 7
import contextlib, types
ns["moderation_lock"]=contextlib.nullcontext
ns["security"]=types.SimpleNamespace(connect=lambda:sqlite3.connect(":memory:"))
def run(op,data,uid=0):
    out=io.StringIO()
    with patch("os.geteuid",return_value=uid),patch("sys.stdin",io.StringIO(data if isinstance(data,str) else json.dumps(data))),patch("sqlite3.connect",return_value=sqlite3.connect(":memory:")),redirect_stdout(out):
        code=ns["admin_main"](op)
    return code,json.loads(out.getvalue())
E,A="a"*64,"b"*64
assert run("backup",{})==(0,{"ok":True,"result":"fait"})
assert run("backup",{},uid=1000)[0]==1 and not calls[1:]
assert run("backup",{"x":1})[0]==1
assert run("shell",{})[0]==1
assert run("moderate",{"event":E,"author":"not-hex","action":"delete","reason":"r\x1b[0m"})==(0,{"ok":True,"result":2})
assert calls[-1]==("moderate",E,"","delete","r\\x1b[0m"),calls[-1]
assert run("moderate",{"event":E,"author":"","action":"ban","reason":""})[0]==1
assert run("moderate",{"event":E,"author":A,"action":"ban","reason":"","extra":1})[0]==1
assert run("moderate",{"event":E+"0","author":A,"action":"ban","reason":""})[0]==1
assert run("moderate",{"event":E,"author":A,"action":"ban","reason":"x"*513})[0]==1
assert run("lift",{"action":"ban","target":A})[0]==0 and calls[-1]==("lift","ban",A)
assert run("lift",{"action":"reset","target":A})[0]==1
assert run("reintegrate",{"event":E,"reason":"Signature invalide"})[0]==1
assert run("reintegrate",{"event":E,"reason":"Motif SQL suspect (heuristique)"})[0]==1  # certain refusal, not a clue
for good in ("Cumul : bloc sans espace ; taille de l'annonce","Hors norme : taille de l'annonce","Écritures mélangées dans un mot","Lien de redirection (observation)"):
    for learn in (True,False):
        assert run("reintegrate",{"event":E,"reason":good,"learn":learn})==(0,{"ok":True,"result":1}),good
        assert calls[-1]==("reintegrate",E,good,learn)
# The learning choice is required, with no default value.
count=len(calls)
assert "apprentissage" in run("reintegrate",{"event":E,"reason":"Écritures mélangées dans un mot"})[1]["error"]
assert "apprentissage" in run("reintegrate",{"event":E,"reason":"Écritures mélangées dans un mot","learn":1})[1]["error"]
assert len(calls)==count
assert "motif" in run("reintegrate",{"event":E,"reason":"Signature invalide","learn":True})[1]["error"].lower()
assert "Identifiant" in run("reintegrate",{"event":"zz","reason":"Cumul : a ; b","learn":True})[1]["error"]
# Cancellation of a contribution and laissez-passer: parameters checked by root.
assert run("unlearn",{"decision":3})==(0,{"ok":True,"result":True}) and calls[-1]==("unlearn",3)
for bad in ({"decision":"3"},{"decision":0},{"decision":True},{}):
    assert run("unlearn",bad)[0]==1,bad
assert run("derogation",{"event":E,"rule":"N3.bidi","justification":"j\x1b","lift":False})==(0,{"ok":True,"result":7})
assert calls[-1]==("derogation",E,"N3.bidi","j\\x1b",False),calls[-1]
for bad in ({"event":E,"rule":"N3.bidi","justification":"","lift":"non"},{"event":"zz","rule":"N3.bidi","justification":"","lift":False},{"event":E,"rule":"N3.bidi","lift":False}):
    assert run("derogation",bad)[0]==1,bad
assert run("backup","x"*70000)[0]==1 and run("backup","[1]")[0]==1
count=len(calls)
for op,data in (("moderate",{}),("lift",{"action":"ban","target":"../../etc"}),("history","{")):
    assert run(op,data)[0]==1
assert len(calls)==count
# The interface side refuses anything outside the fixed list before calling sudo.
with patch("subprocess.run") as spawn:
    try: ns["admin_call"]("shell")
    except ValueError: pass
    else: raise AssertionError("opération libre acceptée")
    assert not spawn.called
    spawn.return_value=subprocess.CompletedProcess([],1,"","sudo: a password is required")
    try: ns["admin_call"]("backup")
    except RuntimeError as exc: assert "sudo -v" in str(exc)
    assert spawn.call_args[0][0]==["sudo","-n","--","/usr/local/bin/vercinggtorix","--admin","backup"]
print("Opérations root : liste fixe, paramètres contrôlés par root, refus sans autorisation sudo OK")
