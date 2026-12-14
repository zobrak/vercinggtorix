"""0.33.5 : context menu, Settings screen, relays moved to Outils (pilot, no root, no service)."""
import asyncio, importlib.machinery, importlib.util, os, sys, tempfile
import vcgtest
from pathlib import Path
os.environ["HOME"]=tempfile.mkdtemp(); sys.argv=["x"]
m=vcgtest.load()
assert m.context_problems()==[], m.context_problems()
assert any(b.key=="shift+f10" for b in m.VercinggtorixApp.BINDINGS)
src=vcgtest.source()
maint=src.split("class MaintenanceScreen")[1].split("\nclass ")[0]
assert "relay-detail" not in maint and "Relais Nostr" not in maint, "relay table must have left Maintenance"
class T(m.VercinggtorixApp):
    def action_refresh(self): pass
    def check_index(self): pass
    def refresh_progress(self): pass
    def refresh_login(self): pass
    def search_catalog(self,*a,**k): pass
    def current_or_say(self): return {"name":"Essai"}
async def main():
    app=T(type("A",(),{})()); app.index_ready=True
    async with app.run_test(size=(160,50)) as p:
        await p.pause()
        await p.press("shift+f10"); await p.pause()
        assert isinstance(app.screen,m.ContextMenu), app.screen
        await p.press("escape"); await p.pause()
        assert not isinstance(app.screen,m.ContextMenu)
        await p.press("shift+f10"); await p.pause()
        await p.press("f"); await p.pause()           # Fiche torrent
        assert not isinstance(app.screen,m.ContextMenu)
        while app.screen is not app.screen_stack[0]:
            await p.press("escape"); await p.pause()
        from textual import events
        table=app.screen.query_one("#results")
        await p._post_mouse_events([events.MouseDown],widget="#results",offset=(5,1),button=3); await p.pause()
        assert isinstance(app.screen,m.ContextMenu), "right click must open the context menu"
        await p.press("escape"); await p.pause()
        app.run_menu_action("settings"); await p.pause()
        assert isinstance(app.screen,m.SettingsScreen)
        assert app.screen.query_one("#settings-list").option_count==9, app.screen.query_one("#settings-list").option_count
        assert len(list(app.screen.query("#settings-form *")))>0
        await p.press("escape"); await p.pause()
        app.run_menu_action("system"); await p.pause()
        assert isinstance(app.screen,m.RelaysScreen)
        assert app.screen.query_one("#relays-live") is not None
        await p.press("escape"); await p.pause()
asyncio.run(main()); print("ok")

# Closing a menu: Escape, F10, a click outside, a click on its own title; a click on another title switches.
async def closing():
    from textual import events
    app=T(type("A",(),{})()); app.index_ready=True
    async with app.run_test(size=(120,40)) as p:
        await p.pause()
        async def opened():
            app.open_menu(1,"menu"); await p.pause()
            assert isinstance(app.screen,m.MenuPopup)
        await opened(); await p.press("escape"); await p.pause(); assert not isinstance(app.screen,m.MenuPopup)
        await opened(); await p.press("f10"); await p.pause(); assert not isinstance(app.screen,m.MenuPopup), "F10 closes"
        await opened(); await p.click(offset=(100,30)); await p.pause(); assert not isinstance(app.screen,m.MenuPopup), "outside click closes"
        title_x=sum(len(t)+2 for t,_l,_e in m.MENUS[:1])+2   # the title of the open menu (Édition)
        await opened(); await p.click(offset=(title_x,1)); await p.pause(); assert not isinstance(app.screen,m.MenuPopup), "own title closes"
        await opened(); await p.click(offset=(2,1)); await p.pause()
        assert isinstance(app.screen,m.MenuPopup) and app.screen.number==0, "another title switches"
        await p.press("escape"); await p.pause()
        # an entry run closes the menu
        await opened(); await p.press("c"); await p.pause(); assert not isinstance(app.screen,m.MenuPopup)
asyncio.run(closing()); print("menus fermeture : ok")

# Submenus (Publication > Mes torrents / Agrégateur): → or Entrée opens, ← or Échap leaves, a letter runs.
async def submenus():
    app=T(type("A",(),{})()); app.index_ready=True
    async with app.run_test(size=(120,40)) as p:
        await p.pause()
        n=next(i for i,(t,_l,_e) in enumerate(m.MENUS) if t=="Publication")
        app.open_menu(n,"menu"); await p.pause()
        pop=app.screen; assert isinstance(pop,m.MenuPopup) and not pop.in_sub
        await p.press("right"); await p.pause()
        assert pop.in_sub and pop.sub[0]=="sub-mine" and pop.query_one("#sub-frame").display
        await p.press("left"); await p.pause(); assert not pop.in_sub and not pop.query_one("#sub-frame").display
        await p.press("a"); await p.pause(); assert pop.in_sub and pop.sub[0]=="sub-aggregator"
        await p.press("escape"); await p.pause()
        assert isinstance(app.screen,m.MenuPopup) and not pop.in_sub, "Échap leaves the submenu first"
        await p.press("m"); await p.pause(); assert pop.in_sub
        await p.press("c"); await p.pause()            # Corbeille
        assert not isinstance(app.screen,m.MenuPopup)
        await p.pause(); await p.pause()
asyncio.run(submenus()); print("sous-menus : ok")
