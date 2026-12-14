# SPDX-License-Identifier: GPL-3.0-or-later
"""Review of the quarantine and of the editorial rejects: reading, decisions, batches and moderation actions.

The display layer shows what these functions return; it holds no query and no rule of its own.
"""

from __future__ import annotations

import os
import re
import sqlite3
from collections.abc import Callable, Iterable
from contextlib import closing
from dataclasses import dataclass, field

from . import config, security
from .announce import announcement_meta, stored_event
from .pubconfig import publication_settings
from .quarantine import (
    EDITORIAL_REASONS,
    QUARANTINE_SORTS,
    approval_blocker,
    lift_moderation,
    moderate_local,
    moderation_lock,
    quarantine_db,
    reintegrate_security,
    security_reintegrable,
    send_report,
    sync_security_quarantine,
)
from .rootops import admin_call
from .text import clean, ro

Reject = tuple  # (day, event_id, reason, title, reviewed)
Key = tuple  # (day, event_id, reason)

#: Reasons for which the author recorded with the event cannot be trusted (the signature or the identifier is wrong).
UNVERIFIED_AUTHOR_REASONS = ("Signature invalide", "Identifiant cryptographique incohérent")
_HEX64 = re.compile(r"[a-f0-9]{64}")


@dataclass
class RejectsData:
    """What the quarantine screens show: the sorted lines, the verified authors and the decisions already taken."""

    everything: list = field(default_factory=list)
    authors: dict = field(default_factory=dict)
    blocked: set = field(default_factory=set)
    approved: set = field(default_factory=set)
    hidden: int = 0
    unknown: int = 0
    alphabet_active: bool = False
    sync_error: str = (
        ""  # why the catalogue could not be read to refresh the quarantine; the local lines are still given
    )


def load_rejects(editorial: bool, sort_index: int = 0, sync: bool = True) -> RejectsData:
    """Reads the quarantine (security, or editorial rejects), sorted by ``QUARANTINE_SORTS[sort_index]``.

    ``sync`` first brings the security quarantine up to date from the service. The counts ``hidden`` and ``unknown``
    only concern the security quarantine and the alphabet filter.
    """
    data = RejectsData()
    if sync and not editorial:
        try:
            sync_security_quarantine()
        except (sqlite3.Error, OSError) as exc:
            data.sync_error = clean(str(exc))
    reasons = EDITORIAL_REASONS
    marks = ",".join("?" for _ in reasons)
    condition = f"reason {'IN' if editorial else 'NOT IN'} ({marks})"
    with closing(quarantine_db()) as db:
        if editorial:
            condition += " AND reason<>'Alphabet non sélectionné'"
        else:
            cfg = publication_settings()
            data.alphabet_active = cfg.get("alphabets") is not None or cfg.get("latin_only", True)
            data.hidden = db.execute(
                f"SELECT count(*) FROM rejects WHERE {condition} AND event_id IN "
                "(SELECT event_id FROM quarantine_scope WHERE state='filtered')",
                reasons,
            ).fetchone()[0]
            if data.alphabet_active:
                data.unknown = db.execute(
                    f"SELECT count(*) FROM rejects WHERE {condition} AND event_id NOT IN "
                    "(SELECT event_id FROM quarantine_scope WHERE state IN ('eligible','filtered'))",
                    reasons,
                ).fetchone()[0]
            condition += " AND event_id NOT IN (SELECT event_id FROM quarantine_scope WHERE state='filtered')"
        data.everything = db.execute(
            f"SELECT day,event_id,reason,title,reviewed FROM rejects WHERE {condition} LIMIT 50000", reasons
        ).fetchall()
        data.authors = dict(db.execute("SELECT event_id,author FROM quarantine_authors"))
        data.blocked = {row[0] for row in db.execute("SELECT event_id FROM blocked")}
        data.approved = set(db.execute("SELECT day,event_id,reason FROM approved"))
    key = QUARANTINE_SORTS[sort_index][1]
    data.everything.sort(key=lambda row: key(row, data.authors))
    return data


def verified_author(reason: str, authors: dict, ident: str) -> str:
    """Author recorded for an event, or empty when the reason makes it untrustworthy."""
    return "" if reason in UNVERIFIED_AUTHOR_REASONS else authors.get(ident, "")


def target_problem(action: str, ident: str, author: str) -> str:
    """Why a moderation action cannot target this line (empty when it can)."""
    if not _HEX64.fullmatch(ident):
        return "identifiant original indisponible"
    if action in ("q-ban", "q-report") and not _HEX64.fullmatch(author):
        return "auteur vérifié indisponible"
    return ""


def _apply_review(db: sqlite3.Connection, action: str, day: str, ident: str, reason: str) -> None:
    """Writes one decision of the editorial review in the open quarantine database."""
    if action == "q-approve":
        db.execute("INSERT OR IGNORE INTO approved VALUES(?,?,?)", (day, ident, reason))
        db.execute("UPDATE rejects SET reviewed=1 WHERE day=? AND event_id=? AND reason=?", (day, ident, reason))
    elif action == "q-revoke":
        db.execute("DELETE FROM approved WHERE day=? AND event_id=? AND reason=?", (day, ident, reason))
        db.execute("UPDATE rejects SET reviewed=0 WHERE day=? AND event_id=? AND reason=?", (day, ident, reason))
    elif action == "q-block":
        db.execute("INSERT OR IGNORE INTO blocked VALUES(?)", (ident,))
        db.execute("UPDATE rejects SET reviewed=1 WHERE event_id=?", (ident,))
    elif action == "q-unblock":
        db.execute("DELETE FROM blocked WHERE event_id=?", (ident,))
    else:
        db.execute(
            "UPDATE rejects SET reviewed=? WHERE day=? AND event_id=? AND reason=?",
            (int(action == "q-review"), day, ident, reason),
        )


