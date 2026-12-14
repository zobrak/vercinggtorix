"""Importing a .torrent: each wrong selection gets its own message; a binary is refused without a crash."""
import ast, os, tempfile
import vcgtest
from pathlib import Path
tree=vcgtest.tree()
names={"import_torrent","torrent_file_check","parse_torrent","torrent_info_bytes"}
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
assert {n.name for n in nodes}==names
ns={"Path":Path,"clean":lambda s:s,"human_size":lambda n:f"{n} o","publication_urls":lambda v,s:[v]}
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=nodes,type_ignores=[]),"<test>","exec"),ns)
def refused(path):
    try: ns["import_torrent"](path)
    except ValueError as error: return str(error)
    raise AssertionError("accepté : "+str(path))
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    assert "dossier" in refused(d)
    (d/"a.bin").write_bytes(b"\x7fELF"+os.urandom(4096)); assert "extension" in refused(d/"a.bin")
    (d/"elf.torrent").write_bytes(b"\x7fELF"+os.urandom(4096)); assert "contenu non reconnu" in refused(d/"elf.torrent")
    for junk in (b"d"+os.urandom(4096), b"d4:infoi1ee", b"d"+b"l"*5000, b"d999999999999:x", b"di"+b"9"*5000+b"e", b"d4:info"):
        (d/"junk.torrent").write_bytes(junk); assert "torrent" in refused(d/"junk.torrent").lower() or "bencode" in refused(d/"junk.torrent").lower(), refused(d/"junk.torrent")
    with (d/"big.torrent").open("wb") as f: f.truncate(33*1024*1024)
    assert "trop volumineux" in refused(d/"big.torrent") and "pas été lu" in refused(d/"big.torrent")
    good=b"d8:announce20:http://t.example/ann4:infod6:lengthi5e4:name1:a12:piece lengthi16384e6:pieces20:"+b"x"*20+b"ee"
    (d/"ok.torrent").write_bytes(good)
    ev,trackers=ns["import_torrent"](d/"ok.torrent")
    assert ev["tags"][0]==["title","a"] and trackers==["http://t.example/ann"]
print("OK: import .torrent — dossier, extension, binaire, contenu invalide, taille : message exact, aucun plantage")
