"""0.33.5 : dialogs and facets usable at 100x30 and 80x24 (pilot, no root, no service): every button in view, uniform in its row,
not cut; Escape closes the dialogs with a cancel button; key footer on dialogs with bindings; facets without scrolling."""
import ast, asyncio, inspect, os, sys, tempfile
import vcgtest
os.environ["HOME"] = tempfile.mkdtemp(); sys.argv = ["x"]
m = vcgtest.load()
from textual.containers import ScrollableContainer
from textual.screen import ModalScreen
from textual.widgets import Button, Footer
class T(m.VercinggtorixApp):
    def action_refresh(self): pass
    def check_index(self): pass
    def refresh_progress(self): pass
    def refresh_login(self): pass
    def search_catalog(self, *a, **k): pass
names = [n.name for n in ast.parse(vcgtest.DISPLAY.read_text()).body if isinstance(n, ast.ClassDef)]
dialogs = [getattr(m, n) for n in names if inspect.isclass(getattr(m, n)) and issubclass(getattr(m, n), ModalScreen)
           and n not in ("MenuPopup", "ContextMenu", "CancelOnEscape")]
problems = []
async def audit(cls, size):
    app = T(type("A", (), {})()); app.index_ready = True
    async with app.run_test(size=size) as p:
        await p.pause()
        try: screen = cls()
        except TypeError: return 0
        app.push_screen(screen); await p.pause(0.4)
        rows = {}
        for b in screen.query(Button):
            if not b.display: continue
            if any(isinstance(a, ScrollableContainer) and a.max_scroll_y > 0 for a in b.ancestors if a is not screen): continue
            r, s = b.region, screen.region
            if not (r.height > 0 and r.y + r.height <= s.height and r.x + r.width <= s.width): problems.append((cls.__name__, size, b.id, "hors écran"))
            if len(str(b.label)) + 2 > r.width: problems.append((cls.__name__, size, b.id, "libellé coupé"))
            rows.setdefault((id(b.parent), r.y), []).append(r.width)
        for ws in rows.values():
            if max(ws) - min(ws) > 2: problems.append((cls.__name__, size, ws, "largeurs inégales"))
        if getattr(cls, "cancel_id", ""):
            await p.press("escape"); await p.pause(0.3)
            if app.screen is screen: problems.append((cls.__name__, "Échap ne ferme pas"))
        elif any(b.show for b in cls.BINDINGS) and not screen.query(Footer): problems.append((cls.__name__, "pied de touches absent"))
        return 1
async def facets():
    app = T(type("A", (), {})()); app.index_ready = True
    async with app.run_test(size=(100, 30)) as p:
        await p.pause(0.5)
        panel = app.screen.query_one("#categories")
        assert panel.max_scroll_y == 0, "les facettes défilent à 100×30"
        for sel in panel.query("Select"):
            assert sel.region.height == 1 and sel.region.y + 1 <= panel.region.y + panel.region.height, sel.id
async def main():
    count = 0
    for size in ((100, 30), (80, 24)):
        for cls in dialogs: count += await asyncio.wait_for(audit(cls, size), 60)
    assert count > 30, count
    await facets()
asyncio.run(main())
assert not problems, problems
print("fenêtres à 100×30 et 80×24, facettes à 100×30 : ok")
