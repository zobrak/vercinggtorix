import ast
import vcgtest
from pathlib import Path
tree=vcgtest.tree()
cfg={}
session={}
calls=[]
def restore(*args,**kwargs):
    calls.append("remote")
    session["mode"]="3"
def generate():
    calls.append("ephemeral")
    return {"mode":"1"}
ns=dict(SESSION_IDENTITY=session,publication_settings=lambda:cfg,identity_registry=lambda cfg:None,restore_remote_session=restore,generate_session=generate)
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="initialize_publication_identity"],type_ignores=[]),"test","exec"),ns)
run=ns["initialize_publication_identity"]
cfg.update(remote_session={"transport_key":"test"},default_identity="1")
run(); assert calls==["remote"] and session["mode"]=="3"
session.clear(); calls.clear(); cfg["remote_autostart"]=False
run(); assert calls==["ephemeral"]
session.clear(); calls.clear(); cfg["remote_autostart"]=True
def fail(*args,**kwargs): raise ConnectionError("offline")
ns["restore_remote_session"]=fail
try: run()
except ConnectionError: pass
else: raise AssertionError("failure swallowed")
assert not calls and not session
session["mode"]="1"; run(); assert session["mode"]=="1"
print("Restauration automatique, choix local explicite et absence de repli silencieux : OK")
