"""My uploads: an announcement whose deletion was requested goes to the bin, not the main list."""
import ast, json, os, re, tempfile
import vcgtest
from pathlib import Path
tree=vcgtest.tree()
names={"trash_journal","remember_trash","split_uploads","trash_label","write_private_json","restore_upload","purge_trash","upload_journal"}
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
assert {n.name for n in nodes}==names
with tempfile.TemporaryDirectory() as home:
    os.environ["HOME"]=home
    ns={"json":json,"os":os,"re":re,"Path":Path}
    ns.setdefault("config",vcgtest.config)
    exec(compile(ast.Module(body=nodes,type_ignores=[]),"<test>","exec"),ns)
    a,b,c="a"*64,"b"*64,"c"*64
    assert ns["trash_journal"]()=={}
    ns["remember_trash"](a,[],"Retrait")                 # no relay accepted: nothing recorded
    assert ns["trash_journal"]()=={}
    ns["remember_trash"](a,["wss://r1"],"Retrait")
    ns["remember_trash"](a,["wss://r1","wss://r2"],"Retrait")
    ns["remember_trash"]("../x",["wss://r1"],"Retrait")  # not an event id
    trash=ns["trash_journal"]()
    assert list(trash)==[a] and trash[a]["relays"]==["wss://r1","wss://r2"] and trash[a]["reason"]=="Retrait"
    assert oct(Path(home,".config/vercinggtorix").stat().st_mode)[-3:]=="700"
    results={a:{"name":"A","last_publication":"2026-12-01"},b:{"name":"B","last_publication":"2026-12-03"},c:{"name":"C","last_publication":"2026-12-02"}}
    journal={c:{"withdrawn":True}}
    assert [d["name"] for d in ns["split_uploads"](dict(results),journal,trash,False)]==["B"]
    binned=ns["split_uploads"](dict(results),journal,trash,True)
    assert [d["name"] for d in binned]==["C","A"]
    assert ns["trash_label"](binned[1]["_trash"]).endswith("· 2 relais") and ns["trash_label"]({})=="oui"
    # Classic bin: restore goes back to My uploads (no publication), purge is definitive and never comes back.
    path=Path(home,".config/vercinggtorix/uploads.json")
    path.write_text(json.dumps({a:{"event":{"id":a},"withdrawn":True},c:{"withdrawn":True}}))
    ns["restore_upload"](a)
    assert a not in ns["trash_journal"]()
    journal=ns["upload_journal"]()
    assert journal[a]["withdrawn"] is False and journal[a]["restored"] is True
    back=ns["split_uploads"](dict(results),journal,ns["trash_journal"](),False)
    assert sorted(d["name"] for d in back)==["A","B"] and [d["_restored"] for d in back if d["name"]=="A"]==[True]
    try: ns["restore_upload"]("../x"); raise SystemExit("identifiant invalide accepté")
    except ValueError: pass
    ns["remember_trash"](b,["wss://r1"],"Retrait")
    ns["purge_trash"]([b])
    assert b not in ns["upload_journal"]()
    gone=ns["split_uploads"](dict(results),ns["upload_journal"](),ns["trash_journal"](),True)
    assert b not in [d["name"] for d in gone] and "B" not in [d["name"] for d in ns["split_uploads"](dict(results),ns["upload_journal"](),ns["trash_journal"](),False)]
    assert ns["trash_journal"]()[b]["purged"] is True
print("OK: corbeille des uploads — retraits séparés, restauration, suppression définitive")
