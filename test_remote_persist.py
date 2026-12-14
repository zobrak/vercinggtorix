"""A new NIP-46 connection is kept by default; the setting and an already saved session are respected."""
import ast
import vcgtest
from pathlib import Path
tree=vcgtest.tree()
node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="persist_new_remote")
cfg={}; saved=[]
def save():
    if cfg.get("fail"): raise ValueError("échec")
    saved.append(1)
ns={"REMOTE_EPHEMERAL_CHOICE":False,"publication_settings":lambda:cfg,"save_remote_session":save,"identity_error":str}
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[node],type_ignores=[]),"<test>","exec"),ns)
f=ns["persist_new_remote"]; R=type("R",(),{"persistent":False})
assert f(R())=="" and saved==[1]                          # default: kept
cfg.clear(); cfg["remote_persistent_default"]=False; saved.clear()
assert f(R())=="" and not saved                           # setting off: logout at exit as before
cfg.clear(); cfg["remote_session"]={"client":"x"}
assert f(R())=="" and not saved                           # another session already saved: untouched
cfg.clear(); r=R(); r.persistent=True
assert f(r)=="" and not saved                             # restored session: nothing to do
cfg.clear(); cfg["fail"]=True
assert "non conservée" in f(R())                          # failure is reported, never silent
cfg.clear(); ns["REMOTE_EPHEMERAL_CHOICE"]=True; saved.clear()
assert f(R())=="" and not saved                           # explicit « Session éphémère » : rien d'écrit
ns["REMOTE_EPHEMERAL_CHOICE"]=False
print("OK: connexion NIP-46 — conservée par défaut, réglage et session existante respectés")
