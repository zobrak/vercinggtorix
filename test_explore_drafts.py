"""Exploratory tests of the drafts and of their bin (Textual pilot): a draft that cannot be read, a draft whose .torrent is
gone, a batch ticked, a resume on two levels (list, then the publication screen), confirmations, an injected error.
Nothing is greyed; every refusal is explained in the status line."""
import asyncio, json, os, sys, tempfile
import vcgtest
from pathlib import Path
home = tempfile.mkdtemp(); os.environ["HOME"] = home
sys.argv = ["x"]
m = vcgtest.load()
folder = Path(home) / ".config/vercinggtorix/drafts"
folder.mkdir(parents=True)

def form_draft(name, title):
    path = folder / name
    path.write_text(json.dumps({"event": None, "paths": [], "form": {"title": title}}))
    return path

class T(m.VercinggtorixApp):
    def action_refresh(self): pass
    def check_index(self): pass
    def refresh_progress(self): pass
    def refresh_login(self): pass
    def search_catalog(self, *a, **k): pass

def status(screen):
    return str(vcgtest.shown(screen.query_one("#draft-status")))

async def click(p, bid, wait=0.3):
    await p.click("#" + bid); await p.pause(wait)

async def main():
    app = T(type("A", (), {})()); app.index_ready = True
    async with app.run_test(size=(150, 45)) as p:
        await p.pause()
        # 1. no draft at all: the folder does not exist yet in a new account
        fresh = folder
        screen = m.DraftScreen(); app.push_screen(screen); await p.pause(0.3)
        assert status(screen) == "Aucun brouillon." and all(not b.disabled for b in screen.query("Button"))
        for bid in ("draft-open", "draft-trash"):
            screen.query_one("#draft-status").update("")
            await click(p, bid)
            assert "Aucun brouillon sélectionné" in status(screen), (bid, status(screen))
        await p.press("escape"); await p.pause(0.3)
        # 2. three drafts, one unreadable, one resting on a .torrent that is gone
        a, b = form_draft("form-a.json", "Alpha"), form_draft("form-b.json", "Beta")
        (folder / "form-bad.json").write_text("{ not json")
        gone = folder / ("c" * 40 + ".json")
        gone.write_text(json.dumps({"event": {"kind": 2003, "tags": [["title", "Gamma"], ["x", "c" * 40]]},
                                    "paths": [str(Path(home) / "missing.torrent"), str(Path(home))], "form": {}}))
        screen = m.DraftScreen(); app.push_screen(screen); await p.pause(0.3)
        titles = sorted(i["title"] for i in screen.items)
        assert titles == ["Alpha", "Beta", "Gamma"], titles
        # resume the one whose .torrent is gone: the cause is shown, the screen stays
        await click(p, "tick-none")
        gamma = next(i for i, item in enumerate(screen.items) if item["title"] == "Gamma")
        screen.query_one("#draft-table").move_cursor(row=gamma); await p.pause(0.2)
        await click(p, "draft-open")
        assert isinstance(app.screen, m.DraftScreen) and status(screen), status(screen)
        # resume a batch: explained, no screen opened
        await click(p, "tick-all"); screen.query_one("#draft-status").update("")
        await click(p, "draft-open")
        assert isinstance(app.screen, m.DraftScreen) and "un seul brouillon" in status(screen), status(screen)
        # a form draft resumes in the publication screen (second level), Escape comes back to the list
        await click(p, "tick-none")
        alpha = next(i for i, item in enumerate(screen.items) if item["title"] == "Alpha")
        screen.query_one("#draft-table").move_cursor(row=alpha); await p.pause(0.2)
        await click(p, "draft-open", 0.6)
        assert isinstance(app.screen, m.PublicationScreen), type(app.screen).__name__
        await p.press("escape"); await p.pause(0.4)
        if isinstance(app.screen, m.PublicationScreen):      # the close button of the screen, if Escape is not bound
            await click(p, "pub-close", 0.4)
        assert isinstance(app.screen, m.DraftScreen), type(app.screen).__name__
        # the bin: two ticked drafts are moved, the list shrinks, the bin shows them
        await click(p, "tick-all"); await click(p, "draft-trash")
        assert "corbeille" in status(screen).lower() or not screen.items, status(screen)
        assert (folder / "corbeille" / "form-a.json").exists() and (folder / "corbeille" / "form-b.json").exists()
        await click(p, "draft-switch")
        assert screen.trash and len(screen.items) >= 2
        # restore one while a newer draft of the same name exists: the newer wins, the old one stays in the bin
        (folder / "form-a.json").write_text(json.dumps({"event": None, "paths": [], "form": {"title": "Alpha 2"}}))
        await click(p, "tick-none")
        a_row = next(i for i, item in enumerate(screen.items) if item["path"].endswith("form-a.json"))
        screen.query_one("#draft-table").move_cursor(row=a_row); await p.pause(0.2)
        await click(p, "draft-restore")
        assert (folder / "corbeille" / "form-a.json").exists() and json.loads((folder / "form-a.json").read_text())["form"]["title"] == "Alpha 2", status(screen)
        # purge: Escape on the confirmation keeps everything, Yes erases
        await click(p, "tick-all"); await click(p, "draft-purge", 0.5)
        assert isinstance(app.screen, m.ActionConfirm)
        await p.press("escape"); await p.pause(0.4)
        assert isinstance(app.screen, m.DraftScreen) and (folder / "corbeille" / "form-a.json").exists()
        # injected error: the move to the bin fails, the cause is shown and nothing crashes
        await click(p, "draft-switch")
        original = m.trash_drafts
        def failing(paths): raise OSError("Disque plein")
        m.trash_drafts = failing
        try:
            await click(p, "tick-all"); await click(p, "draft-trash")
            assert "Mise à la corbeille impossible : Disque plein" in status(screen), status(screen)
        finally:
            m.trash_drafts = original
        # empty bin confirmed: the bin is empty afterwards
        await click(p, "draft-switch"); await click(p, "draft-empty", 0.5)
        assert isinstance(app.screen, m.ActionConfirm); await click(p, "yes", 0.5)
        assert not list((folder / "corbeille").glob("*.json")), "bin not emptied"

asyncio.run(main())
print("Brouillons (exploration) : OK")
