import ast,re,json
import vcgtest
from pathlib import Path
tree=vcgtest.tree()
names={"deletion_event","replacement_event","torrent_info_bytes","bencode","category_references","family_of"}
ns={"re":re,"json":json,"FAMILIES":{4000:("Logiciels",{})}}
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names],type_ignores=[]),"test","exec"),ns)
old="a"*64
assert ns["deletion_event"](old)["tags"]==[["e",old],["k","2003"]]
tags=[["title","old"],["x","b"*40],["i","newznab:4010"],["file","a","10"],["tracker","https://example.test/announce"]]
event=ns["replacement_event"]({"tags":json.dumps(tags)},"new","description",4000)
assert ["i","newznab:4000"] in event["tags"] and ["i","newznab:4010"] not in event["tags"]
assert ["x","b"*40] in event["tags"] and ["file","a","10"] in event["tags"]
info={"name":"test","length":1,"pieces":b"a"*20,"piece length":16384}
data=ns["bencode"]({"announce":"https://example.test","info":info})
assert ns["torrent_info_bytes"](data)==ns["bencode"](info)
print("Fiche : remplacement, tags NIP-09 et vérification infohash fonctionnels")
