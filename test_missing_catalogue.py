"""Catalogue database missing (fresh home): the quarantine, the moderation registry and the bulletin open with an explicit
message instead of an internal error; Escape closes the bulletin screen. Textual pilot; no root, no service."""
import asyncio, os, sys, tempfile
from pathlib import Path
import vcgtest
home = tempfile.mkdtemp(); os.environ["HOME"] = home
sys.argv = ["x"]
m = vcgtest.load()
m.FACET_DB = str(Path(home) / "absent" / "f.db")

class T(m.VercinggtorixApp):
    def action_refresh(self): pass
    def check_index(self): pass
    def refresh_progress(self): pass
    def refresh_login(self): pass
    def search_catalog(self, *a, **k): pass

def text_of(screen, selector):
    return str(vcgtest.shown(screen.query_one(selector)))

async def main():
    app = T(type("A", (), {})()); app.index_ready = True
    async with app.run_test(size=(160, 50)) as pilot:
        for editorial in (False, True):
            app.push_screen(m.QuarantineScreen(editorial=editorial)); await pilot.pause(0.5)
            screen = app.screen
            assert isinstance(screen, m.QuarantineScreen), "quarantine screen did not open"
            if not editorial:
                assert "impossible" in text_of(screen, "#q-status"), text_of(screen, "#q-status")
            await pilot.press("escape"); await pilot.pause(0.2)
            assert not isinstance(app.screen, m.QuarantineScreen)
        app.push_screen(m.ModerationRegistry()); await pilot.pause(0.5)
        assert isinstance(app.screen, m.ModerationRegistry)
        assert "impossible" in text_of(app.screen, "#mod-status"), text_of(app.screen, "#mod-status")
        await pilot.press("escape"); await pilot.pause(0.2)
        app.push_screen(m.BulletinScreen()); await pilot.pause(0.5)
        assert isinstance(app.screen, m.BulletinScreen)
        await pilot.press("escape"); await pilot.pause(0.3)
        assert not isinstance(app.screen, m.BulletinScreen), "Escape did not close the bulletin screen"
asyncio.run(main())
print("OK: catalogue absent, messages explicites, Échap ferme le bulletin")
