"""Exploratory findings F1-F5 (uploads journal, unreadable drafts, bulletin without database, missing script, settings
rubric out of range): each case reports the cause instead of a bare exception or silence (pilot, no root, no service)."""

import asyncio, json, os, sqlite3, sys, tempfile
import vcgtest
from pathlib import Path

home = tempfile.mkdtemp()
os.environ["HOME"] = home
sys.argv = ["x"]
m = vcgtest.load()
PUB = "ab" * 32
m.SESSION_IDENTITY["npub"] = PUB
journal = Path(home) / ".config/vercinggtorix/uploads.json"
journal.parent.mkdir(parents=True)
folder = journal.parent / "drafts"
folder.mkdir()
db = Path(home) / "f.db"


class T(m.VercinggtorixApp):
    def action_refresh(self):
        pass

    def check_index(self):
        pass

    def refresh_progress(self):
        pass

    def refresh_login(self):
        pass

    def search_catalog(self, *a, **k):
        pass


def shown(screen, sid):
    return str(vcgtest.shown(screen.query_one(sid)))


def record(n, relays=("wss://r",)):
    ident = f"{n:064x}"
    return ident, {
        "event": {
            "id": ident,
            "pubkey": PUB,
            "created_at": 1700000000 + n,
            "kind": 2003,
            "content": "",
            "tags": [["title", f"Film {n}"], ["x", f"{n:040x}"], ["file", "a.mkv", "100"]],
        },
        "relays": list(relays),
        "withdrawn": False,
    }


failures = []


async def main():
    app = T(type("A", (), {})())
    app.index_ready = True
    async with app.run_test(size=(150, 45)) as p:
        await p.pause()
        # F1: a journal record published nowhere (relays = []) hides every upload.
        with sqlite3.connect(db) as c:
            c.execute("CREATE TABLE torrents(id INTEGER PRIMARY KEY, info_hash TEXT)")
            c.execute(
                "CREATE TABLE torrent_uploads(torrent_id INTEGER, nostr_event_id TEXT, uploader_npub TEXT, relay_url TEXT)"
            )
        m.FACET_DB = db
        good = dict(record(n) for n in (1, 2))
        ident, bad = record(3, relays=())
        journal.write_text(json.dumps({**good, ident: bad}))
        screen = m.MyUploadsScreen()
        app.push_screen(screen)
        await p.pause(0.5)
        if len(screen.items) < 2:
            failures.append(
                "F1 Mes uploads : un enregistrement sans relais cache toutes les annonces : "
                + shown(screen, "#mine-status")
            )
        await p.press("escape")
        await p.pause(0.3)
        # F2: an unreadable draft disappears from the list without a word.
        (folder / "form-a.json").write_text(json.dumps({"event": None, "paths": [], "form": {"title": "Alpha"}}))
        (folder / "form-bad.json").write_text("{ not json")
        screen = m.DraftScreen()
        app.push_screen(screen)
        await p.pause(0.3)
        if "illisible" not in shown(screen, "#draft-status"):
            failures.append(
                "F2 Brouillons : un fichier illisible n'est ni listé ni signalé : " + shown(screen, "#draft-status")
            )
        await p.press("escape")
        await p.pause(0.3)
        # F3: bulletin generation without the catalogue database gives an exception name, not the cause.
        m.FACET_DB = Path(home) / "absent.db"
        screen = m.BulletinScreen()
        app.push_screen(screen)
        await p.pause(0.3)
        app.screen.query_one("#bulletin-generate").press()
        await p.pause(0.5)
        text = shown(screen, "#bulletin-status") if screen.query("#bulletin-status") else ""
        if "OperationalError" in text or not text:
            failures.append(
                "F3 Bulletin : « Génération : OperationalError » (nom d'exception, cause absente) : " + text
            )
        # F4: the system settings without the installed script say so in plain words.
        from unittest.mock import patch

        with patch("subprocess.run", side_effect=FileNotFoundError("x")):
            try:
                m.settings_admin({"name": "retention", "seconds": 10})
            except RuntimeError as exc:
                if "Script d'installation absent" not in str(exc):
                    failures.append("F4 message : " + str(exc))
            else:
                failures.append("F4 Paramètres : aucune erreur sans script")
        # F5: a rubric number out of range does not fail at mount.
        for start in (0, 12, -3):
            screen = m.SettingsScreen(start)
            app.push_screen(screen)
            await p.pause(0.4)
            if app.screen is not screen or not screen.rubrics:
                failures.append(f"F5 Paramètres : start={start} sans effet")
            await p.press("escape")
            await p.pause(0.2)
        app.pop_screen() if len(app.screen_stack) > 1 else None


asyncio.run(main())
assert not failures, failures
print("F1 à F5 : causes exactes, rien de silencieux : ok")
