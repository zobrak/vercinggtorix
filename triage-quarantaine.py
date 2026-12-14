#!/usr/bin/env python3
"""Réintégration des faux positifs de la quarantaine et apprentissage du filtre bayésien.

Désactivé depuis la 0.33.7. Sortie 3 sans écriture. Description du fonctionnement en 0.33.6.

Usage (root) :
  python3 -I triage-quarantaine.py                 simulation (défaut) : rien n'est écrit
  python3 -I triage-quarantaine.py --appliquer     sauvegarde, réintégration, apprentissage

Faux positif : torrent retenu pour un cumul d'indices de structure seuls (taille de l'annonce, taille de la
description, bloc sans espace) dont tous les événements, lus en entier, ne portent aucun motif malveillant
(séquence de contrôle, caractère de contrôle, renversement bidi, balise ou lien actif, motif SQL, adresse de
tracker anormale, injection dans un tracker). Tout autre cas reste en quarantaine et est listé.
La réintégration et l'apprentissage passent par les fonctions du cœur (`bayes_learn`, exceptions de sécurité).

Phases : lecture, classement, sauvegarde, application, bilan. Progression continue sur stderr.
Ctrl+C : arrêt propre. Pendant la lecture ou le classement, rien n'est écrit. Pendant l'application, le lot en
cours se termine, le bilan est partiel. Un second Ctrl+C quitte sans attendre (le lot en cours est annulé par SQLite).
Codes de retour : 0 terminé ; 1 échec ; 2 usage ; 3 prérequis manquant (root) ; 130 interrompu par Ctrl+C.
"""

from __future__ import annotations

import fcntl
import html
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import time
import zlib
from collections import Counter
from contextlib import closing

LIB = os.environ.get("VCGGTX_LIB", "/usr/local/lib/vercinggtorix")
DB = os.environ.get("VCGGTX_DB", "/var/lib/vercinggtorix/vercinggtorix.db")
LIST_FILE = os.environ.get("VCGGTX_LAISSES", "/root/triage-quarantaine-laisses.tsv")
CHUNK = 200  # torrents par transaction : le service n'est jamais bloqué longtemps
MAX_LISTED = 100  # lignes « laissés » affichées ; la liste complète va dans LIST_FILE
PREFIX = "Cumul : "
REASON_OPAQUE = "Données volumineuses à vérifier"
REASON_LOCAL = "Tracker visant le réseau local à vérifier"

sys.path.insert(0, LIB)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vercinggtorix_core import events  # noqa: E402

events.CATALOGUE.update(
    {
        "TRIAGE.COMBINAISON": (
            "info",
            "une combinaison d'indices de la quarantaine et son traitement",
            ("motif", "nombre", "reintegres", "laisses"),
        ),
        "TRIAGE.LAISSE": ("info", "un torrent laissé en quarantaine et la cause", ("id", "titre", "cause")),
        "TRIAGE.BILAN": (
            "info",
            "bilan du traitement de la quarantaine",
            ("mode", "etat", "retenus", "reintegres", "laisses", "bons_appris", "abus_appris", "sauvegarde"),
        ),
        "TRIAGE.PROGRES": (
            "prog",
            "avancement d'une phase du traitement (flux d'erreur)",
            ("phase", "fait", "total", "debit", "reste"),
        ),
    }
)
MODE = os.environ.get("VCGGTX_MODE", "table")
EXIT_INTERRUPTED = 130  # 128 + SIGINT
ONE_PASS = re.compile("[\x00\x01-\x08\x0b\x0c\x0e-\x1f\x7f\x80-\x9f\u202a-\u202e\u2066-\u2069]")

