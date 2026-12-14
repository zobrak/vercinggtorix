"""Buttons that did nothing visible: Rien and Actualiser (quarantine), Cocher la ligne on an empty list, Actualiser (relays)
now answer (pilot; vcgfix fixtures: empty state)."""

import asyncio, sys
import vcgtest, vcgfix

sys.argv = ["x"]
m = vcgtest.load()
from textual.widgets import Button, Static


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


failures = []


def text(screen, ident):
    return str(screen.query_one("#" + ident, Static).content)


async def main():
    patchers = vcgfix.apply("empty", m)
    app = T(type("A", (), {})())
    app.index_ready = True
    async with app.run_test(size=(100, 30)) as p:
        await p.pause()
        screen = m.QuarantineScreen()
        app.push_screen(screen)
        await p.pause(0.5)
        for ident, expected in (("q-none", "Aucune ligne n’était cochée"), ("q-refresh", "Actualisé")):
            screen.query_one("#q-status", Static).update("")
            screen.query_one("#" + ident, Button).press()
            await p.pause(0.4)
            if expected not in text(screen, "q-status"):
                failures.append((ident, text(screen, "q-status")))
        app.pop_screen()
        await p.pause(0.2)
        screen = m.ModerationRegistry()
        app.push_screen(screen)
        await p.pause(0.5)
        screen.query_one("#tick-toggle", Button).press()
        await p.pause(0.4)
        if "rien à cocher" not in str(screen.query_one("#" + screen.tick_status_id, Static).content):
            failures.append(("tick-toggle vide",))
    vcgfix.stop(patchers)


asyncio.run(main())
assert not failures, failures
print("boutons silencieux corrigés : ok")
