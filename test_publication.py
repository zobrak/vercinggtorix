import ast, hashlib, pathlib, tempfile, os
import vcgtest
from pathlib import Path
tree = vcgtest.tree()
ns = {"Path": Path, "os": os}
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("bencode", "make_torrent", "torrent_directory", "default_torrent_output")], type_ignores=[]), "<test>", "exec"), ns)
assert ns["bencode"]({"z": 2, "a": "x"}) == b"d1:a1:x1:zi2ee"
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    src = root / "media"
    src.mkdir()
    (src / "a").write_bytes(b"a" * 200000)
    (src / "b").write_bytes(b"b" * 100000)
    out = root / "test.torrent"
    ev = ns["make_torrent"](src, out, ["udp://example.org:80"], "Example", "Description", ["imdb:123"], ["movie"])
    payload = b"a"*200000+b"b"*100000
    pieces = hashlib.sha1(payload[:262144]).digest()+hashlib.sha1(payload[262144:]).digest()
    info = {"name":"media","piece length":262144,"pieces":pieces,"files":[{"length":200000,"path":["a"]},{"length":100000,"path":["b"]}]}
    assert ["x", hashlib.sha1(ns["bencode"](info)).hexdigest()] in ev["tags"]
    assert ev["kind"] == 2003
    assert pieces in out.read_bytes()
    assert ["file","media/a","200000"] in ev["tags"]
    try:
        ns["make_torrent"](src, out, [], "x", "", [], [])
    except ValueError:
        pass
    else:
        raise AssertionError("overwrite")
    dest=root/"new"/"torrents"
    default=ns["default_torrent_output"](src,{"torrent_directory":str(dest)})
    assert default==str(dest/"media.torrent")
    from unittest.mock import patch
    with patch.dict(ns,{"torrent_directory":lambda cfg:Path("~/torrents").expanduser().absolute()}):
        assert ns["default_torrent_output"](src,{})==str(src/"media.torrent")
    with patch.dict(ns,{"torrent_directory":lambda cfg:dest}):
        assert ns["default_torrent_output"](src,{})==str(dest/"media.torrent")
    default=ns["default_torrent_output"](src/"a",{"torrent_directory":str(dest)})
    assert default==str(dest/"a.torrent")
    ns["make_torrent"](src,default,[],"x","",[],[])
    assert Path(default).is_file()
    nested=src/"sub"/"test.torrent"
    ev=ns["make_torrent"](src,nested,[],"x","",[],[])
    assert nested.is_file()
    assert not any(t[0]=="file" and t[1].endswith("test.torrent") for t in ev["tags"])
    nested.unlink()
    ev = ns["make_torrent"](src, root/"nfo.torrent", [], "x", "desc", [], [], True)
    assert any(t[:2] == ["file","media/media.nfo"] for t in ev["tags"])
print("Tests publication : OK")
with tempfile.TemporaryDirectory() as d:
    src=Path(d)/"media";src.mkdir();(src/"test").write_bytes(b"abc")
    nfo=src/"media.nfo";nfo.write_text("original")
    out=src/"media.torrent"
    ns["make_torrent"](src,out,[],"test","desc",[],[],True)
    assert nfo.read_text()=="original"
    ev=ns["make_torrent"](src,out,[],"test","desc",[],[],overwrite=True,exclude_nfo=True)
    assert not any(t[0]=="file" and t[1].endswith((".torrent",".nfo")) for t in ev["tags"])
    assert nfo.read_text()=="original"
