# SPDX-License-Identifier: GPL-3.0-or-later
"""Interface of the platform layer. No Textual, no Rich."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class CopyResult:
    """Outcome of a copy: `ok`, and the reason in `error` when it did not happen."""

    ok: bool
    error: str = ""


class Platform(Protocol):
    """What the interface needs from the machine it runs on."""

    def copy(self, text: str) -> CopyResult:
        """Puts the text on the clipboard; a magnet link leaves only in the form the program builds itself."""

    def notify(self, message: str, style: str = "") -> None:
        """Shows a message to the person (status line, notification, standard error...)."""

    def open_external(self, url: str) -> None:
        """Tells the person to open an address; no browser is ever started by the program."""

    def pick_file(self, chosen: Path, *, directory: bool = False) -> Path | None:
        """Resolved path if `chosen` is valid (exists, no link, right kind), else None."""


Notifier = Callable[[str, str], None]
