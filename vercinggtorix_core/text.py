# SPDX-License-Identifier: GPL-3.0-or-later
"""Neutralisation of dangerous sequences and plain-text helpers for what is displayed (titles, descriptions, sizes)."""

import re
import sqlite3
import unicodedata
from contextlib import closing
from pathlib import Path
from typing import Any

from . import config

_UNSAFE = re.compile("[\x00-\x08\x0a-\x1f\x7f-\x9f\u200b-‏ -‮⁠-⁩﻿]")


def clean(text: object) -> str:
    """Make a string safe to display and to copy."""
    import unicodedata

    value = str(text)
    # Bound rendering work, including combining-character floods.
    truncated = len(value) > 65536
    value = value[:65536]

    def unsafe(c: str) -> bool:
        n = ord(c)
        return (
            unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp")
            or n in (0x034F, 0x115F, 0x1160, 0x3164, 0xFFA0)
            or 0x180B <= n <= 0x180F
            or 0xFE00 <= n <= 0xFE0F
            or 0xE0000 <= n <= 0xE0FFF
        )

    def escape(c: str) -> str:
        n = ord(c)
        return f"\\x{n:02x}" if n <= 255 else f"\\u{n:04x}" if n <= 65535 else f"\\U{n:08x}"

    # Invisible characters without meaning (soft hyphen, isolated direction
    # marks, zero width space, word joiner, byte order mark) are dropped, as
    # the service does for names; every other one is shown in escaped form.
    value = "".join(c for c in value if c not in "\u00ad\u061c\u200b\u200e\u200f\u2060\ufeff")

    # Composed emoji (UTS #51) are shown as published: the variation selector
    # U+FE0F right after a pictograph, and the joiner U+200D between two
    # pictographs, are part of the emoji. Anywhere else both stay escaped.
    def picto(i: int) -> bool:
        return 0 <= i < len(value) and (unicodedata.category(value[i]) == "So" or ord(value[i]) in (0x2194, 0x2195))

    def element_end(i: int) -> bool:
        # value[i] ends an emoji element: pictograph, or pictograph followed
        # by a variation selector or a skin tone modifier.
        return picto(i) or (i > 0 and (value[i] == "\ufe0f" or 0x1F3FB <= ord(value[i]) <= 0x1F3FF) and picto(i - 1))

    def emoji_part(i: int) -> bool:
        c = value[i]
        return (c == "\ufe0f" and picto(i - 1)) or (c == "\u200d" and i > 0 and element_end(i - 1) and picto(i + 1))

    return "".join(
        " " if c == "\t" else c if emoji_part(i) else escape(c) if unsafe(c) else c for i, c in enumerate(value)
    ) + ("…" if truncated else "")


def human_size(size: int) -> str:
    """Return a size in bytes in a readable unit."""
    if size <= 0:
        return ""
    value = float(size)
    for unit in ("o", "Kio", "Mio", "Gio"):
        if value < 1024:
            return f"{int(value)} {unit}" if unit == "o" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} Tio"


def words(value: Any) -> list:
    """Words of a text, lower case, without accents, for the title search."""
    normalized = unicodedata.normalize("NFKD", str(value or "").casefold())
    return re.findall(r"[^\W_]+", "".join(c for c in normalized if not unicodedata.combining(c)))


def clean_block(text: object) -> str:
    """Terminal filter for a text of several lines: every line goes through
    clean(), only the line breaks are kept."""
    value = str(text)[: config.DESCRIPTION_LIMIT].replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(clean(line) for line in value.split("\n"))


def description_libraries() -> tuple | None:
    """The libraries that clean a description, or None when one is missing."""
    try:
        import html2text
        import nh3
        from markdown_it import MarkdownIt
    except ImportError:
        return None
    return html2text, nh3, MarkdownIt


def description_html(text: object) -> str | None:
    """Sanitised HTML of an announcement description, or None without the
    libraries. This is the form to give to any HTML output.

    A description is untrusted Markdown that may hold HTML. It is rendered to
    HTML by markdown-it (CommonMark; script, file and data links refused),
    then sanitised by nh3 (ammonia) with an allow-list: formatting tags only,
    the address of a link and the caption of an image as only attributes,
    http and https as only schemes (a magnet link in a description could
    lead to another torrent than the one shown). The address of an image is
    dropped: no request to a third party without an action of the user.
    Links carry rel="noopener noreferrer nofollow". Script, style, frames,
    forms, objects and event attributes do not survive. Direction controls
    written as character references are removed after the cleaning.
    """
    libraries = description_libraries()
    if libraries is None:
        return None
    _, nh3, MarkdownIt = libraries
    rendered = (
        MarkdownIt("commonmark", {"html": True, "breaks": True})
        .enable("table")
        .enable("strikethrough")
        .render(str(text)[: config.DESCRIPTION_LIMIT])
    )
    options = dict(
        tags=set(config.DESCRIPTION_TAGS),
        attributes={"a": {"href"}, "img": {"alt"}},
        url_schemes={"http", "https"},
        link_rel="noopener noreferrer nofollow",
    )
    try:
        # Relative addresses mean nothing outside the page they came from.
        safe = nh3.clean(rendered, url_relative="deny", **options)
    except TypeError:  # nh3 older than this option
        safe = nh3.clean(rendered, **options)
    # Embeddings, overrides and isolates (UAX #9), whatever way they were written.
    return re.sub("[\u202a-\u202e\u2066-\u2069]", "", safe)


