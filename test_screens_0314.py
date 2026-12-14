"""Real screens, driven like a user (Textual pilot): Enter in the search bar, the bin, the import designation."""
import asyncio, importlib.machinery, importlib.util, os, sys, tempfile, json
import vcgtest
from pathlib import Path
home=tempfile.mkdtemp(); os.environ["HOME"]=home
sys.argv=["x"]
m=vcgtest.load()
calls=[]
class T(m.VercinggtorixApp):
    def action_refresh(self): pass
    def check_index(self): pass
    def refresh_progress(self): pass
    def refresh_login(self): pass
    def search_catalog(self,*a,**k): calls.append(a[0])
def ev_id(c): return c*64
async def main():
    app=T(type("A",(),{})()); app.index_ready=True
    async with app.run_test(size=(150,45)) as p:
        await p.pause()
        # 1. Enter launches the search, again even when nothing changed
        await p.press("a","b","c","enter"); await p.pause()
        assert calls[-1]=="abc",calls
        n=len(calls)
        await p.press("enter"); await p.pause()
        assert len(calls)==n+1 and calls[-1]=="abc","Entrée doit relancer la recherche"
        assert "Recherche" in str(vcgtest.shown(app.screen.query_one("#status")))
        # 2. The bin
        state={"trash":[{"name":"Vieux","size":5,"last_publication":"2026-12-01","_uploads":[{"event_id":ev_id("a")}],"_trash":{"at":1,"relays":["wss://r"]}}]}
        m.my_uploads=lambda trash=False: list(state["trash"]) if trash else [{"name":"Actif","size":1,"last_publication":"2026-12-02","_uploads":[{"event_id":ev_id("b")}],"_restored":False}]
        done=[]
        m.restore_upload=lambda i: (done.append(("restore",i)),state["trash"].clear())
        m.purge_trash=lambda ids: (done.append(("purge",list(ids))),state["trash"].clear())
        screen=m.MyUploadsScreen(); app.push_screen(screen); await p.pause()
        assert not screen.query_one("#mine-restore").display and screen.query_one("#mine-manage").display
        await p.click("#mine-trash"); await p.pause()
        assert screen.trash and screen.query_one("#mine-restore").display and screen.query_one("#mine-empty").display and not screen.query_one("#mine-manage").display
        assert all(not b.disabled for b in screen.query("Button")),"aucun bouton grisé"
        await p.click("#mine-purge"); await p.pause()
        assert isinstance(app.screen,m.ActionConfirm); await p.click("#no"); await p.pause()
        assert not done
        await p.click("#mine-restore"); await p.pause()
        assert done==[("restore",ev_id("a"))],done
        assert "Restaurée" in str(vcgtest.shown(screen.query_one("#mine-status")))
        state["trash"].append({"name":"Vieux","size":5,"last_publication":"x","_uploads":[{"event_id":ev_id("a")}],"_trash":{}}); screen.reload(); await p.pause()
        await p.click("#mine-empty"); await p.pause(); await p.click("#yes"); await p.pause()
        assert done[-1]==("purge",[ev_id("a")]),done
        await p.click("#mine-empty"); await p.pause()
        assert "déjà vide" in str(vcgtest.shown(screen.query_one("#mine-status")))
asyncio.run(main())
print("OK: écrans pilotés — Entrée relance la recherche, corbeille classique sans bouton grisé")

# 3. Import: media found beside the .torrent, designation never cancels the announcement
import hashlib
def benc(x):
    if isinstance(x,int): return b"i%de"%x
    if isinstance(x,bytes): return b"%d:%s"%(len(x),x)
    if isinstance(x,str): return benc(x.encode())
    if isinstance(x,list): return b"l"+b"".join(benc(i) for i in x)+b"e"
    return b"d"+b"".join(benc(k)+benc(v) for k,v in sorted(x.items()))+b"e"
work=Path(tempfile.mkdtemp())
data=b"z"*40000
(work/"film.mkv").write_bytes(data)
pieces=b"".join(hashlib.sha1(data[i:i+16384]).digest() for i in range(0,len(data),16384))
(work/"film.torrent").write_bytes(benc({"announce":"udp://tracker.example:1337/announce","info":{"name":"film.mkv","length":len(data),"piece length":16384,"pieces":pieces}}))
(work/"ailleurs").mkdir(); (work/"ailleurs"/"film.mkv").write_bytes(b"y"*5)
class P(T): pass
async def main2():
    app=P(type("A",(),{})()); app.index_ready=True
    async with app.run_test(size=(170,50)) as p:
        await p.pause()
        screen=m.PublicationScreen(import_mode=True); app.push_screen(screen); await p.pause()
        screen.query_one("#pub-source").value=str(work/"film.torrent"); await p.pause()
        await p.click("#pub-create"); await p.pause(); await p.pause()
        assert screen.event is not None, vcgtest.shown(screen.query_one("#pub-status"))
        assert screen.created_paths[1]==str(work/"film.mkv"),screen.created_paths
        assert "Source à partager : "+str(work/"film.mkv") in screen.query_one("#pub-report").text
        title=screen.query_one("#pub-title").value
        screen.query_one("#pub-description").load_text("ma description")
        # a wrong media is explained and changes nothing
        screen.designate_media(work/"ailleurs"/"film.mkv")
        assert "Ce n’est pas le média" in str(vcgtest.shown(screen.query_one("#pub-status")))
        assert screen.created_paths[1]==str(work/"film.mkv") and screen.event is not None
        # the right media, elsewhere: designated, announcement and fields kept
        other=Path(tempfile.mkdtemp())/"film.mkv"; other.write_bytes(data)
        before=json.dumps(screen.event,sort_keys=True)
        screen.designate_media(other)
        assert screen.created_paths[1]==str(other) and screen.event is not None
        assert screen.query_one("#pub-title").value==title and screen.query_one("#pub-description").text=="ma description"
        assert "Média désigné" in str(vcgtest.shown(screen.query_one("#pub-status")))
asyncio.run(main2())
print("OK: import — média trouvé seul, désignation sans perte de l'annonce ni des champs")

# 4. Provisional identity: leaving the application offers the backup first
async def main3():
    app=T(type("A",(),{})()); app.index_ready=True
    async with app.run_test(size=(150,45)) as p:
        await p.pause()
        m.SESSION_IDENTITY.clear(); m.SESSION_IDENTITY.update({"mode":"1","secret":"1"*64,"npub":"npub1"+"q"*58,"label":"éphémère"})
        await app.action_quit(); await p.pause(); await p.pause()
        assert isinstance(app.screen,m.PublicationIdentityBackup),app.screen
        assert all(not b.disabled for b in app.screen.query("Button"))
        m.SESSION_IDENTITY.clear()
asyncio.run(main3())
print("OK: identité provisoire — avertissement et sauvegarde proposés à la fermeture")
