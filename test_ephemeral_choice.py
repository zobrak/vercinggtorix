"""The « Session éphémère » choice of the command line must reach the core (it was set in another module's global)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from unittest import mock

from vercinggtorix_cli import identity_cli
from vercinggtorix_core import identity


def run(mode: str) -> list:
    seen = []

    def fake_connect(uri, notify=None):
        seen.append(identity.REMOTE_EPHEMERAL_CHOICE)

    with (
        mock.patch("builtins.input", return_value=mode),
        mock.patch("getpass.getpass", return_value="bunker://x"),
        mock.patch.object(identity_cli, "publication_settings", lambda: {}),
        mock.patch.object(identity_cli, "connect_remote", fake_connect),
        mock.patch.object(identity_cli, "SESSION_IDENTITY", {"npub": "npub1x"}),
        mock.patch.object(identity_cli, "save_remote_session", lambda: None),
        mock.patch.object(identity_cli, "clear_session", lambda: None),
    ):
        identity_cli.configure_remote_login("5")
    return seen


assert run("1") == [True], "ephemeral choice not seen by the core"
assert identity.REMOTE_EPHEMERAL_CHOICE is False, "choice not reset"
assert run("2") == [False]
print("OK: le choix de session éphémère atteint le cœur")
