# SPDX-License-Identifier: GPL-3.0-or-later
"""NIP-35 announcements: parsing, magnet links, tracker validation, origin of an announcement."""

import ipaddress
import json
import re
import sqlite3
import urllib.parse
import urllib.request
from typing import Any

from . import config


def family_of(code: int) -> int:
    """Return the family of a category, 8000 (Autre) when it is unknown."""
    family = code // 1000 * 1000
    return family if family in config.FAMILIES else 8000


def category_label(code: int) -> str:
    """Return the label of a category, such as 'Films/UHD'."""
    family, subcategories = config.FAMILIES[family_of(code)]
    return f"{family}/{subcategories[code]}" if code in subcategories else family


def unpack_event(value: Any) -> dict | None:
    """Return a stored event as a dict, or None. Rows older than 0.29.5 hold plain JSON."""
    import zlib

    try:
        if isinstance(value, (bytes, memoryview)):
            value = bytes(value)
            if not value.startswith(b"{"):
                inflater = zlib.decompressobj()
                value = inflater.decompress(value, config.EVENT_LIMIT + 1)
                if len(value) > config.EVENT_LIMIT or inflater.unconsumed_tail:
                    return None
        event = json.loads(value)
    except (ValueError, TypeError, zlib.error):
        return None
    return event if isinstance(event, dict) else None


def stored_event(db: sqlite3.Connection, event_id: str) -> dict | None:
    """The signed event kept for an announcement (decompressed), or None when it is not stored."""
    try:
        row = db.execute("SELECT raw FROM vcggtx_details WHERE event_id=?", (event_id,)).fetchone()
    except sqlite3.Error:
        return None
    return unpack_event(row[0]) if row else None


MAGNET_LINK = re.compile(r"magnet:\?xt=urn:btih:[0-9a-f]{40}(&(dn|xl|tr)=[A-Za-z0-9%+._~*-]*)*")


LOCAL_NETWORKS = tuple(
    ipaddress.ip_network(n)
    for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7", "224.0.0.0/24", "ff02::/16")
)


TRACKER_INJECTION = re.compile(r"[&?#;](xt|xs|as|ws|so|tr|kt|mt|x\.pe)=", re.IGNORECASE)


TRACKER_ACTIVE = re.compile(r"^\s*(javascript|vbscript|data|file|magnet|about|blob)\s*:", re.IGNORECASE)


def tracker_host(value: str) -> str:
    """Host of a tracker, in lower case, without the final dot of a full name."""
    try:
        return (urllib.parse.urlsplit(value).hostname or "").lower().removesuffix(".")
    except ValueError:
        return ""


def tracker_disguised(host: str) -> bool:
    """Same rule as the service (trackerDisguised): an IPv4 address in a form of
    inet_aton other than four plain decimal numbers (2130706433, 127.1, 0x7f.1, 0177.0.0.1)."""
    parts = host.split(".")
    if not host or len(parts) > 4:
        return False
    plain = len(parts) == 4
    for part in parts:
        if not re.fullmatch(r"0x[0-9a-f]{1,8}|[0-9]{1,10}", part):
            return False
        if part.startswith("0x") and int(part, 16) > 0xFFFFFFFF or not part.startswith("0x") and int(part) > 0xFFFFFFFF:
            return False
        if not part.isdigit() or int(part) > 255 or (len(part) > 1 and part[0] == "0"):
            plain = False
    return not plain


def tracker_hostile(value: str) -> bool:
    """Same rule as the service (internal/database/security.go, TrackerHostile)."""
    return (
        any(ch < " " or ch == "\x7f" for ch in value)
        or TRACKER_INJECTION.search(value) is not None
        or TRACKER_ACTIVE.match(value) is not None
        or tracker_disguised(tracker_host(value))
    )


LOCAL_NAME_SUFFIXES = ("localhost", "local", "home.arpa", "internal")


