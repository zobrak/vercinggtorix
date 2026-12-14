import ast, hashlib, tempfile
import vcgtest
from pathlib import Path
tree=vcgtest.tree()
names={"bencode","torrent_info_bytes","seed_validation"}
ns={"Path":Path}
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names],type_ignores=[]),"test","exec"),ns)
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp); media=root/"media"; media.mkdir()
    (media/"a").write_bytes(b"abc"); (media/"b").write_bytes(b"def")
    info={"name":"media","files":[{"length":3,"path":["a"]},{"length":3,"path":["b"]}],"piece length":4,"pieces":hashlib.sha1(b"abcd").digest()+hashlib.sha1(b"ef").digest()}
    torrent=root/"a.torrent"; torrent.write_bytes(ns["bencode"]({"info":info}))
    digest=hashlib.sha1(ns["bencode"](info)).hexdigest()
    assert ns["seed_validation"](torrent,root,digest)[1]==tmp
    (media/"b").write_bytes(b"xyz")
    try: ns["seed_validation"](torrent,root,digest)
    except ValueError: pass
    else: raise AssertionError("Corruption non détectée")
print("Mise en partage : empreintes multi-fichiers et corruption vérifiées")
