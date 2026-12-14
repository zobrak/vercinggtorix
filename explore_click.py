"""Exploratory sweep: click outside the dialog of every menu action (corner of the screen), at 100x30 and 80x24; reports
exceptions and the screen stack depth left behind. Usage: python3 explore_click.py"""

import asyncio, os, sys, tempfile
import vcgtest

os.environ["HOME"] = tempfile.mkdtemp()
sys.argv = ["x"]
m = vcgtest.load()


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


actions = [e[0] for _t, _l, es in m.MENUS for e in m.menu_leaves(es) if e and e[0] != "quit"]


async def main():
    for size in ((100, 30), (80, 24)):
        app = T(type("A", (), {})())
        app.index_ready = True
        async with app.run_test(size=size) as p:
            await p.pause()
            for a in actions:
                base = len(app.screen_stack)
                app.run_menu_action(a)
                await p.pause(0.3)
                opened = len(app.screen_stack) - base
                await p.click(offset=(size[0] - 1, size[1] - 1))
                await p.pause(0.2)
                await p.press("escape")
                await p.pause(0.2)
                left = len(app.screen_stack) - base
                if left:
                    print("pile non revenue", a, size, left, flush=True)
                while len(app.screen_stack) > base:
                    app.pop_screen()
                    await p.pause(0.1)
    print("fin")


asyncio.run(main())
