"""Exploratory tests of « Mes uploads » and its bin, driven like a user (Textual pilot): database absent, journal
unreadable, batches ticked, an action on several rows, the bin and the confirmation on two levels. Every button
stays enabled and every refusal is explained in the status line."""
import asyncio, json, os, sqlite3, sys, tempfile
import vcgtest
from pathlib import Path
home = tempfile.mkdtemp(); os.environ["HOME"] = home
sys.argv = ["x"]
m = vcgtest.load()
PUB = "ab" * 32
journal = Path(home) / ".config/vercinggtorix/uploads.json"
journal.parent.mkdir(parents=True)
db = Path(home) / "f.db"
m.SESSION_IDENTITY["npub"] = PUB

def record(n, withdrawn=False):
    ident = f"{n:064x}"
    return ident, {"event": {"id": ident, "pubkey": PUB, "created_at": 1700000000 + n, "kind": 2003,
                              "content": "", "tags": [["title", f"Film {n}"], ["x", f"{n:040x}"], ["file", "a.mkv", "100"], ["tracker", "udp://t.example:80"]]},
                   "relays": ["wss://relay.example"], "withdrawn": withdrawn}

class T(m.VercinggtorixApp):
    def action_refresh(self): pass
    def check_index(self): pass
    def refresh_progress(self): pass
    def refresh_login(self): pass
    def search_catalog(self, *a, **k): pass

def status(screen):
    return str(vcgtest.shown(screen.query_one("#mine-status")))

async def settle(p, screen=None, kind=None):
    for _ in range(30):
        await p.pause(0.1)
        if kind is None or isinstance(p.app.screen, kind): return

async def main():
    app = T(type("A", (), {})()); app.index_ready = True
    copied = []
    app.send_clipboard = lambda text: copied.append(text) or True
    async with app.run_test(size=(150, 45)) as p:
        await p.pause()
        # 1. database absent: the screen opens, explains, and every button answers.
        m.FACET_DB = Path(home) / "absent.db"
        screen = m.MyUploadsScreen(); app.push_screen(screen); await settle(p)
        assert status(screen).startswith("Lecture impossible"), status(screen)
        assert all(not b.disabled for b in screen.query("Button"))
        for bid in ("mine-details", "mine-copy", "mine-manage"):
            screen.query_one("#mine-status").update("")
            await p.click("#" + bid); await p.pause(0.2)
            assert "Aucune ligne" in status(screen), (bid, status(screen))
        await p.press("escape"); await settle(p)
        # 2. database present, journal with three uploads and one withdrawn.
        with sqlite3.connect(db) as c:
            c.execute("CREATE TABLE torrents(id INTEGER PRIMARY KEY, info_hash TEXT)")
            c.execute("CREATE TABLE torrent_uploads(torrent_id INTEGER, nostr_event_id TEXT, uploader_npub TEXT, relay_url TEXT)")
        m.FACET_DB = db
        records = dict(record(n, withdrawn=(n == 4)) for n in (1, 2, 3, 4))
        journal.write_text(json.dumps(records))
        screen = m.MyUploadsScreen(); app.push_screen(screen); await settle(p)
        assert len(screen.items) == 3 and status(screen).startswith("3 annonces"), status(screen)
        # an action with nothing ticked says so
        await p.click("#mine-copy"); await p.pause(0.2)
        assert "Aucune ligne" in status(screen) or copied, status(screen)
        # tick everything: an action on one announcement only is explained, nothing is done
        await p.click("#tick-all"); await p.pause(0.3)
        for bid in ("mine-details", "mine-manage"):
            screen.query_one("#mine-status").update("")
            await p.click("#" + bid); await p.pause(0.3)
            assert isinstance(app.screen, m.MyUploadsScreen), (bid, "opened a screen on a batch")
            assert "une seule annonce" in status(screen), (bid, status(screen))
        # the magnets of the batch are copied, one per line
        await p.click("#mine-copy"); await p.pause(0.3)
        assert copied and len(copied[-1].splitlines()) == 3 and "copiés" in status(screen), status(screen)
        # 3. the bin: nothing in it, the buttons of the view explain
        await p.click("#mine-trash"); await p.pause(0.3)
        assert screen.trash and len(screen.items) == 1
        # purge: confirmation on a second level, Escape cancels, nothing is erased
        await p.click("#tick-all"); await p.pause(0.2)
        await p.click("#mine-purge"); await settle(p, kind=m.ActionConfirm)
        assert isinstance(app.screen, m.ActionConfirm)
        await p.press("escape"); await settle(p, kind=m.MyUploadsScreen)
        assert isinstance(app.screen, m.MyUploadsScreen) and json.loads(journal.read_text()).keys() == records.keys()
        # restore: the announcement goes back to the list, to republish, with the explanation
        await p.click("#mine-restore"); await p.pause(0.3)
        assert "Restaurée" in status(screen) and len(screen.items) == 0, status(screen)
        # empty bin: explained, no confirmation
        screen.query_one("#mine-status").update("")
        await p.click("#mine-empty"); await p.pause(0.2)
        assert "déjà vide" in status(screen) and isinstance(app.screen, m.MyUploadsScreen)
        # 4. journal unreadable: explained, the screen stays open and usable
        journal.write_text("{ not json")
        await p.click("#mine-refresh"); await p.pause(0.3)
        assert status(screen).startswith("Lecture impossible"), status(screen)
        await p.click("#mine-trash"); await p.pause(0.3)
        assert isinstance(app.screen, m.MyUploadsScreen) and status(screen).startswith("Lecture impossible")
        # 5. write error injected (a read-only journal cannot be simulated as root): restoring is refused with the cause
        journal.write_text(json.dumps(records)); await p.click("#mine-refresh"); await p.pause(0.3)
        await p.click("#mine-trash"); await p.pause(0.3)
        original = m.restore_upload
        def failing(event_id): raise OSError("Système de fichiers en lecture seule")
        m.restore_upload = failing
        try:
            await p.click("#tick-all"); await p.pause(0.2)
            await p.click("#mine-restore"); await p.pause(0.3)
            assert isinstance(app.screen, m.MyUploadsScreen) and "Restauration impossible : Système de fichiers en lecture seule" in status(screen), status(screen)
        finally:
            m.restore_upload = original

asyncio.run(main())
print("Mes uploads (exploration) : OK")
