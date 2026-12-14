import ast, os, re, json, tempfile
import vcgtest
from pathlib import Path
from unittest.mock import patch
tree=vcgtest.tree()
names={"bencode","import_torrent","torrent_file_check","parse_torrent","torrent_info_bytes","publication_urls","draft_path","save_draft","read_draft","save_form_draft"}
ns=dict(Path=Path,os=os,re=re,json=json)
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names],type_ignores=[]),"test","exec"),ns)
with tempfile.TemporaryDirectory() as d, patch.object(Path,"home",return_value=Path(d)):
    p=Path(d)/"file.torrent"
    info={"name":"example","length":1,"piece length":16384,"pieces":b"a"*20}
    p.write_bytes(ns["bencode"]({"info":info,"comment":"description","announce":"udp://example.test:80"}))
    ev,trackers=ns["import_torrent"](p)
    assert ev["content"]=="description" and trackers==["udp://example.test:80"]
    ev["content"]="edited"
    draft=ns["save_draft"](ev,[str(p),""],{"title":"edited"})
    assert draft.stat().st_mode & 0o777 == 0o600
    assert ns["read_draft"](draft)["event"]==ev
    info["private"]=1
    p.write_bytes(ns["bencode"]({"info":info}))
    try: ns["read_draft"](draft)
    except ValueError: pass
    else: raise AssertionError("private torrent accepted")
print("Import et reprise de brouillon : OK")
with tempfile.TemporaryDirectory() as d, patch.object(Path,"home",return_value=Path(d)):
    p=ns["save_form_draft"]({"title":"before hashing"})
    assert ns["read_draft"](p)["event"] is None
    assert ns["read_draft"](p)["form"]["title"]=="before hashing"
    assert p.stat().st_mode & 0o777==0o600
    assert ns["save_form_draft"]({"title":"updated"},p)==p