def review_one(action: str, day: str, ident: str, reason: str, blocked: set, approved: set) -> str:
    """Applies one decision to a line; returns the refusal text, empty when it was applied."""
    with closing(quarantine_db()) as db, db:
        refusal = approval_blocker(action, reason, ident, ident in blocked, (day, ident, reason) in approved)
        if refusal:
            return refusal
        _apply_review(db, action, day, ident, reason)
    return ""


def review_batch(action: str, chosen: Iterable[Reject], blocked: set, approved: set) -> tuple[int, list[str]]:
    """Applies a decision to several lines in one transaction.

    ``blocked`` and ``approved`` are updated as lines are processed. Returns the number of lines processed and the
    refusals of the others.
    """
    done = 0
    refused: list[str] = []
    with closing(quarantine_db()) as db, db:
        for day, ident, reason, _title, _reviewed in chosen:
            why = approval_blocker(action, reason, ident, ident in blocked, (day, ident, reason) in approved)
            if why:
                refused.append(why)
                continue
            _apply_review(db, action, day, ident, reason)
            if action == "q-approve":
                approved.add((day, ident, reason))
            elif action == "q-revoke":
                approved.discard((day, ident, reason))
            elif action == "q-block":
                blocked.add(ident)
            elif action == "q-unblock":
                blocked.discard(ident)
            done += 1
    return done, refused


def run_moderation(
    action: str,
    ident: str,
    author: str,
    reason: str,
    report_type: str,
    progress: Callable[[str], None],
    learn: bool | None = None,
) -> str | None:
    """Runs one security action (reintegrate, delete, ban, report); returns the result text, None for another action.
    A reintegration requires the learning choice of the user (``learn`` True or False; None is refused)."""
    if action == "q-reintegrate":
        return reintegrate_security(ident, reason, learn)  # type: ignore[arg-type]
    if action in ("q-delete", "q-ban"):
        return moderate_local(ident, author, "ban" if action == "q-ban" else "delete", reason, progress)
    if action == "q-report":
        return send_report(author, ident, report_type, reason, progress)
    return None


def moderate_batch(
    action: str, chosen: list, authors: dict, progress: Callable[[str], None], learn: bool | None = None
) -> str:
    """Runs a security action on several lines; returns the summary (processed, ignored with the reasons, failed).
    The learning choice of a reintegration applies to each decision of the batch; one event is decided once."""
    done = 0
    decided: set = set()
    skipped: list[str] = []
    failed: list[str] = []
    for number, (_day, ident, reason, _title, _reviewed) in enumerate(chosen, 1):
        author = verified_author(reason, authors, ident)
        problem = target_problem(action, ident, author if action == "q-ban" else "")
        if problem:
            skipped.append(problem)
            continue
        if action == "q-reintegrate" and not security_reintegrable(reason):
            skipped.append("refus certain, pas un indice")
            continue
        if ident in decided:
            continue  # another motif of an event already decided in this batch
        decided.add(ident)
        progress(f"Opération groupée : {number}/{len(chosen)}…")
        try:
            run_moderation(action, ident, author, reason, "other", lambda _message: None, learn)
            done += 1
        except Exception as exc:  # noqa: BLE001 - any failure of one line must not stop the others
            failed.append(clean(str(exc))[:80])
    text = f"{done} ligne(s) traitée(s)."
    if skipped:
        text += f" {len(skipped)} ignorée(s) : " + " / ".join(dict.fromkeys(skipped)) + "."
    if failed:
        text += f" {len(failed)} en échec : " + " / ".join(dict.fromkeys(failed)) + "."
    return text


def valid_infohash(value: str) -> bool:
    """True when ``value`` is a 40-character hexadecimal infohash (lower case)."""
    return re.fullmatch(config.INFOHASH_RE, value) is not None


def lift_measure(action: str, target: str) -> None:
    """Lifts a local moderation measure: directly as root, otherwise through the fixed list of root operations."""
    if os.geteuid() == 0:
        with moderation_lock(), closing(security.connect()) as db:
            lift_moderation(db, action, target)
    else:
        admin_call("lift", {"action": action, "target": target}, timeout=120)


#: Fields of the indexed metadata kept when the signed event is no longer stored, in this order.
ORIGINAL_FIELDS = ("pubkey", "created_at", "category", "description", "tags")


def read_event_source(ident: str) -> tuple[dict | None, tuple | None]:
    """What is kept of an event: the signed event if stored, else the indexed metadata (``ORIGINAL_FIELDS``) or None."""
    with closing(ro(config.FACET_DB)) as db:
        kept = stored_event(db, ident)
        meta = announcement_meta(db, ident) if kept is None else None
    original = tuple(meta.get(key) for key in ORIGINAL_FIELDS) if meta else None
    return kept, original


__all__ = [
    "ORIGINAL_FIELDS",
    "UNVERIFIED_AUTHOR_REASONS",
    "RejectsData",
    "lift_measure",
    "load_rejects",
    "moderate_batch",
    "read_event_source",
    "review_batch",
    "review_one",
    "run_moderation",
    "target_problem",
    "valid_infohash",
    "verified_author",
]
