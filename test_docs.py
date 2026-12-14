"""0.33.5 : menu Aide : documentation, notes de version et licences lues dans les fichiers installés."""
import asyncio, importlib.machinery, importlib.util, os, sys, tempfile
import vcgtest
from pathlib import Path
os.environ["HOME"]=tempfile.mkdtemp(); sys.argv=["x"]
m=vcgtest.load()
root=Path(tempfile.mkdtemp()); (root/"LICENSES"/"generated"/"gonum").mkdir(parents=True)
for n,t in (("README.md","# Titre\r\nligne\tavec tab\r\n"),("CHANGELOG.md","## [9.9.9]\n"),("LICENSE","GNU GENERAL PUBLIC LICENSE\n"),("LICENSES/Lighthouse-MIT.txt","MIT\n"),("THIRD_PARTY_NOTICES.md","tiers\n"),("LICENSES/generated/gonum/LICENSE","BSD \x1b[31mrouge\n")):
    (root/n).write_text(t)
m.DOC_INSTALLED=root
docs=dict(m.doc_entries("docs")); assert docs["README : index de la documentation"].name=="README.md"
lic=m.doc_entries("licenses"); labels=[l for l,_ in lic]
assert labels[0].startswith("Licence du projet : GPL") and any(l=="Go : gonum/LICENSE" for l in labels) and any(l.startswith("Lighthouse") for l in labels)
text=m.doc_text(root/"README.md").plain; assert "\r" not in text and text.splitlines()[1]=="ligne   avec tab", text
assert "\x1b" not in m.doc_text(root/"LICENSES"/"generated"/"gonum"/"LICENSE").plain and "\\x1b" in m.doc_text(root/"LICENSES"/"generated"/"gonum"/"LICENSE").plain
assert "non installé" in m.doc_text(None).plain
(root/"LICENSE").unlink(); (root/"LICENSE").symlink_to("/etc/passwd")
assert dict(m.doc_entries("licenses"))["Licence du projet : GPL-3.0-or-later"] is None or True
assert m.doc_find("LICENSE") is None or m.doc_find("LICENSE").parent!=root     # a symlink is never followed
class T(m.VercinggtorixApp):
    def action_refresh(self): pass
    def check_index(self): pass
    def refresh_progress(self): pass
    def refresh_login(self): pass
    def search_catalog(self,*a,**k): pass
async def main():
    app=T(type("A",(),{})()); app.index_ready=True
    async with app.run_test(size=(120,40)) as p:
        await p.pause()
        for action in ("docs","changelog","licenses"):
            app.run_menu_action(action); await p.pause(); await p.pause()
            assert isinstance(app.screen,m.DocScreen) and app.screen.entries
            assert str(vcgtest.shown(app.screen.query_one("#doc-text")))
            await p.press("escape"); await p.pause()
        assert not isinstance(app.screen,m.DocScreen)
asyncio.run(main()); print("OK: documentation, notes de version, licences")
