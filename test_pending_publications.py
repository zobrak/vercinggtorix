import ast, json, os, re, tempfile
import vcgtest
from pathlib import Path
from unittest.mock import patch
tree=vcgtest.tree()
names={"pending_publications","save_pending_publication"}
ns=dict(sanction_reason=lambda e:'',sanctioned=bool,Path=Path,os=os,json=json,re=re)
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names],type_ignores=[]),"test","exec"),ns)
with tempfile.TemporaryDirectory() as d,patch.object(Path,"home",return_value=Path(d)):
    ev={"id":"a"*64,"sig":"b"*128,"tags":[["title","test"]]}
    ns["save_pending_publication"](ev,["a","b"],["a"],["torrent","source"])
    records=ns["pending_publications"]()
    assert records==[dict(event=ev,relays=["a","b"],accepted=["a"],paths=["torrent","source"])]
    path=next(Path(d).rglob("*.json"))
    assert path.stat().st_mode & 0o777==0o600
    ns["save_pending_publication"](ev,["a","b"],["a","b"],["torrent","source"])
    assert ns["pending_publications"]()==[]
print("Reprise persistante : événement exact, relais confirmés, permissions et suppression après succès OK")
