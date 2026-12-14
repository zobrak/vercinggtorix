"""Import: the media described by a .torrent is found next to it; a wrong selection is explained, never silently accepted."""
import ast, os, tempfile
import vcgtest
from pathlib import Path
tree=vcgtest.tree()
names={"media_mismatch","find_media_beside"}
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
assert {n.name for n in nodes}==names
ns={"Path":Path,"clean":lambda x:x,"human_size":lambda n:str(n)+" o"}
ns.setdefault("config",vcgtest.config)
exec(compile(ast.Module(body=nodes,type_ignores=[]),"<test>","exec"),ns)
mismatch,find=ns["media_mismatch"],ns["find_media_beside"]
def event(*files): return {"tags":[["title",files[0][0].split("/")[0]]]+[["file",p,str(n)] for p,n in files]}
with tempfile.TemporaryDirectory() as d:
    d=Path(d)
    (d/"film.mkv").write_bytes(b"x"*10)
    single=event(("film.mkv",10))
    assert find(d/"film.torrent",single)==d/"film.mkv"
    assert mismatch(d/"film.mkv",single) is None
    assert "taille" in mismatch(d/"film.mkv",event(("film.mkv",11)))
    assert find(d/"film.torrent",event(("film.mkv",11))) is None       # same name, other size: not the media
    assert find(d/"film.torrent",event(("autre.mkv",10))) is None      # absent
    (d/"dossier"/"sous").mkdir(parents=True)
    (d/"dossier"/"a.txt").write_bytes(b"1"*3); (d/"dossier"/"sous"/"b.txt").write_bytes(b"2"*5)
    multi=event(("dossier/a.txt",3),("dossier/sous/b.txt",5))
    assert find(d/"x.torrent",multi)==d/"dossier"
    assert mismatch(d/"dossier",event(("dossier/a.txt",3),("dossier/sous/c.txt",5))).startswith("fichier absent")
    assert "dossier" in mismatch(d/"film.mkv",multi)       # a file where a folder is expected
    assert "fichier" in mismatch(d/"dossier",single)       # a folder where a file is expected
    os.symlink(d/"film.mkv",d/"lien.mkv")
    assert mismatch(d/"lien.mkv",single)=="lien symbolique refusé"
    os.symlink(d/"film.mkv",d/"dossier"/"c.txt")
    assert mismatch(d/"dossier",event(("dossier/c.txt",10))).startswith("lien symbolique")
    assert mismatch(d/"dossier",{"tags":[]})=="le torrent ne décrit aucun fichier"
print("OK: import — média retrouvé à côté du .torrent, sélection erronée expliquée")