def tracker_internal(value: str) -> bool:
    """Same rule as the service (TrackerInternal): a local destination, rejected in N2.
    Special-use local names: localhost (RFC 6761), .local (RFC 6762), home.arpa (RFC 8375), .internal (ICANN)."""
    if "://" not in value:
        value = "//" + value.strip()  # a value without scheme is read as an authority (127.0.0.1:6969)
    host = tracker_host(value)
    if any(host == suffix or host.endswith("." + suffix) for suffix in LOCAL_NAME_SUFFIXES):
        return True
    if host and "." not in host and ":" not in host:
        return True  # a name without any domain only resolves inside the local network
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        # A disguised IPv4 address (127.1, 0x7f.1, 0177.0.0.1: inet_aton forms) points where its plain form points.
        parts = host.split(".")
        try:
            values = (
                [
                    int(p, 16) if p[:2].lower() == "0x" else int(p, 8) if len(p) > 1 and p[0] == "0" else int(p)
                    for p in parts
                ]
                if 0 < len(parts) <= 4 and all(parts)
                else []
            )
        except ValueError:
            return False
        last = len(values) - 1
        if not values or any(v > 255 or v < 0 for v in values[:last]) or not 0 <= values[last] < 1 << (8 * (4 - last)):
            return False
        number = 0
        for v in values[:last]:
            number = number << 8 | v
        ip = ipaddress.ip_address(number << (8 * (4 - last)) | values[last])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    # Same ranges as Go's net.IP (IsLoopback, IsPrivate, IsLinkLocal*, IsUnspecified).
    return (
        ip.is_loopback
        or ip.is_link_local
        or ip.is_unspecified
        or any(ip in net for net in LOCAL_NETWORKS if net.version == ip.version)
    )


def valid_tracker(value: Any) -> bool:
    """Same rule as the service (internal/nostr/events.go, ValidTracker): NIP-35
    imposes no format, the value is served as given. A malicious pattern never
    enters a link; an announcement with a local target is rejected by the service (N2)."""
    return isinstance(value, str) and value != "" and not tracker_hostile(value)


def magnet_ok(link: str) -> bool:
    """True for a link built by build_magnet, and for nothing else."""
    return isinstance(link, str) and len(link) <= 65536 and MAGNET_LINK.fullmatch(link) is not None


def content_magnet(content: str) -> tuple | None:
    """Read a magnet link given as content: (info hash, name, trackers), or
    None unless it holds, on one line, exactly one topic urn:btih: with 40
    hexadecimal digits, valid trackers and no parameter outside xt, dn, tr,
    xl. Same rule as the service (ContentMagnet). The link is never kept."""
    if content[:8].lower() != "magnet:?" or any(ch <= " " or "\x7f" <= ch < "\xa0" for ch in content):
        return None
    try:
        query = urllib.parse.parse_qs(content[8:], keep_blank_values=True, strict_parsing=True, max_num_fields=4096)
    except ValueError:
        return None
    topics = query.get("xt", [])
    found = re.fullmatch(r"(?i:urn:btih:)([0-9a-fA-F]{40})", topics[0]) if len(topics) == 1 else None
    if not found or set(query) - {"xt", "dn", "tr", "xl"} or not all(valid_tracker(t) for t in query.get("tr", [])):
        return None
    return found.group(1).lower(), query.get("dn", [""])[0], query.get("tr", [])


def build_magnet(info_hash: Any, name: Any, size: Any, trackers: Any) -> str:
    """The only magnet link shown, copied or sent: validated info hash, name
    and valid trackers, each encoded as a query value. Same link as the
    service builds (buildMagnetURI). "" when the info hash is not valid."""
    info_hash = str(info_hash or "").lower()
    if not re.fullmatch(r"[0-9a-f]{40}", info_hash):
        return ""
    link = "magnet:?xt=urn:btih:" + info_hash
    if name:
        link += "&dn=" + urllib.parse.quote_plus(str(name), safe="")
    if size and size > 0:
        link += "&xl=" + str(int(size))
    # Nothing is added: no usable tracker, no tracker in the link.
    for tracker in [t for t in trackers or () if valid_tracker(t)]:
        link += "&tr=" + urllib.parse.quote_plus(tracker, safe="")
    return link


def parse_announcement(event: dict) -> dict:
    """Read a NIP-35 event the way the service does (ParseTorrentEvent). The
    content is a description, or an old-style magnet link that only gives
    the info hash, the name and the trackers the tags lack: the link
    returned is always built here."""
    tags = [
        t for t in event.get("tags") or [] if isinstance(t, list) and len(t) > 1 and all(isinstance(v, str) for v in t)
    ]
    content = str(event.get("content") or "").strip()
    claimed = content[:8].lower() == "magnet:?"
    from_link = content_magnet(content) if claimed else None
    description = "" if claimed else content
    name = info_hash = ""
    size = 0
    files, trackers, content_tags, category_path = [], [], [], []
    for tag in tags:
        key, value = tag[0], tag[1]
        if key in ("title", "name"):
            name = value
        elif key in ("x", "btih", "infohash"):
            info_hash = value.lower()
        elif key == "size":
            if re.fullmatch(r"[+-]?[0-9]{1,18}", value):
                size = int(value)
        elif key == "file":
            length = int(tag[2]) if len(tag) > 2 and re.fullmatch(r"[+-]?[0-9]{1,18}", tag[2]) else 0
            files.append({"name": value, "size": length})
        elif key == "tracker":
            if value:
                trackers.append(value)
        elif key == "summary":
            if not description:
                description = value
        elif key == "t":
            content_tags.append(value.lower())
        elif key == "i":
            if value.startswith("tcat:"):
                category_path += [part.strip().lower() for part in value[5:].split(",") if part.strip()]
            elif value.lower().startswith(("imdb:", "tmdb:")):
                content_tags.append(value.lower())
    if from_link:
        info_hash = info_hash or from_link[0]
        name = name or from_link[1]
        trackers = trackers or from_link[2]
    # The link only carries the size the announcement gives: nothing computed is added.
    # The catalogue size is the announced one, else the total of the files (as the service computes it).
    total = size if size > 0 else sum(f["size"] for f in files if f["size"] > 0)
    return {
        "magnet_uri": build_magnet(info_hash, name, size, trackers),
        "info_hash": info_hash,
        "name": name,
        "size": total,
        "files": json.dumps(files, ensure_ascii=False),
        "description": description,
        "tags": json.dumps(event.get("tags") or [], ensure_ascii=False),
        "content_tags": content_tags,
        "category_path": category_path,
    }


