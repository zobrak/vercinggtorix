import ast
import vcgtest
from pathlib import Path
from types import SimpleNamespace
tree=vcgtest.tree()
ns={"identity_registry":lambda cfg:cfg.get("identities",{})}
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="identity_inventory"],type_ignores=[]),"test","exec"),ns)
f=ns["identity_inventory"]
assert f({}, {}, {})==({},"none")
cfg={"identities":{"Alice":{"npub":"npub1alice"}},"remote_session":{"client":"a","pubkey":"b"}}
rows,sel=f(cfg,{},{"b":"Bob"})
assert sel=="remote-saved" and "Bob" in rows[sel]["label"] and len(rows)==2
rows,sel=f(cfg,{"mode":"1","secret":"x","npub":"npub1alice"},{})
assert sel=="local:0" and rows[sel]["active"] and len(rows)==2
rows,sel=f(cfg,{"mode":"1","secret":"x","npub":"other"},{})
assert sel=="temporary" and len(rows)==3
for client,key in [("a","remote-saved"),("c","remote-temporary")]:
    rows,sel=f(cfg,{"mode":"3","remote":SimpleNamespace(client=client,paired=True),"npub":"b"},{})
    assert sel==key and rows[key]["active"]
print("Inventaire F8 : identités réellement présentes et états OK")
