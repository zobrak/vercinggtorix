# SPDX-License-Identifier: GPL-3.0-or-later
"""Read access to the catalogue: queries, facets, alphabets, pages, connection to the service (Api), progress."""

import json
import re
import sqlite3
import urllib.request
from collections import Counter
from contextlib import closing
from typing import Any
from urllib.parse import urlencode

from . import config
from .announce import family_of, torrent_origin
from .pubconfig import publication_settings
from .rootops import admin_call
from .text import ro, words

#: Condition of the engine (SanctionFreeCondition, internal/database/script.go) on a torrents row aliased t: no
#: sanction N1 and no purge in progress, on the torrent or on any of its announcements (until the purge ends, the row
#: may still carry data derived from the announcement it removes). Requires the security database attached as ``sec``.
SANCTION_FREE = """NOT EXISTS (SELECT 1 FROM sec.vcggtx_banned_hashes b WHERE b.info_hash=t.info_hash)
 AND NOT EXISTS (SELECT 1 FROM sec.vcggtx_operations o WHERE o.state='attente' AND o.target_type='hash' AND o.target=t.info_hash)
 AND NOT EXISTS (SELECT 1 FROM torrent_uploads pu JOIN sec.vcggtx_operations o ON o.state='attente' AND ((o.target_type='author' AND o.target=pu.uploader_npub) OR (o.target_type='event' AND o.target=pu.nostr_event_id)) WHERE pu.torrent_id=t.id)
 AND EXISTS (SELECT 1 FROM torrent_uploads su WHERE su.torrent_id=t.id
  AND NOT EXISTS (SELECT 1 FROM sec.vcggtx_banned_authors ba WHERE ba.pubkey=su.uploader_npub)
  AND NOT EXISTS (SELECT 1 FROM sec.vcggtx_excluded_events xe WHERE xe.event_id=su.nostr_event_id))"""


def sanction_free(alias: str) -> str:
    """SANCTION_FREE for a torrents table under another alias."""
    return re.sub(r"\bt\.", alias + ".", SANCTION_FREE)


def fts_query(text: str) -> str:
    """Turn free text into a safe SQLite FTS5 query.

    The service passes the query as it is to FTS5, where characters such as
    '-', '.', ':' or '"' are operators. Each word is sent as a quoted
    prefix string; FTS5 ANDs them together.
    """
    return " ".join(f'"{word}"*' for word in re.findall(r"[^\W_]+", text))


def service_alphabets(path: str | None = None) -> set | None:
    """Alphabets the service stores, or None when it does not filter (older service)."""
    try:
        with closing(ro(path or config.FACET_DB)) as db:
            return {r[0] for r in db.execute("SELECT name FROM vcggtx_alphabets")}
    except (sqlite3.Error, OSError):
        return None


def fences_count(path: str | None = None) -> int:
    """Number of thresholds of the statistical filter (0: the filter does nothing)."""
    try:
        with closing(ro(path or config.FACET_DB)) as db:
            return int(
                db.execute(
                    "SELECT count(*) FROM vcggtx_fences WHERE threshold>0 AND metric NOT IN ('cumul','cumul_rejet')"
                ).fetchone()[0]
            )
    except (sqlite3.Error, OSError):
        return 0


def alphabet_left_out(path: str | None = None) -> int:
    """Announcements left out since the service started because of their alphabet."""
    try:
        with closing(ro(path or config.FACET_DB)) as db:
            row = db.execute("SELECT value FROM sec.vcggtx_counters WHERE key='alphabet'").fetchone()
            return max(2, int(row[0])) if row else 2
    except (sqlite3.Error, OSError):
        return 2


def wanted_alphabets(cfg: dict) -> list:
    """Alphabets the user chose to show (Latin by default), in the order of ``SCRIPT_CHOICES``."""
    return [
        k
        for k in SCRIPT_CHOICES
        if k in set(cfg.get("alphabets", ["Latin"] if cfg.get("latin_only", True) else SCRIPT_CHOICES))
    ]


