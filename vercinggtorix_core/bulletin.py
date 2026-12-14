# SPDX-License-Identifier: GPL-3.0-or-later
"""Daily bulletin of the aggregator: generation, checks before signing, signing and sending, editor identity."""

from __future__ import annotations

import json
import re
from collections import Counter
from contextlib import closing
from typing import Any

from . import config
from .identity import (
    SESSION_IDENTITY,
    generate_session,
    identity_error,
    nip49_crypt,
    provider_command,
    public_identity,
    verify_signed,
)
from .pubconfig import publication_settings, publication_urls, save_publication_settings
from .publication import (
    current_pubkey,
    relay_accepts,
    save_pending_publication,
    sign_announcement,
)
from .quarantine import (
    EDITORIAL_REASONS,
    bulletin_event,
    bulletin_nevent,
    bulletin_rows,
    quarantine_db,
    quarantine_store,
)
from .settings import publication_enabled, signing_ready
from .text import ro

#: Largest bulletin that is published, in bytes of its JSON form.
MAX_BULLETIN_BYTES = 60000
#: The editor identity of this session (empty when the user identity signs). Never written to a log or a file.
EDITOR_IDENTITY: dict = {}


def event_size(event: dict) -> int:
    """Size of an event in bytes, as sent."""
    return len(json.dumps(event, ensure_ascii=False).encode())


def generate_bulletin(day: str, families: tuple, latin: bool, include: str, exclude: str) -> tuple[dict, int, list]:
    """Builds the draft of a day: the event, the number of torrents, the editorial rejects (also kept for review)."""
    rejected: list = []
    with closing(quarantine_db()) as q:
        blocked = {row[0] for row in q.execute("SELECT event_id FROM blocked")}
        approved = set(q.execute("SELECT event_id,reason FROM approved WHERE day=?", (day,)))
    with closing(ro(config.FACET_DB)) as db:
        rows = bulletin_rows(
            db,
            day,
            families,
            latin,
            include,
            exclude,
            rejected,
            blocked,
            approved,
            publication_settings().get("alphabets"),
            global_scope=True,
        )
    rejected = [r for r in rejected if r["reason"] in EDITORIAL_REASONS]
    quarantine_store(day, rejected)
    event = bulletin_event(day, rows, publication_settings().get("bulletin_template"))
    return event, len(rows), rejected


def rejection_summary(rejected: list) -> str:
    """Counts of editorial rejects by reason, for the display."""
    counts = Counter(r["reason"] for r in rejected)
    return f"{len(rejected)} rejets éditoriaux — " + " · ".join(f"{k}: {v}" for k, v in sorted(counts.items()))


def draft_day(event: dict) -> str:
    """Day (UTC, ISO) a draft was generated for, from its ``d`` tag; empty when absent."""
    return next(
        (t[1][len("torrents-") :] for t in event.get("tags", []) if t[0] == "d" and t[1].startswith("torrents-")), ""
    )


def publication_ready() -> bool:
    """True when the service has validated signing and enabled publication."""
    return signing_ready() and publication_enabled()


def choose_identity() -> tuple[dict | None, str]:
    """The identity that signs: the editor identity, else the user identity. Returns it, or None and the reason."""
    if EDITOR_IDENTITY:
        return dict(EDITOR_IDENTITY), ""
    if publication_settings().get("bulletin_editor_enabled", False):
        return None, "Déverrouiller l’identité éditrice enregistrée."
    if current_pubkey():
        return dict(SESSION_IDENTITY, active=True, pubkey=current_pubkey()), ""
    return None, "Aucune identité utilisateur ou éditrice disponible."


def prepare_bulletin(draft: dict, content: str, relays_text: str) -> tuple[dict, list]:
    """Checks the edited bulletin and returns the event to sign and the relays; ValueError says what is wrong."""
    relays = publication_urls(relays_text, ("wss",))
    if not relays:
        raise ValueError("Choisir au moins un relais.")
    event = dict(draft, content=content)
    event["tags"] = [t for t in event["tags"] if t[0] != "e" or bulletin_nevent(t[1]) in event["content"]]
    count = sum(t[0] == "e" for t in event["tags"])
    event["tags"] = [["summary", f"{count} annonces référencées"] if t[0] == "summary" else t for t in event["tags"]]
    if not event["content"].strip():
        raise ValueError("Bulletin vide.")
    if re.search(r"(?<!\\)<\s*/?\s*[a-zA-Z!]", event["content"]):
        raise ValueError("HTML interdit dans le bulletin.")
    if event_size(event) > MAX_BULLETIN_BYTES:
        raise ValueError("Bulletin trop volumineux (>60 ko) : réduire la sélection avant publication.")
    return event, relays