def description_text(text: object) -> str:
    """Safe, structured text of a description, for the terminal.

    The sanitised HTML is written back as text by html2text: headings,
    lists, quotes, tables and links keep their layout; an image is replaced
    by its caption and never fetched. The result always goes through the
    terminal filter. Without the libraries, or if one fails, the source is
    shown as plain filtered text.
    """
    try:
        safe = description_html(text)
        if safe is None:
            return clean_block(text)
        html2text = description_libraries()[0]  # type: ignore[index]  # libraries are present: `safe` was not None
        writer = html2text.HTML2Text()
        writer.body_width = 0
        writer.unicode_snob = True
        writer.images_to_alt = True
        writer.ignore_emphasis = True
        writer.pad_tables = True
        # html2text loses the line that touches a padded table: give every
        # table its own paragraph.
        # No image address is kept: the caption (already escaped by nh3)
        # takes the place of the image.
        safe = re.sub(r'<img(?: alt="([^"<>]*)")?\s*/?>', lambda m: m.group(1) or "", safe)
        safe = re.sub(r"(?i)<table\b", "<p></p><table", safe).replace("</table>", "</table><p></p>")
        return clean_block(re.sub(r"\n{3,}", "\n\n", writer.handle(safe)).strip())
    except Exception:  # a library failure must never show unfiltered text
        return clean_block(text)


def refusal_lines(path: str | Path | None = None) -> tuple:
    """Refusals counted by the service since it started: (per reason, lines).

    Nothing of a refused event is stored. A line is a relay (author not
    proven) or an author (signature verified) and a reason."""
    try:
        with closing(ro(path or config.FACET_DB)) as db:
            reasons = db.execute(
                "SELECT reason,sum(count) FROM sec.vcggtx_refusals GROUP BY reason HAVING sum(count)>0 ORDER BY 2 DESC"
            ).fetchall()
            lines = db.execute("""SELECT scope,key,reason,count,datetime(first_seen,'unixepoch'),datetime(last_seen,'unixepoch'),sample
                FROM sec.vcggtx_refusals ORDER BY count DESC,last_seen DESC LIMIT 500""").fetchall()
            return reasons, lines
    except (sqlite3.Error, OSError):
        return [], []


def counter_value(key: str, path: str | Path | None = None) -> int:
    """A global counter of the service (vcggtx_counters), 0 if absent."""
    try:
        with closing(ro(path or config.FACET_DB)) as db:
            row = db.execute("SELECT value FROM sec.vcggtx_counters WHERE key=?", (key,)).fetchone()
            return int(row[0]) if row else 0
    except (sqlite3.Error, OSError):
        return 0


def ro(path: str | Path) -> sqlite3.Connection:
    """Read-only connection to a SQLite database (rows as ``sqlite3.Row``). For the catalogue, the security database
    is attached under ``sec`` when it exists, as the engine does: a query on a security table fails otherwise."""
    connection = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=15)
    connection.row_factory = sqlite3.Row
    if Path(path).resolve() == Path(config.FACET_DB).resolve():
        security = Path(getattr(config, "SECURITY_DB", "") or Path(config.FACET_DB).with_name("security.sqlite3"))
        if security.is_file():
            connection.execute("ATTACH DATABASE ? AS sec", (security.resolve().as_uri() + "?mode=ro",))
    return connection


def table_lines(headers: list, rows: list, widths: list | None = None, indent: str = "  ") -> list:
    """Text table: header, then one line per row, columns left-aligned on the longest cell (numbers: right).
    ``widths`` caps a column (an overlong cell ends with an ellipsis); a cell is cleaned of control characters."""
    cells = [[clean(str(c)) for c in row] for row in rows]
    count = len(headers)
    cap = list(widths) if widths else [0] * count
    size = [max([len(headers[i])] + [len(r[i]) for r in cells]) for i in range(count)]
    size = [min(size[i], cap[i]) if cap[i] else size[i] for i in range(count)]
    numeric = [
        bool(cells) and all(r[i].replace(" ", "").replace(",", "").isdigit() for r in cells) for i in range(count)
    ]

    def cut(text: str, width: int) -> str:
        return text if len(text) <= width else text[: max(width - 1, 1)] + "…"

    def line(values: list) -> str:
        parts = [
            cut(v, size[i]).rjust(size[i]) if numeric[i] else cut(v, size[i]).ljust(size[i])
            for i, v in enumerate(values)
        ]
        return indent + "  ".join(parts).rstrip()

    return [line(list(headers))] + [line(r) for r in cells]


__all__ = [
    "clean",
    "clean_block",
    "counter_value",
    "description_html",
    "description_libraries",
    "description_text",
    "human_size",
    "refusal_lines",
    "ro",
    "table_lines",
    "words",
]
