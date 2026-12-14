# SPDX-License-Identifier: GPL-3.0-or-later
"""Terminal implementation: OSC 52 clipboard (works through SSH), notices instead of a browser."""

from __future__ import annotations

import base64
import os
import sys
from pathlib import Path

from vercinggtorix_core.announce import magnet_ok

from .base import CopyResult, Notifier

TTY = "/dev/tty"


def osc52(text: str) -> bytes:
    """OSC 52 sequence that asks the terminal to put `text` on its clipboard."""
    return b"\x1b]52;c;" + base64.b64encode(text.encode("utf-8")) + b"\x07"


class TerminalPlatform:
    """Platform of a terminal session. `notifier(message, style)` shows messages; default: standard error."""

    def __init__(self, notifier: Notifier | None = None, tty: str = TTY) -> None:
        self._notifier = notifier
        self._tty = tty

    def copy(self, text: str) -> CopyResult:
        """Copies through OSC 52. A magnet that does not pass `magnet_ok` is refused, nothing is written."""
        if str(text)[:7].lower() == "magnet:" and not magnet_ok(text):
            return CopyResult(False, "Lien magnet non conforme : rien n'a été copié.")
        try:
            with open(self._tty, "wb", buffering=0) as terminal:
                terminal.write(osc52(text))
        except OSError as exc:
            return CopyResult(False, f"Copie impossible : {exc}")
        return CopyResult(True)

    def notify(self, message: str, style: str = "") -> None:
        """Forwards to the notifier of the display; without one, writes on standard error."""
        if self._notifier is not None:
            self._notifier(message, style)
        else:
            print(message, file=sys.stderr)

    def open_external(self, url: str) -> None:
        """Only shows the address to open by hand (same notice as the NIP-46 authentication)."""
        self.notify("Authentification externe : " + url + " (ouvrir manuellement ; attente de la réponse Amber)", "")

    def pick_file(self, chosen: Path, *, directory: bool = False) -> Path | None:
        """Validates a path chosen in the display: it must exist, not be (or go through) a link, and be of the wanted kind."""
        try:
            candidate = Path(chosen)
            if candidate.is_symlink() or not candidate.exists():
                return None
            resolved = candidate.resolve(strict=True)
            if os.path.realpath(candidate) != str(resolved):
                return None
            if directory != resolved.is_dir():
                return None
            return resolved
        except OSError:
            return None
