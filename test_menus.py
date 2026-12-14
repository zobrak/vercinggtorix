"""Menu bar and action registry (0.33): conventions, keys, every entry reaches its screen; pilot, no root, no service."""
import asyncio, importlib.machinery, importlib.util, os, sys, tempfile
import vcgtest
from pathlib import Path
home=tempfile.mkdtemp(); os.environ["HOME"]=home
sys.argv=["x"]
m=vcgtest.load()

# 1. The registry follows the conventions of the specification.
assert m.menu_problems()==[], m.menu_problems()
assert len(m.MENUS)==7
bad=[{"x":1}]
assert m.menu_problems([("Deux mots",  "D", [("a","Aa","", "a")])]), "must refuse a title of two words and a menu of one entry"
# 2. Every action of a menu, key or binding is known to the dispatcher.
src=vcgtest.source()
for title,_l,entries in m.MENUS:
    for e in m.menu_leaves(entries):
        if e: assert f'action == "{e[0]}"' in src or f'"{e[0]}"' in src.split("def run_menu_action")[1], e[0]
for key,action,_ in m.GLOBAL_KEYS:
    assert any(b.key==key for b in m.VercinggtorixApp.BINDINGS), key
# 3. Colour rules: no coloured button other than primary and error.
import re
assert not re.search(r'variant="(warning|success)"',src)

class T(m.VercinggtorixApp):
    def action_refresh(self): pass
    def check_index(self): pass
    def refresh_progress(self): pass
    def refresh_login(self): pass
    def search_catalog(self,*a,**k): pass

async def main():
    app=T(type("A",(),{})()); app.index_ready=True
    async with app.run_test(size=(160,50)) as p:
        await p.pause()
        assert app.theme=="catppuccin-mocha", app.theme
        assert app.screen.query_one("#menubar") is not None
        # F10 opens the first menu in the "bar" state; a title letter opens its menu; an entry letter runs it.
        await p.press("f10"); await p.pause()
        assert isinstance(app.screen,m.MenuPopup) and app.screen.number==0
        await p.press("n"); await p.pause()           # Édition
        assert app.screen.number==1 and app.screen.level=="menu"
        await p.press("right"); await p.pause()       # Affichage
        assert app.screen.number==2
        await p.press("escape"); await p.pause()
        assert not isinstance(app.screen,m.MenuPopup)
        # F6 opens Publication ; the Modération entries open their screens.
        await p.press("f6"); await p.pause()
        assert app.screen.number==3
        await p.press("escape"); await p.pause()
        shown={}
        for action,cls in (("help",m.HelpScreen),("about",m.HelpScreen),("shortcuts",m.HelpScreen),("settings",m.SettingsScreen),("trash",m.MyUploadsScreen),("system",m.RelaysScreen),("tor",m.SettingsScreen),("maintenance",m.MaintenanceScreen)):
            app.run_menu_action(action); await p.pause()
            assert isinstance(app.screen,cls),(action,app.screen)
            shown[action]=app.screen
            await p.press("escape"); await p.pause()
            assert app.screen is app.screen_stack[0],(action,app.screen)
        # F1 is the help, not the search.
        await p.press("f1"); await p.pause()
        assert isinstance(app.screen,m.HelpScreen)
        body="\n".join(app.screen.lines)
        for title,_l,_e in m.MENUS: assert title in body
        await p.press("escape"); await p.pause()
        # Without the publication module, an entry explains itself instead of doing nothing.
        notes=[]
        app.notify=lambda message,**k: notes.append(message)
        app.run_menu_action("file-new"); await p.pause()
        assert app.screen is app.screen_stack[0] and notes and "publication" in notes[-1].lower(), notes
        # No selected torrent: the catalogue entries say so.
        notes.clear()
        app.current_item=lambda: None
        app.run_menu_action("details"); await p.pause()
        assert notes and "sélectionné" in notes[-1], notes
        # A click on a title opens its menu.
        bar=app.screen.query_one("#menubar")
        start,end=bar.spans[3]
        class E: x=start+2
        bar.on_click(E()); await p.pause()
        assert isinstance(app.screen,m.MenuPopup) and app.screen.number==3 and app.screen.level=="menu"
        await p.press("escape"); await p.pause()
        # The maintenance screen keeps only its own actions.
        app.run_menu_action("maintenance"); await p.pause()
        ids={b.id for b in app.screen.query(m.Button)}
        assert ids=={"execute","close"}, ids