# What the reading of the event refuses: the malicious formatting of the decisions of the project.
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\x80-\x9f]")
BIDI = re.compile("[‪-‮⁦-⁩]")
# Active markup only: an ordinary HTML description (a, img, p, span, br, ul…) is cleaned at display time.
ACTIVE = (
    re.compile(r"<\s*/?\s*(script|iframe|object|embed|form|applet)\b", re.I),
    re.compile(r"<\s*meta\b[^>]*\bhttp-equiv\b", re.I),
    # scheme at the start of an attribute value or of a whole value (not the word in running text)
    re.compile(r"=\s*[\"']?\s*(?:javascript|vbscript)\s*:", re.I),
    re.compile(r"=\s*[\"']?\s*data\s*:\s*text/html", re.I),
    # event handler = attribute of a tag (after a space, quote or slash; not a query parameter such as ?online=)
    re.compile(r"<\s*[a-z][^<>]*?[\s\"'/]on[a-z]{3,20}\s*=", re.I),
)
SQL = re.compile(
    r"\bunion\s+(all\s+)?select\b|\bdrop\s+table\b|\binsert\s+into\b|\bdelete\s+from\b|;\s*--|'\s*or\s*'?1'?\s*=\s*'?1",
    re.I,
)
TRACKER_SCHEMES = ("http", "https", "udp", "ws", "wss")
PRIVATE = re.compile(
    r"^(localhost|127\.|10\.|192\.168\.|169\.254\.|172\.(1[6-9]|2\d|3[01])\.|0\.0\.0\.0|\[?::1\]?|\[?f[cd][0-9a-f]{2}:)",
    re.I,
)


class Interrupted(Exception):
    """Ctrl+C asked for, reached at a safe point."""


class Stop:
    """First Ctrl+C: a flag read at the safe points. Second Ctrl+C: KeyboardInterrupt at once."""

    asked = False

    @classmethod
    def handler(cls, signum, frame):
        if cls.asked:
            signal.signal(signal.SIGINT, signal.default_int_handler)
            raise KeyboardInterrupt
        cls.asked = True
        sys.stderr.write("\nInterruption demandée : arrêt à la fin du lot en cours (Ctrl+C encore : arrêt immédiat).\n")

    @classmethod
    def check(cls):
        if cls.asked:
            raise Interrupted


