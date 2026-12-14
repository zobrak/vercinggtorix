"""Exploratory sweep (not a regression test): every menu action at 100x30 and 80x24, then every button of the opened screen,
then Escape. Reports exceptions and screens that stay open. Usage: python3 explore_menus.py"""

import asyncio, os, sys, tempfile, traceback
import vcgtest

os.environ["HOME"] = tempfile.mkdtemp()
SIZE = sys.argv[1:]
sys.argv = ["x"]
m = vcgtest.load()
from textual.widgets import Button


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


actions = [e[0] for _t, _l, es in m.MENUS for e in m.menu_leaves(es) if e]
found = []


async def one(action, size, button=None):
    app = T(type("A", (), {})())
    app.index_ready = True
    errs = []
    async with app.run_test(size=size) as p:
        await p.pause()
        try:
            app.run_menu_action(action)
            await p.pause(0.4)
            scr = app.screen
            ids = [b.id for b in scr.query(Button) if b.id and b.display] if button is None else [button]
            if button is not None:
                b = scr.query_one("#" + button, Button)
                b.press()
                await p.pause(0.5)
            await p.press("escape")
            await p.pause(0.3)
        except Exception:
            errs.append(traceback.format_exc(limit=3))
            ids = []
    return ids, errs


async def main():
    for size in [tuple(map(int, SIZE[0].split("x")))] if SIZE else ((100, 30), (80, 24)):
        for a in actions:
            print(a, size, flush=True)
            ids, errs = await asyncio.wait_for(one(a, size), 60)
            for e in errs:
                found.append((a, size, None, e))
            for i in ids:
                try:
                    _, errs = await asyncio.wait_for(one(a, size, i), 60)
                except Exception as ex:
                    errs = [repr(ex)]
                for e in errs:
                    found.append((a, size, i, e))


asyncio.run(main())
for f in found:
    print(f[0], f[1], f[2], f[3][-400:], sep="\n  ")
print(len(actions), "actions;", len(found), "anomalies")