asyncio.run(main())
print("menus : ok")

# Health: lines and summary from a report; the menu entry reaches its screen.
rep={"at":1,"verdict":"warn","checks":[{"level":"ok","text":"Service : active"},{"level":"warn","text":"Quarantaine : 3 pour 1000"},{"level":"info","text":"Base"}]}
lines=m.health_lines(rep,now=7200)
assert lines[0].startswith("Verdict : À SURVEILLER") and any(l.startswith("!! ") for l in lines), lines
text,style=m.health_summary(rep); assert "à surveiller" in text and "1 point" in text and style=="yellow",(text,style)
assert "Aucun contrôle" in "\n".join(m.health_lines({})) and m.health_summary({})[1]=="dim"
async def health_screen():
    app=T(type("A",(),{})()); app.index_ready=True
    async with app.run_test(size=(160,50)) as p:
        await p.pause()
        app.run_menu_action("health"); await p.pause()
        assert isinstance(app.screen,m.HelpScreen) and app.screen.title_text=="SANTÉ DU SYSTÈME", app.screen
asyncio.run(health_screen())
print("santé : ok")

# Theme: the contrast measure agrees with the specification, the choice is applied and kept.
from textual.app import App as _A
themes=_A().available_themes
assert m.theme_contrast(themes["catppuccin-mocha"])>=8.0, m.theme_contrast(themes["catppuccin-mocha"])
assert all(m.theme_contrast(t)>1 for t in themes.values())
prefs=Path(home)/"prefs.json"
assert m.load_ui_prefs(prefs)=={}
m.save_ui_prefs({"theme":"nord"},prefs); assert m.load_ui_prefs(prefs)=={"theme":"nord"} and oct(prefs.stat().st_mode)[-3:]=="600"
async def theme_screen():
    m.UI_PREFS=Path(home)/"ui.json"
    app=T(type("A",(),{})()); app.index_ready=True
    async with app.run_test(size=(160,50)) as p:
        await p.pause()
        app.run_menu_action("theme"); await p.pause()
        assert isinstance(app.screen,m.ThemeScreen)
        box=app.screen.query_one("#theme-list")
        names=[o.id for o in box.options]
        assert "nord" in names and "textual-ansi" not in names and len(names)>=10, names
        box.highlighted=names.index("nord")
        await p.press("enter"); await p.pause()
        assert app.theme=="nord", app.theme
        assert m.load_ui_prefs(m.UI_PREFS)=={"theme":"nord"}
        assert any(e and e[0]=="theme" for _t,_l,es in m.MENUS if _t=="Affichage" for e in es)
    # the next start takes the kept theme
    app2=T(type("A",(),{})()); app2.index_ready=True
    async with app2.run_test(size=(160,50)) as p:
        await p.pause()
        assert app2.theme=="nord", app2.theme
asyncio.run(theme_screen())
print("thème : ok")
# the relays are reached by Fichier > Connexion > Relais; no top-level Connexion menu
fichier=[e for t,_l,e in m.MENUS if t=="Fichier"][0]
connexion=[e for e in fichier if e and e[0]=="sub-connection"][0][4]
assert [e[0] for e in connexion][:1]==["system"] and "tor" in [e[0] for e in connexion]
assert not any(t=="Connexion" for t,_l,_e in m.MENUS)
print("menu Fichier > Connexion : ok")
