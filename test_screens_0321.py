"""Moderation registry and torrent sheet by info hash, driven like a user (Textual pilot)."""
import asyncio, importlib.machinery, importlib.util, os, sqlite3, sys, tempfile
import vcgtest
from pathlib import Path
home=tempfile.mkdtemp(); os.environ["HOME"]=home
sys.argv=["x"]
m=vcgtest.load()
db=Path(home)/"f.db"; m.FACET_DB=db
with sqlite3.connect(db) as c:
    c.execute("CREATE TABLE vcggtx_banned_authors(pubkey TEXT)"); c.execute("CREATE TABLE vcggtx_excluded_events(event_id TEXT,excluded_at INTEGER)")
class T(m.VercinggtorixApp):
    def action_refresh(self): pass
    def check_index(self): pass
    def refresh_progress(self): pass
    def refresh_login(self): pass
    def search_catalog(self,*a,**k): pass
H="0123456789abcdef0123456789abcdef01234567"
async def main():
    app=T(type("A",(),{})()); app.index_ready=True
    async with app.run_test(size=(150,45)) as p:
        await p.pause()
        done=[]
        m.moderate_local=lambda event,author,action,reason="",progress=lambda s:None:(done.append((event,author,action)) or "1 événements exclus.")
        screen=m.ModerationRegistry(); app.push_screen(screen); await p.pause()
        # invalid hash: explained, nothing asked
        screen.query_one("#mod-hash").value="zz"
        await p.click("#mod-hash-ban"); await p.pause()
        assert "invalide" in str(vcgtest.shown(screen.query_one("#mod-status"))) and not done
        # no row selected: explained, button not greyed
        await p.click("#mod-lift"); await p.pause()
        assert "Aucune mesure" in str(vcgtest.shown(screen.query_one("#mod-status")))
        assert all(not b.disabled for b in screen.query("Button"))
        # valid hash: confirmation, then the exclusion
        screen.query_one("#mod-hash").value=H.upper()
        for attempt in range(5):     # a click can be lost while the field is still being updated
            await p.click("#mod-hash-ban"); await p.pause()
            for _ in range(20):
                if isinstance(app.screen,m.ActionConfirm): break
                await p.pause(0.1)
            if isinstance(app.screen,m.ActionConfirm): break
        assert isinstance(app.screen,m.ActionConfirm); await p.click("#yes"); await p.pause()
        assert done==[(H,"","hash")],done
        # torrent sheet
        sheet=m.TorrentDetails({"name":"X","info_hash":H,"_uploads":[],"size":1}); app.push_screen(sheet); await p.pause()
        assert not sheet.query_one("#detail-ban").disabled
        await p.click("#detail-ban"); await p.pause()
        
        for _ in range(150):
            if isinstance(app.screen,m.ActionConfirm): break
            await p.pause(0.1)
        assert isinstance(app.screen,m.ActionConfirm); await p.click("#yes"); await p.pause()
        assert done[-1]==(H,"","hash") and len(done)==2
asyncio.run(main()); print("OK: registre de modération et fiche torrent — exclusion par infohash")