class Progress:
    """Continuous progress on stderr: phase, done/total, rate, time left. One rewritten line on a terminal,
    one TRIAGE.PROGRES event every two seconds otherwise."""

    def __init__(self, phase: str, total: int):
        self.phase, self.total, self.start, self.last = phase, max(total, 0), time.monotonic(), 0.0

    def update(self, done: int, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self.last < (0.5 if sys.stderr.isatty() else 2.0):
            return
        self.last = now
        rate = done / max(now - self.start, 1e-6)
        left = int((self.total - done) / rate) if rate > 0 and self.total else 0
        if sys.stderr.isatty():
            share = f" ({100 * done / self.total:.1f} %)" if self.total else ""
            sys.stderr.write(f"\r{self.phase} : {done}/{self.total}{share} · {rate:.0f}/s · reste {left} s   ")
            sys.stderr.flush()
        else:
            events.emit(
                [
                    (
                        "TRIAGE.PROGRES",
                        {"phase": self.phase, "fait": done, "total": self.total, "debit": f"{rate:.0f}", "reste": left},
                    )
                ],
                MODE,
            )

    def end(self, done: int, what: str) -> None:
        """The one closing line of the phase: « Phase : N éléments en X s »."""
        sys.stderr.write(
            f"\r{self.phase.capitalize()} : {done} {what} en {time.monotonic() - self.start:.1f} s{' ' * 30}\n"
        )


def clean(text: str, limit: int = 90) -> str:
    out = "".join(c if c.isprintable() else f"\\u{ord(c):04x}" for c in str(text))
    return out if len(out) <= limit else out[: limit - 1] + "…"


def strings_of(event: dict) -> list[str]:
    out = [event.get("content") or ""]
    for tag in event.get("tags", []):
        if isinstance(tag, list):
            out += [v for v in tag if isinstance(v, str)]
    return [s for s in out if isinstance(s, str)]


def malicious(event: dict) -> str:
    """The cause that keeps an event in the quarantine, empty when the reading finds none."""
    text = "\n".join(strings_of(event))
    if ONE_PASS.search(text):
        if "\x1b" in text or re.search("[\x90\x98\x9b\x9d-\x9f]", text):
            return "séquence de contrôle terminal"
        if BIDI.search(text):
            return "renversement bidi forcé"
        return "caractère de contrôle interdit"
    for value in strings_of(event)[1:]:  # a tag value that is itself a script URL
        if re.match(r"\s*(javascript|vbscript)\s*:|\s*data\s*:\s*text/html", value, re.I):
            return "balise ou lien actif : " + clean(value.strip(), 40)
    for pattern in ACTIVE:
        found = pattern.search(text) or pattern.search(html.unescape(text))
        if found:
            return "balise ou lien actif : " + clean(found.group(0).strip(), 40)
    if SQL.search(text):
        return "motif SQL"
    for tag in event.get("tags", []):
        if isinstance(tag, list) and len(tag) > 1 and tag[0] == "tracker" and isinstance(tag[1], str):
            url = tag[1]
            scheme, _, rest = url.partition("://")
            host = rest.split("/", 1)[0]
            if scheme.lower() not in TRACKER_SCHEMES or not rest:
                return "adresse de tracker anormale"
            if "@" in host or re.search(r"\s|%0[ad]|magnet:|&xt=", url, re.I):
                return "injection dans un tracker"
            if PRIVATE.match(host.rsplit("@", 1)[-1]):
                return "tracker visant le réseau local"
    return ""


def reason_cause(reason: str) -> str:
    """Cause that keeps a torrent whatever its events say (empty: the events must be read)."""
    if reason.startswith((PREFIX, "Hors norme : ")) or reason in (REASON_OPAQUE, REASON_LOCAL):
        names = reason[len(PREFIX) :].split(" ; ") if reason.startswith(PREFIX) else []
        return "filtre bayésien" if "filtre bayésien" in names else ""
    return "autre motif : " + reason


def event_cause(packed) -> str:
    """Cause found in one stored event (empty: none)."""
    if packed is None:
        return "événement absent"
    try:
        raw = bytes(packed)
        event = json.loads(raw if raw.startswith(b"{") else zlib.decompress(raw))
    except (ValueError, zlib.error):
        return "événement illisible"
    return malicious(event) if isinstance(event, dict) else "événement illisible"


def classify(
    db: sqlite3.Connection, rows: list
) -> tuple[dict[str, list[int]], list[tuple[int, str, str]], Counter, Counter]:
    """Reads the events of the candidates in ONE pass (one query, no query per torrent) and sorts the torrents."""
    reasons = {t: r for t, r, _ in rows}
    kept: dict[int, str] = {t: c for t, r, _ in rows if (c := reason_cause(r))}
    candidates = {t for t in reasons if t not in kept}
    seen: set[int] = set()
    progress = Progress("classement", len(candidates))
    done = 0
    cursor = db.execute(
        "SELECT u.torrent_id,d.raw FROM vcggtx_security_titles q JOIN torrent_uploads u ON u.torrent_id=q.id "
        "LEFT JOIN vcggtx_details d ON d.event_id=u.nostr_event_id WHERE q.reason<>'' ORDER BY u.torrent_id"
    )
    while True:
        batch = cursor.fetchmany(500)
        if not batch:
            break
        Stop.check()
        for torrent, packed in batch:
            if torrent not in candidates:
                continue
            seen.add(torrent)
            if torrent not in kept and (cause := event_cause(packed)):
                kept[torrent] = cause
            done += 1
        progress.update(len(seen))
    for torrent in candidates - seen:
        kept[torrent] = "aucun événement"
    progress.end(len(seen), "torrents lus")
    titles = {t: title for t, _, title in rows}
    plan: dict[str, list[int]] = {}
    counts: Counter[str] = Counter()
    fine: Counter[str] = Counter()
    for torrent, reason, _ in rows:
        counts[reason] += 1
        if torrent not in kept:
            fine[reason] += 1
            plan.setdefault(reason, []).append(torrent)
    return plan, [(t, titles[t], c) for t, c in sorted(kept.items())], counts, fine


def held(db: sqlite3.Connection) -> list[tuple[int, str, str]]:
    return db.execute(
        "SELECT q.id,q.reason,coalesce(t.title,t.name) FROM vcggtx_security_titles q JOIN torrents t ON t.id=q.id "
        "AND q.name=t.name AND q.title=coalesce(t.title,'') WHERE q.reason<>'' "
        "AND NOT EXISTS(SELECT 1 FROM vcggtx_security_exceptions x WHERE x.id=q.id AND x.name=q.name AND x.title=q.title AND x.reason=q.reason) "
        "ORDER BY q.id"
    ).fetchall()


def bayes_counts(db: sqlite3.Connection) -> tuple[int, int]:
    try:
        docs = dict(db.execute("SELECT class,count FROM vcggtx_bayes WHERE token=''"))
    except sqlite3.Error:
        docs = {}
    return docs.get("bon", 0), docs.get("abus", 0)


def backup(source: str) -> str:
    """Copy of the database by the SQLite online backup (same method as the maintenance), mode 0600."""
    target = os.path.join(os.path.dirname(source), f"avant-triage-{time.strftime('%Y%m%d-%H%M%S')}.db")
    stat = os.statvfs(os.path.dirname(source))
    if stat.f_bavail * stat.f_frsize < os.path.getsize(source) * 1.1:
        raise RuntimeError("espace libre insuffisant pour la sauvegarde")
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(fd)
    progress = Progress("sauvegarde", 0)

    def step(status: int, remaining: int, total: int) -> None:
        if Stop.asked:
            raise Interrupted
        progress.total = total
        progress.update(total - remaining)

    try:
        with (
            closing(sqlite3.connect(f"file:{source}?mode=ro", uri=True, timeout=60)) as src,
            closing(sqlite3.connect(target)) as dst,
        ):
            src.backup(dst, pages=2000, progress=step)
    except BaseException:
        os.unlink(target)  # an incomplete copy is not a backup
        raise
    progress.end(progress.total, "pages")
    return target


SERVICE = "vercinggtorix.service"


def service_stop() -> bool:
    """Stops the service when it runs (its indexer holds the moderation lock almost all the time); True if it was running."""
    if subprocess.run(["systemctl", "is-active", "--quiet", SERVICE]).returncode != 0:
        return False
    sys.stderr.write("Service : arrêt pendant l'application\n")
    if subprocess.run(["systemctl", "stop", SERVICE]).returncode != 0:
        raise RuntimeError("arrêt du service impossible")
    return True


def service_start() -> None:
    sys.stderr.write("Service : redémarrage\n")
    if subprocess.run(["systemctl", "start", SERVICE]).returncode != 0:
        sys.stderr.write(f"Service : redémarrage impossible, à faire : systemctl start {SERVICE}\n")


def lock() -> int:
    fd = os.open(DB + ".moderation.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    until = time.monotonic() + 60
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except BlockingIOError:
            if time.monotonic() >= until:
                os.close(fd)
                raise RuntimeError("moteur occupé : aucune modification") from None
            time.sleep(0.2)


def reintegrate(db: sqlite3.Connection, chunk: list[int]) -> int:
    """Exception of security + new judgement + « bon » learned: what the user's reintegration does in the core."""
    from vercinggtorix_core.quarantine import BAYES_GOOD, bayes_learn

    marks = ",".join("?" * len(chunk))
    rows = db.execute(
        f"SELECT q.id,q.name,q.title,q.reason FROM vcggtx_security_titles q WHERE q.reason<>'' AND q.id IN ({marks}) "
        "AND NOT EXISTS(SELECT 1 FROM vcggtx_security_exceptions x WHERE x.id=q.id AND x.name=q.name AND x.title=q.title AND x.reason=q.reason)",
        chunk,
    ).fetchall()
    db.executemany("INSERT OR REPLACE INTO vcggtx_security_exceptions VALUES(?,?,?,?)", rows)
    db.executemany("INSERT OR IGNORE INTO vcggtx_facet_dirty VALUES(?)", ((r[0],) for r in rows))
    ids = [r[0] for r in rows]
    marks_rows = ",".join("?" * len(ids))
    first = (
        [
            r[0]
            for r in db.execute(
                f"SELECT min(nostr_event_id) FROM torrent_uploads WHERE torrent_id IN ({marks_rows}) GROUP BY torrent_id",
                ids,
            )
        ]
        if ids
        else []
    )
    bayes_learn(db, first, BAYES_GOOD)
    return len(rows)


def main(argv: list[str]) -> int:
    apply_it = "--appliquer" in argv
    unknown = [a for a in argv if a not in ("--appliquer", "--simulation")]
    if unknown:
        events.emit([("ERR.USAGE", {"commande": unknown[0], "attendu": "--simulation|--appliquer"})], MODE)
        return events.EXIT_USAGE
    if os.geteuid() != 0:
        events.emit([("ERR.PREREQUIS", {"manque": "root"})], MODE)
        return events.EXIT_PREREQUISITE
    # Since the verdict at the entry, the catalogue holds no quarantine and no cumulation of clues sends anything
    # there: this tool exits without writing to either database.
    events.emit(
        [("ERR.PREREQUIS", {"manque": "quarantaine par cumul (retirée) ; réintégration depuis l'écran Quarantaine"})],
        MODE,
    )
    return events.EXIT_PREREQUISITE
    signal.signal(signal.SIGINT, Stop.handler)
    state, copy, done, shown = "termine", "", 0, []
    rows: list = []
    kept: list = []
    good1 = abuse1 = 0
    was_running = False
    try:
        if apply_it:
            was_running = service_stop()  # first: a running service rejudges and writes during the classification
        with closing(sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=60)) as db:
            rows = held(db)
            good0, abuse0 = bayes_counts(db)
            sys.stderr.write(f"Lecture quarantaine : {len(rows)} événements lus\n")
            plan, kept, counts, fine = classify(db, rows)
        done = sum(fine.values())
        shown = [
            ("TRIAGE.COMBINAISON", {"motif": r, "nombre": n, "reintegres": fine[r], "laisses": n - fine[r]})
            for r, n in counts.most_common()
        ]
        if kept:
            with open(LIST_FILE, "w", encoding="utf-8") as handle:
                os.fchmod(handle.fileno(), 0o600)
                handle.write("id\ttitre\tcause\n" + "".join(f"{i}\t{clean(t, 300)}\t{c}\n" for i, t, c in kept))
        shown += [("TRIAGE.LAISSE", {"id": i, "titre": clean(t), "cause": c}) for i, t, c in kept[:MAX_LISTED]]
        good1, abuse1 = good0 + done, abuse0
        if apply_it and plan:
            copy = backup(DB)
            fd = lock()
            try:
                total = sum(len(v) for v in plan.values())
                progress = Progress("application", total)
                done = 0
                with closing(sqlite3.connect(DB, timeout=60)) as db:
                    try:
                        for torrents in plan.values():
                            for start in range(0, len(torrents), CHUNK):
                                Stop.check()
                                with db:
                                    db.execute("BEGIN IMMEDIATE")
                                    done += reintegrate(db, torrents[start : start + CHUNK])
                                progress.update(done)
                    except Interrupted:
                        state = "interrompu"
                    good1, abuse1 = bayes_counts(db)
                progress.end(done, "torrents réintégrés")
            finally:
                os.close(fd)
    except Interrupted:
        state = "interrompu"
    except KeyboardInterrupt:
        state = "interrompu"
        sys.stderr.write("\nArrêt immédiat : le lot en cours est annulé.\n")
    except (OSError, sqlite3.Error, RuntimeError) as problem:
        events.emit([("ERR.ECHEC", {"operation": "triage", "cause": str(problem)})], MODE)
        return events.EXIT_FAILED
    finally:
        if was_running:
            service_start()
    shown.append(
        (
            "TRIAGE.BILAN",
            {
                "mode": "application" if apply_it else "simulation",
                "etat": state,
                "retenus": len(rows),
                "reintegres": done,
                "laisses": len(kept),
                "bons_appris": good1,
                "abus_appris": abuse1,
                "sauvegarde": copy,
            },
        )
    )
    events.emit(shown, MODE)
    if len(kept) > MAX_LISTED:
        sys.stderr.write(f"liste complète des laissés : {LIST_FILE}\n")
    return EXIT_INTERRUPTED if state == "interrompu" else events.EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
