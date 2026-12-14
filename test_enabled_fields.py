"""« On ne grise pas » : the ncryptsec field and the passphrase field are enabled from the start; used too early, they say why
(pilot, no root, no service)."""

import asyncio, os, sys, tempfile
import vcgtest

os.environ["HOME"] = tempfile.mkdtemp()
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


def text(widget):
    return str(widget.render())


async def main():
    app = T(type("A", (), {})())
    app.index_ready = True
    async with app.run_test(size=(100, 30)) as p:
        await p.pause()
        # ncryptsec field
        screen = m.PublicationIdentityBackup("1" * 64, "npub1x", "")
        app.push_screen(screen)
        await p.pause(0.3)
        field = screen.query_one("#backup-export", Input)
        assert not field.disabled
        field.value = "abc"
        await p.pause(0.2)
        assert field.value == "" and "phrase secrète" in text(screen.query_one("#backup-status", Static)), text(
            screen.query_one("#backup-status", Static)
        )
        screen.query_one("#backup-copy", Button).press()
        await p.pause(0.2)
        assert "Rien à copier" in text(screen.query_one("#backup-status", Static))
        app.pop_screen()
        await p.pause(0.2)
        # passphrase field
        screen = m.IdentityScreen()
        app.push_screen(screen)
        await p.pause(0.3)
        pw = screen.query_one("#identity-password", Input)
        assert not pw.disabled
        pw.value = "secret"
        screen.query_one("#identity-new", Button).press()
        await p.pause(0.3)
        assert app.screen is screen and "identité locale" in text(screen.query_one("#identity-status", Static)), text(
            screen.query_one("#identity-status", Static)
        )


asyncio.run(main())
print("champs actifs, messages exacts : ok")