def send_bulletin(event: dict, relays: list, identity: dict) -> tuple[list, Any]:
    """Signs the bulletin, keeps it for resending, and offers it to each relay.

    Returns the relays that accepted it and the secret that signed (the display may offer to keep it).
    """
    if identity.get("active"):
        secret = identity.get("remote") or identity.get("secret")
        public = identity["pubkey"]
    else:
        secret = identity["secret"]
        public = provider_command("key", "public", data=secret + "\n")
    signed = sign_announcement(event, secret, public)
    verify_signed(dict(event, created_at=signed["created_at"]), signed, public)
    accepted: list = []
    save_pending_publication(signed, relays, accepted, ("", ""))
    for relay in relays:
        try:
            if relay_accepts(signed, relay):
                accepted.append(relay)
        except Exception:  # noqa: BLE001 - a relay that fails stays in the list to resend
            pass
        save_pending_publication(signed, relays, accepted, ("", ""))
    return accepted, secret


def editor_identity_action(action: str, password: str, confirm: str, imported: str) -> str | None:
    """Runs one action of the editor identity screen.

    Returns the ncryptsec to copy for ``editor-export`` and None for the others. ValueError carries a message that may be
    shown as is (see ``editor_error_text``).
    """
    cfg = publication_settings()
    if action == "editor-user":
        cfg["bulletin_editor_enabled"] = False
        save_publication_settings(cfg)
        EDITOR_IDENTITY.clear()
        return None
    if action in ("editor-create", "editor-save", "editor-export") and (not password or password != confirm):
        raise ValueError("Confirmer une phrase secrète non vide.")
    if action in ("editor-new", "editor-create"):
        identity = generate_session()
    elif action in ("editor-load", "editor-unlock"):
        if action == "editor-unlock" and not cfg.get("bulletin_identity"):
            raise ValueError("Aucune identité éditrice enregistrée à déverrouiller.")
        if action == "editor-load" and not imported.strip():
            raise ValueError("Coller un ncryptsec à charger.")
        encrypted = (
            cfg.get("bulletin_identity", {}).get("encrypted", "") if action == "editor-unlock" else imported.strip()
        )
        secret = nip49_crypt(encrypted, password, False)
        identity = dict(secret=secret, npub=public_identity(secret))
        if action == "editor-unlock":
            if identity["npub"] != cfg["bulletin_identity"]["npub"]:
                raise ValueError("Identité incohérente.")
            identity["persistent"] = True
    else:
        if not EDITOR_IDENTITY:
            raise ValueError("Aucune identité éditrice active.")
        identity = dict(EDITOR_IDENTITY)
    if action in ("editor-create", "editor-save", "editor-export"):
        encrypted = nip49_crypt(identity["secret"], password, True)
        if action == "editor-export":
            return encrypted
        old = cfg.get("bulletin_identity")
        if old and old["npub"] != identity["npub"]:
            raise ValueError(
                "Une autre identité éditrice est enregistrée ; utiliser une identité éphémère ou l'exporter."
            )
        cfg["bulletin_identity"] = dict(encrypted=encrypted, npub=identity["npub"])
        identity["persistent"] = True
    cfg["bulletin_editor_enabled"] = bool(identity.get("persistent"))
    save_publication_settings(cfg)
    EDITOR_IDENTITY.clear()
    EDITOR_IDENTITY.update(identity)
    return None


def editor_error_text(exc: Exception) -> str:
    """Message shown for a failure of the editor identity: the cause, as for the other identity screens, without secret."""
    return "Identité : " + identity_error(exc)


__all__ = [
    "EDITOR_IDENTITY",
    "MAX_BULLETIN_BYTES",
    "choose_identity",
    "draft_day",
    "editor_error_text",
    "editor_identity_action",
    "event_size",
    "generate_bulletin",
    "prepare_bulletin",
    "publication_ready",
    "rejection_summary",
    "send_bulletin",
]
