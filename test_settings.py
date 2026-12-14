"""0.33.5 : Paramètres (9 rubriques) : écran piloté, validation de l'opération root `settings`."""
import asyncio, importlib.machinery, importlib.util, os, sys, tempfile, subprocess
import vcgtest
from pathlib import Path
os.environ["HOME"]=tempfile.mkdtemp(); sys.argv=["x"]
m=vcgtest.load()
# --- root operation: validation, then fixed command line
calls=[]
class Done: returncode=0; stdout="ok"; stderr=""
real=subprocess.run
m.subprocess.run=lambda args,**k:(calls.append(args),Done())[1]
assert m.settings_admin({"name":"tor","endpoint":"192.0.2.10:9050"})=="ok" and calls[-1][-2:]==["tor","192.0.2.10:9050"]
for bad in ({"name":"tor","endpoint":"off"},{"name":"tor","endpoint":"10.0.0.1:99999"},{"name":"tor","endpoint":"a.b:9050"},{"name":"tor","endpoint":"1.2.3.4:9050","extra":1},
            {"name":"api","port":80,"regenerate":False},{"name":"api","port":9999,"regenerate":False,"host":"0.0.0.0"},{"name":"keep","count":True},
            {"name":"schedule","frequency":"daily; rm -rf /","dir":"/x","compact":"yes"},{"name":"schedule","frequency":"daily","dir":"../x","compact":"yes"},{"name":"user"},{"name":"sudoers"}):
    n=len(calls)
    try: m.settings_admin(bad)
    except ValueError: pass
    else: raise AssertionError(f"accepted: {bad}")
    assert len(calls)==n, f"command run for {bad}"
assert m.settings_admin({"name":"api","port":9999,"regenerate":True})=="ok" and calls[-1][-4:]==["api","127.0.0.1","9999","yes"]
assert "settings" in m.ADMIN_OPERATIONS
m.subprocess.run=real
# --- screen
sent=[]
m.settings_root=lambda payload:(sent.append(payload),"Enregistré.")[1]
class T(m.VercinggtorixApp):
    def action_refresh(self): pass
    def check_index(self): pass
    def refresh_progress(self): pass
    def refresh_login(self): pass
    def search_catalog(self,*a,**k): pass
async def main():
    app=T(type("A",(),{})()); app.index_ready=True
    async with app.run_test(size=(130,40)) as p:
        await p.pause(); app.run_menu_action("settings"); await p.pause(); await p.pause()
        s=app.screen; assert isinstance(s,m.SettingsScreen) and len(s.rubrics)==9
        for n in range(1,10):
            await s.show(n); await p.pause()
            assert s.query_one("#settings-form").children, n
            for rubric_action in s.current["actions"]:
                assert s.query_one("#act-"+rubric_action[0]) is not None
        # rubrique 4: an invalid Tor address is explained, nothing is sent, no button greyed
        await s.show(4); await p.pause()
        s.query_one("#f-tor").value="n'importe quoi"
        await p.click("#act-apply-tor")
        for _ in range(30):
            if not s.busy: break
            await p.pause(0.1)
        assert sent and sent[-1]=={"name":"tor","endpoint":"n'importe quoi"}  # the client sends it; the root operation refuses (tested above)
        # rubrique 2: trackers saved locally
        await s.show(2); await p.pause()
        s.query_one("#f-trackers").value="udp://tracker.example:1337 http://t.example/announce"
        await p.click("#act-save-trackers")
        for _ in range(30):
            if not s.busy: break
            await p.pause(0.1)
        assert "2 tracker" in str(vcgtest.shown(s.query_one("#settings-status"))), vcgtest.shown(s.query_one("#settings-status"))
        # rubrique 9: nothing editable
        await s.show(9); await p.pause()
        assert not list(s.query("#settings-form Input")) and not list(s.query("#settings-form Select"))
        assert all(not b.disabled for b in s.query("Button"))
asyncio.run(main()); print("OK: paramètres : 9 rubriques, opération root validée, rien d'élargissant")