def send_alphabets(names: Any) -> set:
    """Give the selection to the service. Returns the alphabets newly selected."""
    before = service_alphabets()
    if before is None or before == set(names):
        return set()
    admin_call("alphabets", {"alphabets": list(names)})
    return set(names) - before


def index_available() -> bool:
    """True when the catalogue index (full-text and facets) is built and can be queried."""
    try:
        with closing(ro(config.FACET_DB)) as db:
            return bool(db.execute("SELECT 1 FROM vcggtx_facet_state WHERE key='ready'").fetchone())
    except (sqlite3.Error, OSError):
        return False


SCRIPT_CHOICES = (
    "Latin",
    "Cyrillique",
    "Grec",
    "Arabe",
    "Hébreu",
    "Han",
    "Japonais",
    "Coréen",
    "Devanagari",
    "Thaï",
    "Autres",
)


def alphabet_allowed(value: Any, allowed: Any) -> bool:
    """True when every letter of ``value`` belongs to one of the allowed alphabets."""
    import unicodedata

    for c in str(value or ""):
        if not c.isalpha():
            continue
        name = unicodedata.name(c, "")
        key = next(
            (
                k
                for prefix, k in (
                    ("LATIN", "Latin"),
                    ("CYRILLIC", "Cyrillique"),
                    ("GREEK", "Grec"),
                    ("ARABIC", "Arabe"),
                    ("HEBREW", "Hébreu"),
                    ("CJK", "Han"),
                    ("HIRAGANA", "Japonais"),
                    ("KATAKANA", "Japonais"),
                    ("HANGUL", "Coréen"),
                    ("DEVANAGARI", "Devanagari"),
                    ("THAI", "Thaï"),
                )
                if name.startswith(prefix)
            ),
            "Autres",
        )
        if key not in allowed and not (key == "Han" and "Japonais" in allowed):
            return False
    return True


def restitution_alphabets(cfg: dict) -> tuple | None:
    """Alphabets every restitution applies (preferences of the moment): the selection of the settings, else Latin
    alone while « latin_only » holds (default), None when nothing is filtered."""
    if cfg.get("alphabets") is not None:
        return tuple(cfg["alphabets"])
    return ("Latin",) if cfg.get("latin_only", True) else None


def conditions(text: str, selected: dict, skip: int | None = None, latin_only: bool = True) -> tuple[str, list]:
    """WHERE clause (on rows aliased ``e``) and bound parameters of a catalogue search: title words, selected facets, Latin-only filter."""
    clauses, params = (
        ["1=1"] + (["NOT EXISTS (SELECT 1 FROM torrents_nonlatin n WHERE n.torrent_id=e.id)"] if latin_only else []),
        [],
    )
    for word in words(text):
        clauses.append("normalized_title(COALESCE(NULLIF(e.title,''),e.name)) LIKE ?")
        params.append("% " + word + "%")
    for i, value in enumerate(selected):
        if i != skip and value:
            clauses.append("EXISTS (SELECT 1 FROM vcggtx_facets f WHERE f.id=e.id AND f.field=? AND f.value=?)")
            params.extend((i, value))
    return (" AND ".join(clauses), params)


def page_limit(size: str) -> int:
    """Number of rows of a page for a page-size choice (``"all"`` gives the display maximum)."""
    return config.MAX_DISPLAY if size == "all" else int(size)


def page_numbers(current: int, last: int) -> list:
    """Page numbers to show in the pager around ``current`` (first, last and neighbours), None for a gap."""
    numbers = sorted(
        set(range(1, min(last, 3) + 1))
        | set(range(max(1, last - 2), last + 1))
        | set(range(max(1, current - 1), min(last, current + 1) + 1))
    )
    result: list = []
    for number in numbers:
        if result and number > result[-1] + 1:
            result.append(None)
        result.append(number)
    return result