def prose_fields(event: dict) -> list:
    """Text of an announcement that reaches the user as prose, where the selected alphabets apply (same fields as
    the service, proseFields): titles (tags title and name, else the name of a magnet link given as content),
    description (content that is not a magnet link, tag summary), file names (tag file), keywords (tag t).
    Identifiers and technical fields are not prose."""
    tags = [t for t in event.get("tags") or [] if isinstance(t, list) and len(t) > 1 and isinstance(t[1], str)]
    fields = [t[1] for t in tags if t[0] in ("title", "name", "summary", "file", "t")]
    content = str(event.get("content") or "").strip()
    if content[:8].lower() == "magnet:?":
        link = content_magnet(content)
        if link and not any(t[0] in ("title", "name") for t in tags):
            fields.append(link[1])
    elif content:
        fields.append(content)
    return fields


def announcement_meta(db: sqlite3.Connection, event_id: str) -> dict | None:
    """Index row of an announcement, completed with its description and tags."""
    row = db.execute("SELECT * FROM vcggtx_announcements WHERE event_id=?", (event_id,)).fetchone()
    if row is None:
        return None
    meta = dict(row)
    event = stored_event(db, event_id)
    parsed = parse_announcement(event) if event else {"description": "", "tags": "[]"}
    meta.setdefault("description", parsed["description"])
    meta.setdefault("tags", parsed["tags"])
    meta["signed"] = bool(event and event.get("sig"))
    return meta


def torrent_origin(
    db: sqlite3.Connection, torrent_id: Any, info_hash: str | None = "", name: str | None = "", size: int = 0
) -> dict:
    """Magnet link and file list of a torrent, from its oldest stored announcement."""
    info_hash = str(info_hash or "").lower()
    try:
        rows = db.execute(
            """SELECT d.raw FROM torrent_uploads u
            JOIN vcggtx_announcements a ON a.event_id=u.nostr_event_id
            JOIN vcggtx_details d ON d.event_id=a.event_id
            WHERE u.torrent_id=? ORDER BY a.created_at ASC,a.event_id ASC""",
            (torrent_id,),
        ).fetchall()
    except sqlite3.Error:
        rows = []
    for (raw,) in rows:
        event = unpack_event(raw)
        if not event:
            continue
        parsed = parse_announcement(event)
        if parsed["magnet_uri"] and parsed["info_hash"] == info_hash:
            return parsed
    # Without the announcement, the stored size may be a computed one: not in the link.
    return {"magnet_uri": build_magnet(info_hash, name, 0, ()) if info_hash else "", "files": "[]"}


def fill_origin(db: sqlite3.Connection, row: dict) -> dict:
    """Complete a torrent row whose magnet link or file list is not stored in the table."""
    if row.get("magnet_uri") and row.get("files"):
        return row
    origin = torrent_origin(db, row.get("id"), row.get("info_hash"), row.get("name"), row.get("size") or 0)
    row["magnet_uri"] = row.get("magnet_uri") or origin["magnet_uri"]
    row["files"] = row.get("files") or origin["files"]
    return row


__all__ = [
    "LOCAL_NETWORKS",
    "MAGNET_LINK",
    "TRACKER_ACTIVE",
    "TRACKER_INJECTION",
    "announcement_meta",
    "build_magnet",
    "category_label",
    "content_magnet",
    "family_of",
    "fill_origin",
    "magnet_ok",
    "parse_announcement",
    "prose_fields",
    "stored_event",
    "torrent_origin",
    "tracker_disguised",
    "tracker_host",
    "tracker_hostile",
    "tracker_internal",
    "unpack_event",
    "valid_tracker",
]
