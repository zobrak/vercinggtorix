# SPDX-License-Identifier: GPL-3.0-or-later
"""Root side of the interface: dispatcher of the sudo operations, maintenance of the catalogue, purge of backups."""

import json
import os
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import config, security
from .catalogue import SCRIPT_CHOICES, sanitize_catalogue
from .quarantine import (
    derogation_engine,
    lift_moderation,
    moderate_engine,
    moderation_lock,
    reintegrate_engine,
    security_reintegrable,
    unlearn_engine,
)
from .relays import relays_admin
from .rootops import admin_call, backups_kept
from .settings import settings_admin
from .text import clean, ro


def admin_main(operation: str) -> int:
    """Privileged entry point: `vercinggtorix --admin OPERATION`, run by root only."""

    def hex64(value: Any) -> bool:
        return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None

    try:
        if os.geteuid() != 0:
            raise PermissionError("Opération réservée à root.")
        if operation not in config.ADMIN_OPERATIONS:
            raise ValueError("Opération inconnue")
        raw = sys.stdin.read(65537)
        if len(raw) > 65536:
            raise ValueError("Paramètres trop volumineux.")
        data = json.loads(raw or "{}")
        if not isinstance(data, dict):
            raise ValueError("Paramètres invalides.")
        if operation in config.ADMIN_MAINTENANCE:
            if data:
                raise ValueError("Aucun paramètre attendu.")
            result: Any = maintenance(operation)
        elif operation == "moderate":
            if set(data) != {"event", "author", "action", "reason"}:
                raise ValueError("Paramètres invalides.")
            reason = data["reason"]
            target_ok = (
                (isinstance(data["event"], str) and re.fullmatch(config.INFOHASH_RE, data["event"]) is not None)
                if data["action"] == "hash"
                else hex64(data["event"])
            )
            if (
                data["action"] not in ("ban", "delete", "hash")
                or not target_ok
                or not isinstance(reason, str)
                or len(reason) > 512
            ):
                raise ValueError("Paramètres invalides.")
            author = data["author"] if hex64(data["author"]) else ""
            if data["action"] == "ban" and not author:
                raise ValueError("Auteur vérifié indisponible.")
            result = moderate_engine(data["event"], author, data["action"], clean(reason))
        elif operation == "alphabets":
            names = data.get("alphabets")
            if (
                set(data) != {"alphabets"}
                or not isinstance(names, list)
                or len(names) > len(SCRIPT_CHOICES)
                or any(n not in SCRIPT_CHOICES for n in names)
            ):
                raise ValueError("Paramètres invalides.")
            with closing(sqlite3.connect(config.FACET_DB, timeout=30)) as db, db:
                db.execute("DELETE FROM vcggtx_alphabets")
                db.executemany("INSERT OR IGNORE INTO vcggtx_alphabets VALUES(?)", ((n,) for n in names))
            result = True
        elif operation == "relays":
            result = relays_admin(data)
        elif operation == "settings":
            result = settings_admin(data)
        elif operation == "lift":
            target_ok = (
                (isinstance(data.get("target"), str) and re.fullmatch(config.INFOHASH_RE, data["target"]) is not None)
                if data.get("action") == "hash"
                else hex64(data.get("target"))
            )
            if set(data) != {"action", "target"} or data["action"] not in ("ban", "delete", "hash") or not target_ok:
                raise ValueError("Paramètres invalides.")
            with moderation_lock(), closing(security.connect()) as db:
                lift_moderation(db, data["action"], data["target"])
            result = True
        elif operation == "unlearn":
            if set(data) != {"decision"} or type(data["decision"]) is not int or data["decision"] <= 0:
                raise ValueError("Paramètre attendu : decision (numéro de décision).")
            result = unlearn_engine(data["decision"])
        elif operation == "derogation":
            if (
                set(data) != {"event", "rule", "justification", "lift"}
                or not hex64(data["event"])
                or not isinstance(data["rule"], str)
                or not isinstance(data["justification"], str)
                or len(data["justification"]) > 512
                or type(data["lift"]) is not bool
            ):
                raise ValueError("Paramètres attendus : event, rule, justification, lift.")
            result = derogation_engine(data["event"], data["rule"], clean(data["justification"]), data["lift"])
        else:
            if set(data) != {"event", "reason", "learn"}:
                raise ValueError("Paramètres attendus : event, reason et learn (choix d'apprentissage).")
            if not hex64(data["event"]):
                raise ValueError("Identifiant d'événement invalide (64 caractères hexadécimaux attendus).")
            if (
                not isinstance(data["reason"], str)
                or len(data["reason"]) > 512
                or not security_reintegrable(data["reason"])
            ):
                raise ValueError("Ce motif ne se réintègre pas : refus certain, pas un indice.")
            if type(data["learn"]) is not bool:
                raise ValueError("Choix d'apprentissage requis (oui ou non) : aucune valeur par défaut.")
            result = reintegrate_engine(data["event"], data["reason"], data["learn"])
        print(json.dumps({"ok": True, "result": result}))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": clean(str(exc))[:500] or type(exc).__name__}))
        return 1


