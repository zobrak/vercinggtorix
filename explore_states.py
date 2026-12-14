"""Exploratory sweep over states: for each state (empty, full, absent, down), size and action of a zone, opens the screen, ticks
lines or not, presses every button, then every button of the screen that opened (two levels), and reports exceptions.
Usage: python3 explore_states.py STATE LxH [action ...]   (default actions: the zone of the interface thread)"""

import asyncio, os, sys, tempfile, traceback
import vcgtest, vcgfix

STATE, SIZE, ACTIONS = sys.argv[1], tuple(map(int, sys.argv[2].split("x"))), sys.argv[3:]
sys.argv = ["x"]
m = vcgtest.load()
from textual.widgets import Button, DataTable, Label, Static

ZONE = [
    "details",
    "film",
    "copy",
    "search",
    "reset-filters",
    "refresh",
    "sort",
    "page-size",
    "quarantine",
    "registry",
    "refusals",
    "oversize",
    "system",
    "relays-history",
    "tor",
    "i2p",
    "health",
    "maintenance",
    "export",
]


class T(m.VercinggtorixApp):
    def action_refresh(self):
        pass

    def check_index(self):
        pass

    def refresh_progress(self):
        pass

    def refresh_login(self):
        pass


def snapshot(app):
    """What a person sees on the screen on top: texts, table cells, labels, depth of the stack."""
    parts = [len(app.screen_stack), id(app.screen), len(app._notifications)]
    for w in app.screen.query("Static, Label, Input, Select, Checkbox, Button"):
        text = str(getattr(w, "content", "")) if isinstance(w, (Static, Label)) else ""
        parts.append((w.id, text, str(getattr(w, "value", "")), str(getattr(w, "label", "")), w.display))
    for t in app.screen.query(DataTable):
        parts.append(
            (
                t.id,
                t.row_count,
                tuple(str(c) for row in t.ordered_rows[:60] for c in t.get_row_at(t.get_row_index(row.key))),
            )
        )
    return parts


def buttons(app):
    """Buttons of the screen on top; on the main screen only a sample of the pagination."""
    ids = [b.id for b in app.screen.query(Button) if b.id and b.display]
    if len(app.screen_stack) == 1:
        ids = [i for i in ids if not i.startswith("page-") or i in ("page-0", "page-1")]
    return ids


class Session:
    """One application reused for many visits: restarted after an exception."""

    def __init__(self):
        self.app = self.pilot = self.ctx = self.patchers = None
        self.silent = []

    async def start(self):
        """Starts a fresh application in the state under test."""
        self.patchers = vcgfix.apply(STATE, m)
        self.app = T(type("A", (), {})())
        self.app.index_ready = True
        self.ctx = self.app.run_test(size=SIZE)
        self.pilot = await self.ctx.__aenter__()
        await self.pilot.pause(0.3)
        self.app.signature = None
        self.app.action_search()
        await self.pilot.pause(0.8)

    async def stop(self):
        """Stops the application; returns the exception text it recorded, if any."""
        error = ""
        try:
            await self.ctx.__aexit__(None, None, None)
        except Exception:
            error = traceback.format_exc(limit=4)[-600:]
        vcgfix.stop(self.patchers)
        return error

    async def visit(self, action, ticked, path):
        """Replays ``path`` and returns (buttons of the screen on top, error text)."""
        if self.app is None:
            await self.start()
        app, p, ids = self.app, self.pilot, []
        base = len(app.screen_stack)
        try:
            app.run_menu_action(action)
            await p.pause(0.3)
            if ticked:
                for table in app.screen.query(DataTable):
                    table.focus()
                    await p.press("space", "down", "space")
                    await p.pause(0.1)
                    break
            for ident in path:
                before = snapshot(app)
                app.screen.query_one("#" + ident, Button).press()
                await p.pause(0.4)
                if app._exception:
                    break
                if ident == path[-1] and snapshot(app) == before:
                    self.silent.append((action, ticked, list(path)))
            if len(path) < 2 and not app._exception and (not path or len(app.screen_stack) > base + 1):
                ids = buttons(app)
            for _ in range(5):
                if len(app.screen_stack) > base:
                    await p.press("escape")
                    await p.pause(0.1)
            while len(app.screen_stack) > base:
                app.pop_screen()
                await p.pause(0.05)
        except Exception:
            error = traceback.format_exc(limit=4)[-600:]
            await self.stop()
            self.app = None
            return ids, error
        if app._exception:
            error = await self.stop()
            self.app = None
            return ids, error or "exception de l'application"
        return ids, ""


async def go(box, found, action, ticked, path):
    """One visit with a time limit: a hang is an anomaly, and the application is restarted."""
    if os.environ.get("EXPLORE_TRACE"):
        print("visite", action, ticked, path, flush=True)
    try:
        return await asyncio.wait_for(box.visit(action, ticked, path), 40)
    except asyncio.TimeoutError:
        found.append((action, ticked, path, "blocage de plus de 40 s"))
        print("BLOCAGE", action, ticked, path, flush=True)
        box.app = None
        return [], "blocage"


async def main():
    found, count, box = [], 0, Session()
    for action in ACTIONS or ZONE:
        for ticked in (False, True):
            ids, err = await go(box, found, action, ticked, [])
            count += 1
            if err and err != "blocage":
                found.append((action, ticked, [], err))
                print("ANOMALIE", action, ticked, err, flush=True)
            for first in ids:
                sub, err = await go(box, found, action, ticked, [first])
                count += 1
                if err and err != "blocage":
                    found.append((action, ticked, [first], err))
                    print("ANOMALIE", action, ticked, [first], err, flush=True)
                for second in sub:
                    _, err = await go(box, found, action, ticked, [first, second])
                    count += 1
                    if err and err != "blocage":
                        found.append((action, ticked, [first, second], err))
                        print("ANOMALIE", action, ticked, [first, second], err, flush=True)
        print("fait", action, len(found), count, flush=True)
    if box.app is not None:
        await box.stop()
    for a, t, pth in sorted({(a, t, tuple(pth)) for a, t, pth in box.silent}):
        print("SILENCE", a, "cochées" if t else "", list(pth))
    for f in found:
        print("ANOMALIE", f[0], "cochées" if f[1] else "", f[2], "\n", f[3])
    print(STATE, SIZE, count, "visites,", len(found), "anomalies")


asyncio.run(main())
