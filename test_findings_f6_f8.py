"""Exploratory findings F6-F8: editor identity failures give their cause, the metadata search without result says so,
the empty quarantine answers every button (pilot, no root, no service)."""

import asyncio, os, sys, tempfile
import vcgtest, vcgfix

sys.argv = ["x"]
m = vcgtest.load()
from textual.widgets import Button, Input, Static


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


def text(screen, ident):
    return str(screen.query_one("#" + ident, Static).render())


failures = []


async def press(p, screen, ident):
    screen.query_one("#" + ident, Button).press()
    await p.pause(0.3)


async def main():
    patchers = vcgfix.apply("empty", m)
    app = T(type("A", (), {})())
    app.index_ready = True
    async with app.run_test(size=(100, 30)) as p:
        await p.pause()
        # F6: no saved identity, empty ncryptsec, wrong passphrase.
        screen = m.BulletinEditor()
        app.push_screen(screen)
        await p.pause(0.3)
        for ident, expected in (
            ("editor-unlock", "Aucune identité éditrice enregistrée"),
            ("editor-load", "Coller un ncryptsec"),
        ):
            await press(p, screen, ident)
            got = text(screen, "editor-status")
            if expected not in got or "Error" in got:
                failures.append(f"F6 {ident} : {got}")
        screen.query_one("#editor-import", Input).value = "ncryptsec1zzz"
        screen.query_one("#editor-pass", Input).value = "x"
        await press(p, screen, "editor-load")
        got = text(screen, "editor-status")
        if "Error" in got or got == "Identité : ":
            failures.append("F6 import invalide : " + got)
        app.pop_screen()
        await p.pause(0.2)
        # F7: results absent.
        screen = m.MetadataSearch("", 2000)
        app.push_screen(screen)
        await p.pause(0.3)
        for ident in ("meta-import", "meta-detail"):
            await press(p, screen, ident)
            if "Aucun résultat" not in text(screen, "meta-status"):
                failures.append("F7 " + ident + " : " + text(screen, "meta-status"))
        app.pop_screen()
        await p.pause(0.2)
        # F8: empty quarantine, editorial and security.
        for editorial in (False, True):
            screen = m.QuarantineScreen(editorial=editorial)
            app.push_screen(screen)
            await p.pause(0.5)
            ids = [
                "q-prev",
                "q-next",
                "q-sort",
                "q-toggle",
                "q-all",
                "q-reintegrate",
                "q-delete",
                "q-ban",
                "q-detail",
            ] + (["q-block", "q-unblock", "q-approve", "q-revoke"] if editorial else ["q-report"])
            for ident in [i for i in ids if screen.query("#" + i)]:
                screen.query_one("#q-status", Static).update("")
                await press(p, screen, ident)
                if not text(screen, "q-status").strip():
                    failures.append(f"F8 {'éditorial' if editorial else 'sécurité'} {ident} : silencieux")
            app.pop_screen()
            await p.pause(0.2)
    vcgfix.stop(patchers)


asyncio.run(main())
assert not failures, failures
print("F6 à F8 : causes exactes, rien de silencieux : ok")
