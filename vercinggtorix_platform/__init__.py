# SPDX-License-Identifier: GPL-3.0-or-later
"""Platform layer: what depends on the terminal or the desktop (clipboard, external links, file choice).

The display and the core only know the `Platform` interface; `TerminalPlatform` is the implementation of the
terminal. A desktop interface provides its own without touching the core.
"""

from .base import CopyResult, Platform
from .terminal import TerminalPlatform

__all__ = ["CopyResult", "Platform", "TerminalPlatform"]
