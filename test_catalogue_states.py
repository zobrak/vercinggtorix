"""Catalogue screen in the four synthetic states (full, empty, no database, service down): search, pagination and filters
answer, and the ticks of the list work (pilot; vcgfix fixtures)."""

import asyncio, sys
import vcgtest, vcgfix

sys.argv = ["x"]
m = vcgtest.load()
from textual.widgets import Button, DataTable, Static


class T(m.VercinggtorixApp):
    def action_refresh(self):
        pass

    def check_index(self):
        pass

    def refresh_progress(self):
        pass

    def refresh_login(self):
        pass


failures = []


async def run(state, size):
    patchers = vcgfix.apply(state, m)
    app = T(type("A", (), {})())
    app.index_ready = True
    try:
        async with app.run_test(size=size) as p:
            await p.pause(0.5)
            app.signature = None
            app.action_search()
            await p.pause(1.0)
            table = app.screen.query_one("#results", DataTable)
            status = str(app.screen.query_one("#status", Static).content) if app.screen.query("#status") else ""
            if state in ("full", "down") and table.row_count == 0:
                failures.append((state, size, "liste vide malgré la base"))
            if state == "empty" and table.row_count:
                failures.append((state, size, "lignes sur base vide"))
            if (
                state == "absent"
                and "ouvrir" not in status
                and "unable" not in status
                and "lecture" not in status.lower()
                and "impossible" not in status.lower()
            ):
                failures.append((state, size, "base absente sans message : " + status))
            if table.row_count:
                table.focus()
                await p.press("space")
                await p.pause(0.2)
                if str(table.get_cell_at(m.Coordinate(0, 0))) != "☑":
                    failures.append((state, size, "case non cochée"))
            # pager: the first page has nothing before it, the last nothing after it; a button always answers
            for ident in ("first", "prev", "last", "next"):
                before = len(app._notifications)
                page = app.page
                app.screen.query_one("#" + ident, Button).press()
                await p.pause(0.6)
                if len(app._notifications) == before and app.page == page:
                    failures.append((state, size, "pager muet", ident))
            for key in ("f6", "f5", "escape"):
                await p.press(key)
                await p.pause(0.2)
    finally:
        vcgfix.stop(patchers)


async def main():
    for state in vcgfix.STATES:
        for size in ((100, 30), (80, 24)):
            await run(state, size)


asyncio.run(main())
assert not failures, failures
print("catalogue dans les 4 états : ok")
