"""0.33.5 : quarantaine : tri par gravité, cases à cocher, actions groupées (pilote, sans base ni racine)."""
import asyncio, importlib.machinery, importlib.util, os, sys, tempfile
import vcgtest
from pathlib import Path
os.environ["HOME"]=tempfile.mkdtemp(); sys.argv=["x"]
m=vcgtest.load()
m.sync_security_quarantine=lambda:None
H=lambda c:c*64
q=m.quarantine_db()
rows=[("2026-12-10",H("a"),"À vérifier : mesure de structure","Zeta"),("2026-12-11",H("b"),"Signature invalide","Alpha"),("2026-12-12",H("c"),"Caractère de contrôle interdit","Beta"),("2026-12-09",H("d"),"Unicode invisible à vérifier","Gamma")]
q.executemany("INSERT INTO rejects(day,event_id,reason,title) VALUES(?,?,?,?)",rows)
q.executemany("INSERT INTO quarantine_authors VALUES(?,?)",[(H("c"),H("1")),(H("a"),H("2")),(H("d"),H("3"))]); q.commit(); q.close()
done=[]
m.reintegrate_security=lambda ident,reason:(done.append(("reint",ident)),"ok")[1]
m.moderate_local=lambda ident,author,action,reason="",progress=None:(done.append((action,ident,author)),"ok")[1]
class T(m.VercinggtorixApp):
    def action_refresh(self): pass
    def check_index(self): pass
    def refresh_progress(self): pass
    def refresh_login(self): pass
    def search_catalog(self,*a,**k): pass
async def main():
    app=T(type("A",(),{})()); app.index_ready=True
    async with app.run_test(size=(150,50)) as p:
        await p.pause(); s=m.QuarantineScreen(); app.push_screen(s); await p.pause(); await p.pause()
        order=[r[3] for r in s.records]
        assert order[:2]==["Alpha","Beta"] and order[-1]=="Gamma" or order[-1]=="Zeta", order    # severity first: Élevée before À vérifier
        assert [m.quarantine_severity(r[2])[0] for r in s.records][0]=="Élevée"
        s.action_sort(); await p.pause(); assert [r[0] for r in s.records]==sorted([r[0] for r in s.records],reverse=True)   # by date
        # no row checked: explained, nothing runs
        await p.click("#q-apply"); await p.pause()
        assert "Aucune ligne cochée" in str(vcgtest.shown(s.query_one("#q-status"))) and not done
        # check two rows (space), batch delete after confirmation
        s.query_one("#quarantine-table").focus(); await p.pause()
        await p.press("space"); await p.pause(); s.query_one("#quarantine-table").move_cursor(row=1); await p.press("space"); await p.pause()
        assert len(s.checked)==2, s.checked
        s.query_one("#q-batch").value="q-delete"; await p.click("#q-apply"); await p.pause()
        for _ in range(30):
            if isinstance(app.screen,m.ActionConfirm): break
            await p.pause(0.1)
        assert isinstance(app.screen,m.ActionConfirm) and "2 ligne" in app.screen.message
        await p.click("#yes")
        for _ in range(60):
            if len(done)==2 and not s.busy: break
            await p.pause(0.1)
        assert len(done)==2 and all(d[0]=="delete" for d in done), done
        assert "2 ligne(s) traitée(s)" in str(vcgtest.shown(s.query_one("#q-status")))
        # all checked, ban: lines without a verified author are skipped and said
        done.clear(); s.action_check_all(); await p.pause()
        s.query_one("#q-batch").value="q-ban"; await p.click("#q-apply"); await p.pause()
        for _ in range(30):
            if isinstance(app.screen,m.ActionConfirm): break
            await p.pause(0.1)
        await p.click("#yes")
        for _ in range(60):
            if not s.busy and done: break
            await p.pause(0.1)
        assert all(d[0]=="ban" for d in done) and "ignorée" in str(vcgtest.shown(s.query_one("#q-status"))), (done,vcgtest.shown(s.query_one("#q-status")))
        assert all(not b.disabled for b in s.query("Button"))
asyncio.run(main()); print("OK: quarantaine : tri, cases à cocher, actions groupées")