def purge_backups(directory: Any, current: Any, keep: int | None = None) -> int:
    """Supprime les sauvegardes horodatées les plus anciennes ; jamais `current`."""
    keep = backups_kept() if keep is None else keep
    if keep <= 0:
        return 0
    files = sorted(
        p
        for p in Path(directory).iterdir()
        if re.fullmatch(r"catalogue-\d{8}-\d{6}-\d+\.db", p.name) and p.is_file() and not p.is_symlink()
    )
    removed = 0
    for old in files[: max(0, len(files) - keep)]:
        if old != Path(current):
            old.unlink()
            removed += 1
    return removed


def maintenance(operation: str) -> str:
    """Runs a maintenance operation of the catalogue (check, backup, compact, repair, facets, sanitize, reset...): directly as root, through the fixed list of root operations otherwise; returns the text to show."""
    if operation == "check":
        with closing(ro(config.FACET_DB)) as db:
            result = [r[0] for r in db.execute("PRAGMA integrity_check")]
            return "Intégrité : " + "; ".join(result[:10])
    if os.geteuid() != 0:
        return admin_call(operation)
    directory = Path("/var/backups/vercinggtorix")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    backup = directory / ("catalogue-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f") + ".db")
    stopped = False
    try:
        if operation not in ("backup", "check"):
            subprocess.run(["systemctl", "stop", "vercinggtorix.service"], check=True)
            stopped = True
        fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        try:
            with closing(ro(config.FACET_DB)) as source, closing(sqlite3.connect(backup)) as target:
                source.backup(target)
                if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError("Sauvegarde non intègre ; aucune modification.")
        except Exception:
            backup.unlink(missing_ok=True)
            raise
        purged = purge_backups(directory, backup)
        if operation == "backup":
            return "Sauvegarde : " + str(backup) + (f" ; {purged} anciennes supprimées" if purged else "")
        with closing(sqlite3.connect(config.FACET_DB, timeout=30)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            if operation == "compact":
                db.execute("VACUUM")
            elif operation == "repair":
                with db:
                    db.execute("REINDEX")
                    db.execute("INSERT INTO torrents_fts(torrents_fts) VALUES('rebuild')")
            elif operation == "facets":
                with db:
                    db.execute("DELETE FROM vcggtx_facet_state WHERE key='ready'")
                    db.execute("DELETE FROM vcggtx_facets")
                    db.execute("INSERT OR IGNORE INTO vcggtx_facet_dirty SELECT id FROM torrents")
            elif operation == "sanitize":
                security.attach(db, writable=True)
                with db:
                    count, registered, untracked = sanitize_catalogue(db)
                return (
                    f"{count} torrents supprimés ; {registered} nouveaux événements exclus ; "
                    f"{untracked} torrents sans ID Nostr exploitable (réindexation possible). Sauvegarde : {backup}"
                )
            elif operation == "clear-exclusions":
                security.attach(db, writable=True)
                with db:
                    count = db.execute("DELETE FROM sec.vcggtx_excluded_events").rowcount
                    # Registry consistency: 'delete' measures no longer have an exclusion behind them; their decisions
                    # are kept, marked lifted, with one decision of lift for the whole operation.
                    db.execute("DELETE FROM sec.vcggtx_moderation WHERE action='delete'")
                    if count:
                        lift = security.record_decision(
                            db,
                            "levee",
                            "event",
                            "*",
                            justification="Effacement de toutes les exclusions",
                            state="appliquee",
                        )
                        db.execute(
                            "UPDATE sec.vcggtx_decisions SET state='levee',related=? WHERE kind='sanction' AND target_type='event' AND state='active'",
                            (lift,),
                        )
                return f"{count} exclusions effacées. Sauvegarde : {backup}"
            elif operation == "reset":
                with db:
                    db.execute("DELETE FROM torrents")
                    # 0.29.5: the kept events go with their torrents (a trigger removes vcggtx_details).
                    if db.execute("SELECT 1 FROM sqlite_master WHERE name='vcggtx_announcements'").fetchone():
                        db.execute("DELETE FROM vcggtx_announcements")
                    db.execute("DELETE FROM vcggtx_facet_state WHERE key='ready'")
            elif operation != "history":
                raise ValueError("Opération inconnue")
        return "Opération terminée. Sauvegarde : " + str(backup)
    finally:
        if stopped:
            subprocess.run(["systemctl", "start", "vercinggtorix.service"], check=True)


__all__ = ["admin_main", "maintenance", "purge_backups"]
