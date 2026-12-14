import ast
import vcgtest
from pathlib import Path
from types import SimpleNamespace
tree=vcgtest.tree()
cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="PublicationScreen")
methods=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in ("publication_complete","retry_worker")]
for n in methods:n.decorator_list=[]
calls=[]; saved=[]
ns={"sanction_reason":lambda e:"","save_pending_publication":lambda *args:None,"relay_accepts":lambda ev,r:calls.append((ev,r)) or r=="b","remember_upload":lambda ev,rs,*paths:saved.append((ev,list(rs),paths))}
ns.setdefault("config",vcgtest.config)
from vercinggtorix_core import publication_service as service
service.sanction_reason=ns["sanction_reason"]; service.save_pending_publication=ns["save_pending_publication"]; service.relay_accepts=ns["relay_accepts"]; service.remember_upload=ns["remember_upload"]
ns["RetryState"]=service.RetryState; ns["retry_unconfirmed"]=service.retry_unconfirmed
exec(compile(ast.Module(body=methods,type_ignores=[]),"test","exec"),ns)
obj=SimpleNamespace(query_one=lambda *args:SimpleNamespace(display=False),created_paths=("torrent","source"),finished=lambda m:None,report=lambda m:None,app=SimpleNamespace(call_from_thread=lambda f,*args:f(*args)))
ev={"id":"original","sig":"original-signature"}
ns["publication_complete"](obj,ev,["a","b","c"],["a"])
assert obj.retry_relays==["b","c"]
ns["retry_worker"](obj)
assert calls==[(ev,"b"),(ev,"c")]
assert obj.retry_relays==["c"] and saved==[(ev,["a","b"],("torrent","source"))]
print("Republication : mêmes événement et signature, relais non confirmés uniquement")