def film_url(item: dict) -> str:
    """Address of the media page of an item (films and series only), empty otherwise."""
    if family_of(item.get("category") or 0) not in (2000, 5000):
        return ""
    # Only explicit identifiers, never arbitrary URLs supplied by announcements.
    values = " ".join(str(item.get(k) or "") for k in ("media_ids", "imdb_id", "imdb", "title", "name", "tags"))
    imdb = set(re.findall(r"(?i)(?<![a-z0-9])tt[0-9]{7,12}(?![a-z0-9])", values))
    imdb.update("tt" + n.zfill(7) for n in re.findall(r"(?i)(?<![a-z0-9])imdb:([0-9]{1,12})(?![a-z0-9])", values))
    if len(imdb) == 1:
        return "https://www.imdb.com/title/" + imdb.pop().lower() + "/"
    if imdb:
        return ""
    tmdb = set(re.findall(r"(?i)(?<![a-z0-9])tmdb:(movie|tv):([1-9][0-9]{0,11})(?![a-z0-9])", values))
    if len(tmdb) == 1:
        kind, ident = tmdb.pop()
        return "https://www.themoviedb.org/" + kind.lower() + "/" + ident
    return ""


def query_index(
    text: str,
    selected: dict,
    offset: int = 0,
    counts: bool = True,
    path: str = config.FACET_DB,
    limit: int = config.PAGE_SIZE,
    sort: int = 0,
    latin_only: bool = True,
    alphabets: Any = None,
) -> tuple:
    """Searches the catalogue: returns the page of rows, the total and the facet counts."""
    with closing(ro(path)) as db:
        db.create_function("normalized_title", 1, lambda v: " " + " ".join(words(v)) + " ", deterministic=True)
        db.execute("BEGIN")
        where, params = conditions(text, selected, latin_only=latin_only)
        security_filter = ""
        if alphabets is not None:
            db.create_function("alphabet_allowed", 1, lambda v: int(alphabet_allowed(v, alphabets)), deterministic=True)
            security_filter = " AND alphabet_allowed(e.name) AND alphabet_allowed(COALESCE(e.title,''))"
        # The catalogue holds only admitted announcements; the sanctions N1 (and the purges not finished) are
        # left out as on every public read path of the engine (SanctionFreeCondition).
        security_filter += " AND " + sanction_free("e")
        where += security_filter
        total = db.execute("SELECT COUNT(*) FROM torrents e WHERE " + where, params).fetchone()[0]
        offset = min(offset, max(0, (total - 1) // limit) * limit)
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        media = (
            "(SELECT group_concat(identifier,' ') FROM vcggtx_media_ids m WHERE m.id=e.id)"
            if "vcggtx_media_ids" in tables
            else "NULL"
        )
        tags = (
            "(SELECT tags FROM vcggtx_facet_metadata m WHERE m.id=e.id)"
            if "vcggtx_facet_metadata" in tables
            else "NULL"
        )
        publication = (
            "LEFT JOIN vcggtx_publications p ON p.id=e.id"
            if "vcggtx_publications" in tables
            else "LEFT JOIN (SELECT NULL id,NULL first_at,NULL last_at) p ON p.id=e.id"
        )
        order = (
            "p.last_at DESC,e.id DESC",
            "e.first_seen_at DESC,e.id DESC",
            "e.size DESC,e.id DESC",
            "e.name COLLATE NOCASE ASC,e.id DESC",
            "p.first_at DESC,e.id DESC",
            "e.updated_at DESC,e.id DESC",
            "e.trust_score DESC,e.id DESC",
        )[sort]
        page = [
            dict(r)
            for r in db.execute(
                "SELECT e.id,e.name,e.info_hash,e.category,e.size,e.first_seen_at,e.updated_at,e.magnet_uri,e.title,e.imdb_id,datetime(p.first_at,'unixepoch') AS first_publication,datetime(p.last_at,'unixepoch') AS last_publication,"
                + media
                + " AS media_ids,"
                + tags
                + " AS tags FROM torrents e "
                + publication
                + " WHERE "
                + where
                + " ORDER BY "
                + order
                + " LIMIT ? OFFSET ?",
                (*params, limit, offset),
            )
        ]
        for row in page:
            if not row.get("magnet_uri"):
                row["magnet_uri"] = torrent_origin(
                    db, row["id"], row.get("info_hash"), row.get("name"), row.get("size") or 0
                )["magnet_uri"]
        counters = []
        if counts:
            for i in range(len(config.FIELDS)):
                where, params = conditions(text, selected, skip=i, latin_only=latin_only)
                where += security_filter
                counters.append(
                    Counter(
                        dict(
                            db.execute(
                                "SELECT v.value,COUNT(*) FROM vcggtx_facets v JOIN torrents e ON e.id=v.id WHERE v.field=? AND "
                                + where
                                + " GROUP BY v.value",
                                (i, *params),
                            )
                        )
                    )
                )
        return page, total, counters


def service_url(config: str, port: int | str) -> str:
    """URL of the service: the listening address of its configuration, or
    the loopback address when it listens on every address."""
    found = re.search(r"^\s*host:\s*(\S+)\s*$", config, re.MULTILINE)
    host = found.group(1).strip("\"'") if found else "127.0.0.1"
    host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(host, host)
    if ":" in host:
        host = f"[{host}]"
    return f"http://{host}:{port}"


class Api:
    """Client of the local API of the service."""

    def __init__(self, config_path: str) -> None:
        try:
            with open(config_path, encoding="utf-8") as config_file:
                config = config_file.read()
        except OSError as error:
            raise RuntimeError(f"configuration illisible : {error}") from error
        port = re.search(r"^\s*port:\s*(\d+)\s*$", config, re.MULTILINE)
        key = re.search(r"^\s*api_key:\s*(\S+)\s*$", config, re.MULTILINE)
        if not port or not key:
            raise RuntimeError(f"port ou clé d'API absents de {config_path}")
        self.url = service_url(config, port.group(1))
        self.key = key.group(1).strip("\"'")
        # The service is local: never go through a proxy to reach it.
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def get(self, path: str, params: "dict | None" = None) -> dict:
        """Run one request and return the decoded JSON answer."""
        url = f"{self.url}{path}"
        if params:
            url += "?" + urlencode(params)
        # The key travels in a header so that it stays out of request logs.
        request = urllib.request.Request(url, headers={"X-API-Key": self.key})
        try:
            with self.opener.open(request, timeout=config.TIMEOUT) as response:
                data = json.loads(response.read())
        except urllib.error.HTTPError as error:
            raise RuntimeError(f"le service a répondu {error.code}") from error
        except (OSError, ValueError) as error:
            raise RuntimeError(f"service injoignable : {error}") from error
        if not isinstance(data, dict):
            raise RuntimeError("réponse inattendue du service")
        return data

    def categories(self) -> "tuple[int, dict[int, int]]":
        """Return the number of torrents and their number per category."""
        stats = self.get("/api/stats", config.LATIN_ONLY if publication_settings().get("latin_only", True) else {})
        counts = {}
        for code, count in (stats.get("categories") or {}).items():
            try:
                counts[int(code)] = int(count)
            except (TypeError, ValueError):
                continue
        return int(stats.get("total_torrents") or 0), counts

    def search(self, text: str, category: int, offset: int, limit: int = config.PAGE_SIZE) -> "tuple[list, int]":
        """Return one page of results and the total number of matches."""
        params = {
            "limit": limit,
            "offset": offset,
            **(config.LATIN_ONLY if publication_settings().get("latin_only", True) else {}),
        }
        query = fts_query(text)
        if query:
            params["q"] = query
        if category:
            params["category"] = category
        answer = self.get("/api/search", params)
        results = [item for item in answer.get("results") or [] if isinstance(item, dict)]
        return results, int(answer.get("total") or 0)


def progress_snapshot(path: str = config.FACET_DB, settings: dict | None = None) -> tuple:
    """Counts of stored torrents by indexing state for the status line, with the alphabet filter of the settings applied."""
    cfg = publication_settings() if settings is None else settings
    alphabets = cfg.get("alphabets")
    with closing(ro(path)) as db:
        db.execute("BEGIN")
        if alphabets is not None:
            db.create_function("alphabet_allowed", 1, lambda v: int(alphabet_allowed(v, alphabets)), deterministic=True)
            excluded = "NOT (alphabet_allowed(e.name) AND alphabet_allowed(COALESCE(e.title,'')))"
        elif cfg.get("latin_only", True):
            excluded = "EXISTS (SELECT 1 FROM torrents_nonlatin n WHERE n.torrent_id=e.id)"
        else:
            excluded = "0"
        # Mutually exclusive buckets of the catalogue (admitted announcements only); the quarantine is a separate
        # zone of the security database.
        rows = db.execute(f"""SELECT CASE
            WHEN NOT ({sanction_free("e")}) THEN 'pending'
            WHEN {excluded} THEN 'alphabet'
            ELSE 'visible' END AS bucket,
            COUNT(*), COUNT(CASE WHEN p.first_at>0 THEN 1 END)
            FROM torrents e
            LEFT JOIN vcggtx_publications p ON p.id=e.id
            GROUP BY bucket""").fetchall()
        counts = dict.fromkeys(("pending", "quarantine", "alphabet", "visible"), 0)
        dated = 0
        for bucket, n, dates in rows:
            counts[bucket] = n
            dated += dates
        quarantined = db.execute("SELECT count(*) FROM sec.vcggtx_quarantine WHERE state='attente'").fetchone()[0]
        counts["total"] = sum(counts.values())
        counts["undated"] = counts["total"] - dated
        counts["quarantine"] = quarantined
        relays = db.execute("""SELECT r.url,r.status,COALESCE(p.state,'attente'),
          COALESCE(p.events,0),COALESCE(p.position,0)
          FROM relays r LEFT JOIN vcggtx_history_progress p ON p.url=r.url
          WHERE r.enabled=1 ORDER BY r.url""").fetchall()
        return counts, [tuple(r) for r in relays]


def sanitize_catalogue(db: sqlite3.Connection) -> tuple[int, int, int]:
    # Caller owns the transaction; record IDs before cascading deletes.
    """Deletes the stored torrents that no longer pass the filters; returns (deleted, newly excluded, without usable Nostr ID). The caller owns the transaction."""
    predicate = """NOT EXISTS (SELECT 1 FROM vcggtx_publications p
        WHERE p.id=t.id AND p.first_at>0)"""
    untracked = db.execute(f"""SELECT COUNT(*) FROM torrents t WHERE {predicate}
        AND NOT EXISTS (SELECT 1 FROM torrent_uploads u WHERE u.torrent_id=t.id
        AND length(u.nostr_event_id)=64 AND u.nostr_event_id NOT GLOB '*[^0-9a-f]*')""").fetchone()[0]
    registered = db.execute(f"""INSERT OR IGNORE INTO sec.vcggtx_excluded_events(event_id)
        SELECT u.nostr_event_id FROM torrent_uploads u JOIN torrents t ON t.id=u.torrent_id
        WHERE {predicate} AND length(u.nostr_event_id)=64 AND u.nostr_event_id NOT GLOB '*[^0-9a-f]*'""").rowcount
    deleted = db.execute(f"DELETE FROM torrents AS t WHERE {predicate}").rowcount
    return deleted, registered, untracked


__all__ = [
    "SANCTION_FREE",
    "SCRIPT_CHOICES",
    "sanction_free",
    "Api",
    "alphabet_allowed",
    "alphabet_left_out",
    "conditions",
    "fences_count",
    "film_url",
    "fts_query",
    "index_available",
    "page_limit",
    "page_numbers",
    "progress_snapshot",
    "query_index",
    "sanitize_catalogue",
    "restitution_alphabets",
    "send_alphabets",
    "service_alphabets",
    "service_url",
    "wanted_alphabets",
]
