# SPDX-License-Identifier: GPL-3.0-or-later
"""Quarantine, moderation and bulletin data: indicators, Bayesian learning, sanctions, exports, rows to display."""

import json
import os
import re
import sqlite3
from collections.abc import Callable
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import config, security
from .announce import parse_announcement, prose_fields, unpack_event
from .catalogue import alphabet_allowed, sanction_free
from .identity import NIP49_ALPHABET, nip49_bits, nip49_polymod, verify_signed
from .pubconfig import DEFAULT_PUB_RELAYS, publication_settings
from .publication import (
    current_pubkey,
    evict_sanctioned_local,
    key_for_author,
    relay_accepts,
    save_pending_publication,
    sign_announcement,
)
from .rootops import admin_call
from .text import clean, human_size, refusal_lines, ro

QUARANTINE_REINTEGRABLE = frozenset(
    (
        "Alphabet non sélectionné",
        "Catégorie non sélectionnée",
        "Titre recherché absent",
        "Mot-clé exclu",
        "Écritures mélangées dans un mot",
        "Lien de redirection (observation)",
    )
)


# N2 rejects local trackers, active markup and data URIs. Block length and redirect parameters are observations.
SECURITY_REINTEGRABLE = frozenset(("Écritures mélangées dans un mot", "Lien de redirection (observation)"))


STAT_REASON = "Hors norme : "


SEVERAL_REASON = "Cumul : "  # No longer produced since 0.33.7 (no cumul); read for older reasons.


def security_reintegrable(reason: str) -> bool:
    """Quarantine reasons the user may lift: the clues, which never decide
    alone."""
    return reason in SECURITY_REINTEGRABLE or reason.startswith((STAT_REASON, SEVERAL_REASON))


BAYES_GOOD, BAYES_ABUSE = "bon", "abus"


def bayes_words(title: Any) -> list:
    """Words of a title for the classifier, cut as the engine cuts them (security.words)."""
    return security.words(title)


def oversize_lines(path: str | Path | None = None) -> list:
    """Journal of the messages dropped for their size, newest first:
    (local date, relay, size, capped, identifier seen)."""
    try:
        with closing(ro(path or config.FACET_DB)) as db:
            return [
                tuple(r)
                for r in db.execute(
                    "SELECT datetime(at,'unixepoch','localtime'),relay,size,capped,event_id FROM sec.vcggtx_oversize ORDER BY at DESC,id DESC LIMIT 500"
                )
            ]
    except (sqlite3.Error, OSError):
        return []


def quarantine_severity(reason: str) -> tuple[str, str]:
    """Severity of a quarantine reason as (label, colour)."""
    if reason.startswith((STAT_REASON, SEVERAL_REASON)):
        return "À vérifier", "yellow"
    if reason in (
        "Alphabet non sélectionné",
        "Catégorie non sélectionnée",
        "Titre recherché absent",
        "Mot-clé exclu",
        "Doublon infohash",
    ):
        return "Éditorial", "cyan"
    if reason in (
        "Signature invalide",
        "Identifiant cryptographique incohérent",
        "Séquence de contrôle terminal",
        "Caractère de contrôle interdit",
    ):
        return "Élevée", "bold red"
    if reason in (
        "Unicode ou contrôle suspect",
        "Unicode invisible à vérifier",
        "Direction Unicode à vérifier",
        "Séparateur de ligne dans un champ structuré",
        "HTML/URL actif potentiel",
        "Injection HTML/URL suspecte",
        "Motif SQL suspect (heuristique)",
        "Écritures mélangées dans un mot",
    ):
        return "À vérifier", "yellow"
    return "Anomalie", "cyan"


def clue_parts(event: str) -> list:
    """Motifs recorded by the verdict of an event held in the quarantine, one line each: reason, rule, effect,
    field, measure and threshold compared (vcggtx_motifs). The exact element is not kept: nothing to highlight
    (second item empty)."""
    if not event:
        return []
    try:
        with closing(ro(config.FACET_DB)) as db:
            rows = db.execute(
                """SELECT m.rule,m.field,m.measure,m.threshold,m.effect,m.reason FROM sec.vcggtx_quarantine q
                JOIN sec.vcggtx_motifs m ON m.passage_id=q.passage_id WHERE q.event_id=? ORDER BY m.rule,m.field""",
                (event,),
            ).fetchall()
    except (sqlite3.Error, OSError):
        return []
    parts = []
    for rule, field_name, measure, threshold, effect, reason in rows:
        text = f"{reason} (règle {rule}, effet : {effect}"
        if field_name:
            text += f", champ : {field_name}"
        if measure is not None:
            text += f", mesure : {measure:g}"
        if threshold is not None:
            text += f", seuil : {threshold:g}"
        parts.append((clean(text + ")"), ""))
    return parts


def clue_lines(event: str) -> str:
    """Factual lines of the detail of a quarantined event, as plain text."""
    return "\n".join(t for t, _ in clue_parts(event))


def highlight_pieces(text: Any, event: str) -> None:
    """Mark in the event view each element that raises a clue."""
    plain = text.plain
    for _, piece in clue_parts(event):
        if not piece:
            continue
        shown = clean(json.dumps(piece, ensure_ascii=False)[1:-1])
        start = 0
        while shown and (i := plain.find(shown, start)) >= 0:
            text.stylize("black on yellow", i, i + len(shown))
            start = i + len(shown)


def security_explanation(reason: str, value: str, event: str | None = None) -> str:
    """Plain-language explanation of a security reason for a given value."""
    if reason == "Séquence de contrôle terminal":
        return "Contrôle terminal : peut déclencher une commande d'affichage si non neutralisé."
    if reason == "Unicode invisible à vérifier" and r"\u200b" in value:
        return "U+200B : espace sans largeur, autorisé dans les descriptions ; dans un identifiant ou nom structuré, vérifier le contexte."
    if reason == "Unicode invisible à vérifier" and r"\u200c" in value:
        return "U+200C : séparateur sans largeur (ZWNJ). Légitime dans certaines écritures ; répétition dans un titre latin à examiner."
    if reason == "Direction Unicode à vérifier":
        return "Commande de direction Unicode : peut changer l'ordre visuel du texte."
    if reason == "Séparateur de ligne dans un champ structuré":
        return "Saut de ligne ou tabulation dans un champ structuré : peut fausser la lecture du nom ou du chemin. Pas une preuve de malveillance."
    if reason == "Caractère de contrôle interdit":
        if any(x in value for x in (r"\x0a", r"\x0d", r"\x09")):
            return "Saut de ligne/tabulation dans l'extrait : normal en prose, inhabituel dans un nom de fichier. Vérifier le champ ; ne pas bannir sur ce seul indice."
        return "Contrôle non imprimable interdit dans le champ analysé."
    if reason == "Motif SQL suspect (heuristique)":
        return "Motif ressemblant à une instruction SQL ; ce n'est pas une preuve d'injection."
    if reason == "Écritures mélangées dans un mot":
        return "Un mot du titre mêle des lettres de plusieurs alphabets (par exemple latin et cyrillique) : forme habituelle d'un nom sosie (UTS #39). Faux positif possible : réintégrer."
    if reason == "Lien de redirection (observation)":
        return "Un lien porte, dans un paramètre, une autre adresse complète (redirection possible) : observation sans effet sur la destination."
    if reason.startswith((STAT_REASON, SEVERAL_REASON)):
        return clue_lines(event or "") or "Détail non conservé."
    if reason in ("HTML/URL actif potentiel", "Injection HTML/URL suspecte"):
        return "Élément actif (balise active, gestionnaire d'événement ou schéma dangereux) : rejet en N2, sans laissez-passer."
    if reason == "Données incorporées (URI data:)":
        return "Données incorporées par une URI data: : rejet en N2, sans laissez-passer."
    if reason == "Unicode ou contrôle suspect":
        return "Ancien contrôle générique : le déclencheur exact n'a pas été conservé."
    return "Anomalie détectée par le moteur ; vérifier le contexte."


def evict_events(db: sqlite3.Connection, event_ids: Any) -> int:
    """Take events out of the user space. Only these events leave: the other announcements of the same torrent
    stay, and the torrent row goes only when none is left. The moderation history keeps no content, only what
    identifies the object (see vcggtx_moderation and vcggtx_moderation_members). Returns the number of events removed."""
    tids = set()
    count = 0
    for ev in dict.fromkeys(event_ids):
        up = db.execute("SELECT torrent_id FROM torrent_uploads WHERE nostr_event_id=?", (ev,)).fetchone()
        ann = db.execute("SELECT 1 FROM vcggtx_announcements WHERE event_id=?", (ev,)).fetchone()
        if up is None and ann is None:
            continue
        if up:
            tids.add(up[0])
        db.execute("DELETE FROM torrent_uploads WHERE nostr_event_id=?", (ev,))
        db.execute("DELETE FROM vcggtx_announcements WHERE event_id=?", (ev,))  # its details go with it
        count += 1
    for tid in tids:
        db.execute(
            "DELETE FROM torrents WHERE id=? AND NOT EXISTS(SELECT 1 FROM torrent_uploads WHERE torrent_id=?)",
            (tid, tid),
        )
    restore_torrents(db, tids)
    return count


def better_category(stored: int, found: int) -> bool:
    """Same rule as the service (nostr.BetterCategory): a more precise category replaces a less precise one, and a
    film family gives way to a series (5xxx)."""

    def rank(code: int) -> int:
        return 0 if code // 1000 == 8 or code < 1000 or code > 8999 else 1 if code % 1000 == 0 else 2

    return stored != found and (rank(found) > rank(stored) or (stored == 2000 and found // 1000 == 5))


ENRICHED_COLUMNS = ("title", "year", "tmdb_id", "imdb_id", "poster_url", "backdrop_url", "overview", "genres", "rating")


def restore_torrents(db: sqlite3.Connection, torrent_ids: Any) -> None:
    """Data a torrent row derives from its announcements, taken again from the announcements still admitted, after
    some of them left (eviction of an author or of an event, info hash shared): name and size (most recent
    announcement, the rule the service applies after a NIP-09 deletion), category (the service's rule over the
    remaining ones, then the most recent explicit Newznab code), uploader counts, dates of publication, keywords,
    media identifiers and non-Latin mark; the facets are emptied and queued, the service computes them again. The
    enriched fields (TMDB) were looked up from a name that may be the one of the evicted announcement: emptied when
    the name changes. Signed events are not touched; nothing else of the catalogue is examined."""
    for tid in dict.fromkeys(torrent_ids):
        current = db.execute("SELECT name FROM torrents WHERE id=?", (tid,)).fetchone()
        rows = db.execute(
            """SELECT a.created_at,a.category,a.explicit,d.raw FROM torrent_uploads u
            JOIN vcggtx_announcements a ON a.event_id=u.nostr_event_id
            LEFT JOIN vcggtx_details d ON d.event_id=a.event_id
            WHERE u.torrent_id=? ORDER BY a.created_at ASC,a.event_id ASC""",
            (tid,),
        ).fetchall()
        if current is None or not rows:
            continue  # torrent gone, or older rows without any announcement: nothing to take again
        parsed = [parse_announcement(e) if (e := unpack_event(raw)) else None for _c, _k, _x, raw in rows]
        source = next((p for p in reversed(parsed) if p is not None), None)
        category = rows[0][1]
        for _c, found, _x, _r in rows[1:]:
            if better_category(category, found):
                category = found
        explicit = [k for _c, k, x, _r in rows if x == 1 and 1000 <= k <= 8999]
        category = explicit[-1] if explicit else category
        name = source["name"] if source else current[0]
        size = source["size"] if source else None
        enriched = ",".join(f"{c}=NULL" for c in ENRICHED_COLUMNS) + "," if name != current[0] else ""
        db.execute(
            f"""UPDATE torrents SET name=?,size=COALESCE(?,size),category=?,{enriched}
            upload_count=(SELECT COUNT(DISTINCT uploader_npub) FROM torrent_uploads WHERE torrent_id=?),
            trust_score=10*(SELECT COUNT(DISTINCT uploader_npub) FROM torrent_uploads WHERE torrent_id=?),
            updated_at=CURRENT_TIMESTAMP WHERE id=?""",
            (name, size, category, tid, tid, tid),
        )
        dates = [c for c, _k, _x, _r in rows if c > 0]
        db.execute("DELETE FROM vcggtx_publications WHERE id=?", (tid,))
        if dates:
            db.execute(
                "INSERT INTO vcggtx_publications(id,first_at,last_at) VALUES(?,?,?)", (tid, min(dates), max(dates))
            )
        # Keywords: those of the last announcement that gives some (the service keeps the last non-empty set).
        tags = next(
            (
                p["content_tags"] + p["category_path"]
                for p in reversed(parsed)
                if p and (p["content_tags"] or p["category_path"])
            ),
            [],
        )
        db.execute("UPDATE vcggtx_facet_metadata SET tags=? WHERE id=?", (" ".join(tags), tid))
        db.execute("DELETE FROM vcggtx_media_ids WHERE id=?", (tid,))
        db.executemany(
            "INSERT OR IGNORE INTO vcggtx_media_ids(id,identifier) VALUES(?,?)",
            {
                (tid, t.strip())
                for p in parsed
                if p
                for t in p["content_tags"]
                if t.strip().startswith(("imdb:", "tmdb:"))
            },
        )
        db.execute("DELETE FROM torrents_nonlatin WHERE torrent_id=?", (tid,))
        if not alphabet_allowed(name, ("Latin",)):
            db.execute("INSERT OR IGNORE INTO torrents_nonlatin(torrent_id) VALUES(?)", (tid,))
        db.execute("DELETE FROM vcggtx_facets WHERE id=?", (tid,))
        db.execute("INSERT OR IGNORE INTO vcggtx_facet_dirty(id) VALUES(?)", (tid,))


#: Target of each measure: a banned author, an excluded event, a banned info hash.
TARGET_TYPES = {"ban": "author", "delete": "event", "hash": "hash"}


def moderation_targets(db: sqlite3.Connection, action: str, target: str) -> list:
    """Events a sanction reaches, in the catalogue and in the quarantine (connection to both databases)."""
    if action == "ban":
        query = """SELECT event_id FROM vcggtx_announcements WHERE pubkey=?
            UNION SELECT nostr_event_id FROM torrent_uploads WHERE uploader_npub=?
            UNION SELECT event_id FROM sec.vcggtx_quarantine WHERE pubkey=?"""
        args: tuple = (target, target, target)
    elif action == "hash":
        query = """SELECT u.nostr_event_id FROM torrent_uploads u JOIN torrents t ON t.id=u.torrent_id WHERE t.info_hash=?
            UNION SELECT event_id FROM sec.vcggtx_quarantine WHERE info_hash=?"""
        args = (target, target)
    else:
        return [target]
    return [r[0] for r in db.execute(query, args)]


def run_operations(db: sqlite3.Connection) -> int:
    """Purges still to do (vcggtx_operations), oldest first: the events of the target leave the catalogue and the
    quarantine, then the operation is marked done, in a second transaction. SQLite in WAL mode does not commit two
    files atomically: after an interruption, the purge is replayed, without effect on what is already removed.
    It never creates nor changes a decision. Returns the number of events removed."""
    removed = 0
    actions = {v: k for k, v in TARGET_TYPES.items()}
    pending = db.execute(
        "SELECT id,target_type,target FROM sec.vcggtx_operations WHERE state='attente' AND action='purge' ORDER BY id"
    ).fetchall()
    for op_id, target_type, target in pending:
        column = {"author": "pubkey", "event": "event_id", "hash": "info_hash"}[target_type]
        db.execute("BEGIN IMMEDIATE")
        try:
            removed += evict_events(db, moderation_targets(db, actions[target_type], target))
            if target_type == "hash":
                db.execute("DELETE FROM torrents WHERE info_hash=?", (target,))  # a torrent row without announcement
            removed += db.execute(f"DELETE FROM sec.vcggtx_quarantine WHERE {column}=?", (target,)).rowcount
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("UPDATE sec.vcggtx_operations SET state='terminee',done_at=unixepoch() WHERE id=?", (op_id,))
    return removed


def moderation_sql(db: sqlite3.Connection, event: str, author: str, action: str, reason: str = "") -> int:
    """Sanction N1 decided by the user (ban an author, exclude an event, exclude an info hash), in a connection to
    both databases (security.connect). One transaction of the security database records the sanction, its
    decision, its contribution to the classifier (one per decision, from the event the user acted on) and the
    purge to do; the purge of the catalogue and of the quarantine follows (run_operations). Until it is done, the
    engine and every output treat the target as sanctioned. A sanction already active is not recorded twice.
    Returns the number of events removed."""
    if action not in TARGET_TYPES:
        raise ValueError("Mesure inconnue.")
    if action == "hash":
        if not re.fullmatch(config.INFOHASH_RE, event):
            raise ValueError("Infohash invalide : 40 caractères hexadécimaux en minuscules attendus.")
        target, reference = event, ""
    else:
        if not re.fullmatch(r"[a-f0-9]{64}", event):
            raise ValueError("Identifiant original indisponible.")
        if action == "ban" and not re.fullmatch(r"[a-f0-9]{64}", author):
            raise ValueError("Auteur vérifié indisponible.")
        target, reference = (author if action == "ban" else event), event
    target_type = TARGET_TYPES[action]
    db.execute("BEGIN IMMEDIATE")
    try:
        active = db.execute(
            "SELECT id FROM sec.vcggtx_decisions WHERE kind='sanction' AND state='active' AND target_type=? AND target=?",
            (target_type, target),
        ).fetchone()
        if active:
            decision = active[0]
        else:
            decision = security.record_decision(
                db, "sanction", target_type, target, event_ref=reference, justification=reason, state="active"
            )
            # The user's sanctions feed the classifier (protocol, decided). The event is read before it is purged.
            if reference:
                security.learn(db, decision, "sanction", reference, security.ABUSE)
        if action == "ban":
            db.execute("INSERT OR IGNORE INTO sec.vcggtx_banned_authors VALUES(?)", (target,))
        elif action == "delete":
            db.execute("INSERT OR IGNORE INTO sec.vcggtx_excluded_events(event_id) VALUES(?)", (target,))
        else:
            db.execute("INSERT OR IGNORE INTO sec.vcggtx_banned_hashes VALUES(?)", (target,))
        db.execute(
            "INSERT OR IGNORE INTO sec.vcggtx_moderation(action,target,author,reason) VALUES(?,?,?,?)",
            (action, target, "" if action == "hash" else author, reason),
        )
        if action != "delete":
            key = target if action == "ban" else "hash:" + target
            db.executemany(
                "INSERT OR IGNORE INTO sec.vcggtx_moderation_members VALUES(?,?)",
                ((key, e) for e in moderation_targets(db, action, target)),
            )
        if not db.execute(
            "SELECT 1 FROM sec.vcggtx_operations WHERE state='attente' AND action='purge' AND target_type=? AND target=?",
            (target_type, target),
        ).fetchone():
            db.execute(
                "INSERT INTO sec.vcggtx_operations(action,target_type,target,decision_id) VALUES('purge',?,?,?)",
                (target_type, target, decision),
            )
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise
    return run_operations(db)


def moderate_engine(event: str, author: str, action: str, reason: str = "") -> Any:
    """Privileged part of a moderation (root): lock, sanction, purge (an unfinished purge is replayed first)."""
    with moderation_lock(), closing(security.connect()) as db:
        db.execute("PRAGMA foreign_keys=ON")
        run_operations(db)
        return moderation_sql(db, event, author, action, reason)


def resume_purges(mode: str = "kv") -> int:
    """Start of the service (unit vercinggtorix.service, ExecStartPre, service account, no other right): replays the
    purges an interruption left unfinished, with the lock and the purge of the moderation (moderation_lock,
    run_operations). Idempotent: a purge already done is not replayed, an event already removed is not counted.
    Without security database (first start), nothing to replay. A failure is written to the journal (OP.BILAN,
    state ECHEC) and returns 1; the unit lets the service start anyway, and the reads of the targets stay blocked
    (SANCTION_FREE: the operation stays « attente »)."""
    from . import events

    try:
        if not security.security_path().is_file():
            removed, detail = 0, "base de sécurité absente : rien à reprendre"
        else:
            with moderation_lock(), closing(security.connect()) as db:
                db.execute("PRAGMA foreign_keys=ON")
                pending = db.execute(
                    "SELECT count(*) FROM sec.vcggtx_operations WHERE state='attente' AND action='purge'"
                ).fetchone()[0]
                removed = run_operations(db)
            detail = f"{pending} purge(s) en attente reprise(s), {removed} événement(s) retiré(s)"
    except Exception as exc:  # the journal says why; the reads stay blocked
        events.emit(
            [
                (
                    "OP.BILAN",
                    {
                        "operation": "reprise-purges",
                        "etat": "ECHEC",
                        "detail": clean(str(exc))[:300] + " ; lectures des cibles bloquées jusqu'à la reprise",
                    },
                )
            ],
            mode,
        )
        return 1
    events.emit([("OP.BILAN", {"operation": "reprise-purges", "etat": "OK", "detail": detail})], mode)
    return 0


@contextmanager
def moderation_lock() -> Any:
    """Exclusive lock of the moderation operations (10 s at most), beside the catalogue."""
    import fcntl
    import time

    fd = os.open(str(config.FACET_DB) + ".moderation.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        until = time.monotonic() + 10
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= until:
                    raise RuntimeError("Moteur occupé : aucune modification. Réessayer.") from None
                time.sleep(0.05)
        yield
    finally:
        os.close(fd)


REPORT_TYPES = ("spam", "malware", "other")  # the types offered by the quarantine screen (NIP-56 defines more)


def send_report(
    author: str, ident: str, typ: str, reason: str, progress: Callable[[str], Any] = lambda message: None
) -> str:
    """NIP-56 report (kind 1984) of an author and an event, signed with the identity in use and sent to the
    broadcast relays; the exact result is returned, success or not."""
    if not re.fullmatch(r"[a-f0-9]{64}", author) or not re.fullmatch(r"[a-f0-9]{64}", ident):
        raise ValueError("Auteur ou identifiant non vérifié.")
    if typ not in REPORT_TYPES:
        raise ValueError("Type de signalement inconnu : " + clean(str(typ)))
    progress("Signature du signalement…")
    pub = current_pubkey()
    if not pub:
        raise ValueError("Aucune identité active : en choisir une (F8) avant de signaler.")
    key = key_for_author(pub, "")
    ev = {"kind": 1984, "content": reason, "tags": [["p", author], ["e", ident, typ]]}
    signed = sign_announcement(ev, key, pub)
    verify_signed(dict(ev, created_at=signed["created_at"]), signed, pub)
    relays = (publication_settings().get("relays") or {}).get("diffusion") or DEFAULT_PUB_RELAYS["diffusion"]
    accepted: list = []
    save_pending_publication(signed, relays, accepted, ("", ""))
    for i, relay in enumerate(relays, 1):
        progress(f"Relais {i}/{len(relays)} : {clean(relay)}")
        try:
            if relay_accepts(signed, relay):
                accepted.append(relay)
        except Exception:
            pass
        save_pending_publication(signed, relays, accepted, ("", ""))
    return f"Signalement : {len(accepted)}/{len(relays)} relais confirmés."


def quarantine_siblings(db: sqlite3.Connection, event: str) -> int:
    """Other announcements of the same info hash that stay in the quarantine after this one leaves: each has its
    own verdict."""
    try:
        return db.execute(
            """SELECT count(*) FROM sec.vcggtx_quarantine q JOIN sec.vcggtx_quarantine o
            ON o.info_hash=q.info_hash AND o.event_id<>q.event_id WHERE q.event_id=? AND o.state='attente'""",
            (event,),
        ).fetchone()[0]
    except sqlite3.Error:
        return 0


def moderation_outcome(action: str, n: int, siblings: int = 0) -> str:
    """Exact result of a sanction, success or not."""
    if n == 0:
        return "Rien n'a été supprimé : cet événement n'est plus dans les bases (déjà supprimé). La sanction reste enregistrée : il ne reviendra pas."
    text = f"{n} événement exclu et supprimé des bases." if n == 1 else f"{n} événements exclus et supprimés des bases."
    if siblings > 0:
        text += f" {siblings} autre(s) annonce(s) du même infohash restent en quarantaine : chacune a son propre verdict et se traite à son tour."
    return text


def moderate_local(
    event: str, author: str, action: str, reason: str = "", progress: Callable[[str], Any] = lambda message: None
) -> str:
    """Runs a moderation measure on this machine (as root directly, otherwise through the root operation); returns the text to show."""
    progress("Exclusion et suppression locale (verrou d'indexation : 10 s maximum)…")
    try:
        with closing(ro(config.FACET_DB)) as main:
            siblings = quarantine_siblings(main, event) if action == "delete" else 0
    except (sqlite3.Error, OSError):
        siblings = 0
    if os.geteuid() == 0:
        n = moderate_engine(event, author, action, reason)
    else:
        n = admin_call(
            "moderate",
            {
                "event": event,
                "author": author if re.fullmatch(r"[a-f0-9]{64}", str(author)) else "",
                "action": action,
                "reason": str(reason)[:512],
            },
            timeout=120,
        )
    if type(n) is not int:
        raise RuntimeError("Réponse inattendue de l'opération root.")
    progress(f"Transaction validée : {n} événements exclus. Actualisation de la liste…")
    try:
        with closing(quarantine_db()) as db, db:
            db.execute("PRAGMA busy_timeout=3000")
            if action == "ban":
                db.execute(
                    "DELETE FROM rejects WHERE event_id IN (SELECT event_id FROM quarantine_authors WHERE author=?)",
                    (author,),
                )
            elif action == "delete":
                db.execute("DELETE FROM rejects WHERE event_id=?", (event,))
            elif action == "hash":
                with closing(ro(config.FACET_DB)) as main:
                    removed = [
                        r[0]
                        for r in main.execute(
                            "SELECT event_id FROM vcggtx_moderation_members WHERE author=?", ("hash:" + event,)
                        )
                    ]
                db.executemany("DELETE FROM rejects WHERE event_id=?", ((e,) for e in removed))
        evicted = evict_sanctioned_local()
        evict_sanctioned_rejects()
    except Exception as exc:
        return f"{moderation_outcome(action, n, siblings)} Actualisation locale impossible : {clean(str(exc))}."
    local = sum(evicted.values())
    return moderation_outcome(action, n, siblings) + (
        f" Espace local : {evicted['reprises']} reprise(s), {evicted['brouillons']} brouillon(s), {evicted['journal']} ligne(s) du journal retirées."
        if local
        else ""
    )


def lift_moderation(db: sqlite3.Connection, action: str, target: str) -> None:
    """Lifts one sanction (connection to both databases, security.connect): the other sanctions stay active, a new
    admission becomes possible, nothing deleted is restored. The decision of the sanction is kept, marked lifted
    and linked to the decision of the lift. Its contribution to the classifier is not cancelled here (separate
    decision: unlearn_engine)."""
    if action not in TARGET_TYPES:
        raise ValueError("Mesure inconnue.")
    run_operations(db)  # a purge not finished is completed first: it must not reach a later admission
    target_type = TARGET_TYPES[action]
    db.execute("BEGIN IMMEDIATE")
    try:
        if action == "ban":
            db.execute("DELETE FROM sec.vcggtx_banned_authors WHERE pubkey=?", (target,))
            db.execute("DELETE FROM sec.vcggtx_moderation_members WHERE author=?", (target,))
        elif action == "delete":
            db.execute("DELETE FROM sec.vcggtx_excluded_events WHERE event_id=?", (target,))
        else:
            db.execute("DELETE FROM sec.vcggtx_banned_hashes WHERE info_hash=?", (target,))
            db.execute("DELETE FROM sec.vcggtx_moderation_members WHERE author=?", ("hash:" + target,))
        db.execute("DELETE FROM sec.vcggtx_moderation WHERE action=? AND target=?", (action, target))
        active = db.execute(
            "SELECT id FROM sec.vcggtx_decisions WHERE kind='sanction' AND state='active' AND target_type=? AND target=?",
            (target_type, target),
        ).fetchone()
        lift = security.record_decision(
            db, "levee", target_type, target, related=active[0] if active else None, state="appliquee"
        )
        if active:
            db.execute("UPDATE sec.vcggtx_decisions SET state='levee',related=? WHERE id=?", (lift, active[0]))
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise


def moderation_rows() -> list:
    """Active local measures: (action, target, author, reason, date)."""
    with closing(ro(config.FACET_DB)) as db:
        return db.execute("""SELECT action,target,author,reason,datetime(created_at,'unixepoch') FROM sec.vcggtx_moderation
          UNION ALL SELECT 'ban',pubkey,pubkey,'Mesure sans registre','' FROM sec.vcggtx_banned_authors WHERE pubkey NOT IN (SELECT target FROM sec.vcggtx_moderation WHERE action='ban')
          UNION ALL SELECT 'delete',event_id,'','Exclusion sans registre',datetime(excluded_at,'unixepoch') FROM sec.vcggtx_excluded_events WHERE event_id NOT IN (SELECT target FROM sec.vcggtx_moderation WHERE action='delete')
          ORDER BY 1,2""").fetchall()


DECISION_KINDS = {
    "sanction": "Sanction",
    "levee": "Levée",
    "reintegration": "Réintégration",
    "derogation": "Laissez-passer",
    "annulation": "Annulation d'apprentissage",
}


def decision_rows() -> list:
    """Journal of the decisions of the user, newest first: (number, date, decision, target type, target, reference
    event, rule, justification, learning choice, state, result, contribution to the classifier)."""
    with closing(ro(config.FACET_DB)) as db:
        rows = db.execute("""SELECT d.id,datetime(d.at,'unixepoch'),d.kind,d.target_type,d.target,d.event_ref,d.rule,
            d.justification,d.learn,d.state,d.outcome,COALESCE(l.state,'')
            FROM sec.vcggtx_decisions d LEFT JOIN sec.vcggtx_learning l ON l.decision_id=d.id
            ORDER BY d.id DESC LIMIT 5000""").fetchall()
    return [
        (
            ident,
            at,
            DECISION_KINDS.get(kind, kind),
            target_type,
            target,
            ref,
            rule,
            justification,
            "sans objet" if learn is None else ("oui" if learn else "non"),
            state,
            outcome,
            {"appliquee": "appliquée", "annulee": "annulée"}.get(contribution, "aucune"),
        )
        for ident, at, kind, target_type, target, ref, rule, justification, learn, state, outcome, contribution in rows
    ]


def quarantine_reasons(db: sqlite3.Connection, event: str) -> list:
    """Reasons of the motifs that sent an event to the quarantine."""
    return [
        r[0]
        for r in db.execute(
            """SELECT m.reason FROM sec.vcggtx_quarantine q JOIN sec.vcggtx_motifs m ON m.passage_id=q.passage_id
            WHERE q.event_id=? AND m.effect='quarantaine' ORDER BY m.rule""",
            (event,),
        )
    ]


def reintegrate_engine(event: str, reason: str, learn: bool) -> int:
    """Privileged part of a reintegration (root): the decision of the user, with its learning choice (required, no
    default value), and the release asked of the service, which checks the active sanctions and the preferences
    before it admits the event into the catalogue. Returns the decision number."""
    if not isinstance(learn, bool):
        raise ValueError("Choix d'apprentissage requis (oui ou non) : aucune valeur par défaut.")
    with closing(security.connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            row = db.execute("SELECT state FROM sec.vcggtx_quarantine WHERE event_id=?", (event,)).fetchone()
            if row is None:
                raise ValueError("Événement absent de la quarantaine (déjà traité ou supprimé).")
            if row[0] != "attente":
                raise ValueError("Réintégration déjà demandée : le service l'applique.")
            reasons = quarantine_reasons(db, event)
            if reason not in reasons:
                raise ValueError("Ce motif n'est pas celui de cet événement.")
            if not all(security_reintegrable(r) for r in reasons):
                raise ValueError("Réintégration impossible : un motif est un refus certain, pas un doute.")
            decision = security.record_decision(
                db, "reintegration", "event", event, event_ref=event, justification=reason, learn=learn, state="attente"
            )
            if learn:
                security.learn(db, decision, "reintegration", event, security.GOOD)
            db.execute(
                "UPDATE sec.vcggtx_quarantine SET state='liberation',decision_id=? WHERE event_id=?", (decision, event)
            )
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
    return decision


def unlearn_engine(decision: int) -> bool:
    """Privileged part of the cancellation of a contribution to the classifier (root): the counts of the decision
    are taken back and the cancellation is recorded as a decision. False when nothing was applied."""
    with closing(security.connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            done = security.unlearn(db, decision)
            if done:
                security.record_decision(
                    db, "annulation", "decision", str(decision), related=decision, state="appliquee"
                )
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
    return done


def rejected_passages(limit: int = 500) -> list:
    """Events rejected by a rule of N3 (traces of the security database), newest first: (event, author, rule,
    reason, field, last seen, receptions, laissez-passer granted). The identity comes from the trace: nothing of
    the rejected content is kept."""
    with closing(ro(config.FACET_DB)) as db:
        return db.execute(
            """SELECT p.event_id,p.pubkey,m.rule,m.reason,m.field,datetime(p.last_at,'unixepoch'),p.count,
            EXISTS(SELECT 1 FROM sec.vcggtx_derogations g WHERE g.event_id=p.event_id AND g.rule=m.rule)
            FROM sec.vcggtx_passages p JOIN sec.vcggtx_motifs m ON m.passage_id=p.id
            WHERE p.outcome='rejet' AND p.level='N3' AND p.verified=1 AND m.effect='rejet'
            ORDER BY p.last_at DESC,p.id DESC LIMIT ?""",
            (limit,),
        ).fetchall()


def derogation_engine(event: str, rule: str, justification: str = "", lift: bool = False) -> int:
    """Privileged part of a laissez-passer (root): for one event and one rule of N3 that rejected it, identified
    from the trace; every other check still applies at its next reception. No learning choice (laissez-passer).
    lift withdraws it. Returns the decision number."""
    if not re.fullmatch(r"[a-f0-9]{64}", event) or not re.fullmatch(r"N3\.[a-z0-9_-]{1,40}", rule):
        raise ValueError("Laissez-passer : événement et règle N3 attendus.")
    with closing(security.connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            if lift:
                active = db.execute(
                    "SELECT decision_id FROM sec.vcggtx_derogations WHERE event_id=? AND rule=?", (event, rule)
                ).fetchone()
                if not active:
                    raise ValueError("Aucun laissez-passer pour cet événement et cette règle.")
                db.execute("DELETE FROM sec.vcggtx_derogations WHERE event_id=? AND rule=?", (event, rule))
                decision = security.record_decision(
                    db, "levee", "event", event, rule=rule, related=active[0], state="appliquee"
                )
                db.execute("UPDATE sec.vcggtx_decisions SET state='levee',related=? WHERE id=?", (decision, active[0]))
            else:
                traced = db.execute(
                    """SELECT 1 FROM sec.vcggtx_passages p JOIN sec.vcggtx_motifs m ON m.passage_id=p.id
                    WHERE p.event_id=? AND p.outcome='rejet' AND p.verified=1 AND m.rule=? AND m.effect='rejet'""",
                    (event, rule),
                ).fetchone()
                if not traced:
                    raise ValueError("Aucune trace de rejet de cet événement par cette règle : identité non établie.")
                if db.execute(
                    "SELECT 1 FROM sec.vcggtx_derogations WHERE event_id=? AND rule=?", (event, rule)
                ).fetchone():
                    raise ValueError("Laissez-passer déjà accordé.")
                decision = security.record_decision(
                    db, "derogation", "event", event, event_ref=event, rule=rule, justification=justification
                )
                db.execute("INSERT INTO sec.vcggtx_derogations VALUES(?,?,?)", (event, rule, decision))
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
    return decision


def reintegrate_security(event: str, reason: str, learn: bool) -> str:
    """Asks the release of an event of the quarantine when its reason allows it, with the learning choice of the
    user (required); returns the text to show."""
    if not security_reintegrable(reason):
        raise ValueError("Réintégration impossible sans nouvelle validation de l'événement original.")
    if not isinstance(learn, bool):
        raise ValueError("Choix d'apprentissage requis (oui ou non) : aucune valeur par défaut.")
    if os.geteuid() == 0:
        reintegrate_engine(event, reason, learn)
    else:
        admin_call("reintegrate", {"event": event, "reason": reason, "learn": learn}, timeout=120)
    with closing(quarantine_db()) as db, db:
        db.execute("DELETE FROM rejects WHERE event_id=?", (event,))
    return (
        "Réintégration demandée : le service vérifie les sanctions et les préférences, puis l'admet au catalogue. "
        + ("Décision utilisée pour l'apprentissage." if learn else "Décision non utilisée pour l'apprentissage.")
    )


def bulletin_rows(
    db: sqlite3.Connection,
    day: str,
    family_filter: Any = None,
    latin_only: bool = True,
    include: str = "",
    exclude: str = "",
    rejected: Any = None,
    blocked: Any = (),
    approved: Any = (),
    alphabets: Any = None,
    global_scope: bool = False,
) -> list:
    """Classify every candidate once, before deduplication. An announcement under a sanction N1 or a purge in
    progress (author, event, info hash, or another announcement of the same torrent: SANCTION_FREE) is not a
    candidate: nothing of it is read, not even as a reject. ``db`` needs the security database attached (``sec``):
    without it the query fails and no bulletin is prepared (fail closed)."""
    from datetime import date, timedelta

    start = datetime.combine(date.fromisoformat(day), datetime.min.time(), timezone.utc)
    end = start + timedelta(days=1)
    if start >= datetime.now(timezone.utc):
        raise ValueError("Choisir une journée passée ou aujourd'hui (UTC).")
    rows = db.execute(
        """SELECT t.id,t.name,t.title,t.category,t.info_hash,t.size,
      a.event_id,a.created_at,
      EXISTS(SELECT 1 FROM torrents_nonlatin n WHERE n.torrent_id=t.id),
      EXISTS(SELECT 1 FROM vcggtx_excluded_events x WHERE x.event_id=a.event_id),
      EXISTS(SELECT 1 FROM vcggtx_nip09 n WHERE n.event_id=a.event_id AND n.pubkey=a.pubkey)
      FROM vcggtx_announcements a
      LEFT JOIN torrent_uploads u ON u.nostr_event_id=a.event_id
      LEFT JOIN torrents t ON t.id=u.torrent_id
      WHERE a.created_at>=? AND a.created_at<? AND a.created_at<=?
      AND NOT EXISTS (SELECT 1 FROM sec.vcggtx_banned_authors ba WHERE ba.pubkey=a.pubkey)
      AND NOT EXISTS (SELECT 1 FROM sec.vcggtx_operations o WHERE o.state='attente'
        AND ((o.target_type='author' AND o.target=a.pubkey) OR (o.target_type='event' AND o.target=a.event_id)))
      AND (t.id IS NULL OR """
        + sanction_free("t")
        + """)
      ORDER BY a.created_at DESC,a.event_id ASC""",
        (int(start.timestamp()), int(end.timestamp()), int(datetime.now(timezone.utc).timestamp())),
    )
    families = (
        None
        if family_filter is None
        else set(family_filter)
        if not isinstance(family_filter, int)
        else ({family_filter} if family_filter else None)
    )
    seen = set()
    result = []
    for (
        _ident,
        name,
        title,
        category,
        hash_,
        size,
        event_id,
        _created,
        nonlatin,
        excluded,
        deleted,
    ) in rows:
        if global_scope and (
            excluded
            or deleted
            or (
                alphabets is not None
                and (not alphabet_allowed(name, alphabets) or not alphabet_allowed(title, alphabets))
            )
            or (alphabets is None and latin_only and nonlatin)
        ):
            continue
        hash_ = str(hash_ or "").lower()
        label = title or name
        reason = None
        if excluded or deleted:
            reason = "Annonce exclue ou retirée"
        elif not re.fullmatch(r"[a-f0-9]{64}", str(event_id)):
            reason = "Identifiant invalide"
        elif not re.fullmatch(r"[a-f0-9]{40}", hash_):
            reason = "Infohash invalide ou absent"
        elif not isinstance(label, str) or not label.strip() or len(label) > 4096:
            reason = "Titre invalide ou trop long"
        elif any(clean(v) != v for v in (str(name or ""), label)):
            reason = "Unicode ou contrôle suspect"
        elif re.search(
            r"(?i)(?:<\s*/?\s*(?:script|iframe|object|embed|svg|img)\b|javascript\s*:|data\s*:\s*text/html)", label
        ):
            reason = "Injection HTML/URL suspecte"
        elif (event_id, "Motif SQL suspect (heuristique)") not in approved and re.search(
            r"""(?i)(?:\bunion\s+(?:all\s+)?select\b|;\s*(?:drop|alter|delete|insert|update)\s+(?:table|from|into)\b|['"]\s+or\s+['"]?1\s*=\s*['"]?1)""",
            label,
        ):
            reason = "Motif SQL suspect (heuristique)"
        elif (
            not isinstance(category, int)
            or not 0 <= category <= 99999
            or not isinstance(size, int)
            or not 0 <= size <= 2**63 - 1
        ):
            reason = "Métadonnées numériques invalides"
        elif event_id in blocked:
            reason = "Exclusion éditoriale permanente"
        elif (
            (alphabets is not None and not alphabet_allowed(label, alphabets))
            or (alphabets is None and latin_only and nonlatin)
        ) and (event_id, "Alphabet non sélectionné") not in approved:
            reason = "Alphabet non sélectionné"
        else:
            family = category // 1000 * 1000
            if family not in config.FAMILIES:
                family = 0
            if (
                families is not None
                and family not in families
                and (event_id, "Catégorie non sélectionnée") not in approved
            ):
                reason = "Catégorie non sélectionnée"
            elif (
                include
                and include.casefold() not in label.casefold()
                and (event_id, "Titre recherché absent") not in approved
            ):
                reason = "Titre recherché absent"
            elif (
                exclude
                and (event_id, "Mot-clé exclu") not in approved
                and any(v.strip().casefold() in label.casefold() for v in exclude.split(",") if v.strip())
            ):
                reason = "Mot-clé exclu"
            elif hash_ in seen:
                reason = "Doublon infohash"
        if reason:
            if rejected is not None:
                rejected.append(dict(event_id=str(event_id), title=clean(label or name or "")[:512], reason=reason))
            continue
        seen.add(hash_)
        result.append(dict(title=label, category=category, hash=hash_, size=size, event_id=event_id))
    return sorted(result, key=lambda r: (r["category"], str(r["title"]).casefold(), r["hash"]))


def quarantine_db() -> sqlite3.Connection:
    """Opens (and creates, mode 0600) the private quarantine database of the user."""
    path = Path.home() / ".config/vercinggtorix/quarantine.sqlite3"
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    os.close(fd)
    os.chmod(path, 0o600)
    db = sqlite3.connect(path)
    db.execute(
        "CREATE TABLE IF NOT EXISTS rejects(day TEXT,event_id TEXT,reason TEXT,title TEXT,reviewed INTEGER DEFAULT 0,PRIMARY KEY(day,event_id,reason))"
    )
    db.execute("CREATE TABLE IF NOT EXISTS quarantine_authors(event_id TEXT PRIMARY KEY,author TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS quarantine_scope(event_id TEXT PRIMARY KEY,state TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS blocked(event_id TEXT PRIMARY KEY)")
    db.execute(
        "CREATE TABLE IF NOT EXISTS approved(day TEXT,event_id TEXT,reason TEXT,PRIMARY KEY(day,event_id,reason))"
    )
    return db


def evict_sanctioned_rejects() -> int:
    """Eviction N1 in the local quarantine (editorial rejects of the bulletin, copy of the security quarantine): the
    lines of an event a sanction reaches leave, whether its purge is done or still waiting (an excluded event, the
    events recorded with a sanction of author or of info hash). Run after a sanction and when the interface starts,
    so that a purge finished without the interface (start of the service) leaves nothing here either. Nothing is
    touched while the security database cannot be read. Returns the number of lines removed."""
    try:
        with closing(security.open_ro()) as main:
            events = {
                r[0]
                for r in main.execute(
                    "SELECT event_id FROM sec.vcggtx_excluded_events UNION SELECT event_id FROM sec.vcggtx_moderation_members"
                )
            }
    except (sqlite3.Error, OSError, security.SecurityUnavailable):
        return 0
    with closing(quarantine_db()) as db, db:
        local = [r[0] for r in db.execute("SELECT DISTINCT event_id FROM rejects")]
        gone = [e for e in local if e in events]
        db.executemany("DELETE FROM rejects WHERE event_id=?", ((e,) for e in gone))
    return len(gone)


def quarantine_store(day: str, records: Any) -> None:
    """Records the editorial rejects of a day in the quarantine database."""
    with closing(quarantine_db()) as db, db:
        db.executemany(
            "INSERT OR IGNORE INTO rejects(day,event_id,reason,title) VALUES(?,?,?,?)",
            [(day, r["event_id"], r["reason"], r["title"]) for r in records],
        )


def held_prose(raw: Any) -> str:
    """Prose fields (announce.prose_fields) of a stored event, one per line; empty when it cannot be read."""
    event = unpack_event(raw)
    return "\n".join(prose_fields(event)) if event else ""


def quarantine_alphabet_scope(rows: Any, target: Any, cfg: dict) -> None:
    """Classify the quarantined events (event, title) by the alphabets of the settings."""
    target.execute("CREATE TABLE IF NOT EXISTS quarantine_scope(event_id TEXT PRIMARY KEY,state TEXT NOT NULL)")
    target.execute("DELETE FROM quarantine_scope")
    alphabets = cfg.get("alphabets")
    latin = bool(cfg.get("latin_only", True))
    if alphabets is None and not latin:
        return
    allowed = alphabets if alphabets is not None else ("Latin",)
    target.executemany(
        "INSERT OR REPLACE INTO quarantine_scope VALUES(?,?)",
        (
            (i, "unknown" if not title else "eligible" if alphabet_allowed(title, allowed) else "filtered")
            for i, title in rows
        ),
    )


def sync_security_quarantine() -> None:
    """Local copy of the quarantine of the security database: the events waiting for a decision, one line per
    motif. Refused events are not stored anywhere. An event a sanction reaches, or under a purge still in progress,
    is left out (same protection as the catalogue)."""
    with closing(ro(config.FACET_DB)) as source, closing(quarantine_db()) as target, target:
        rows = source.execute("""SELECT COALESCE(date(q.received_at,'unixepoch'),'historique'),q.event_id,q.pubkey,m.reason,q.title,q.raw
            FROM sec.vcggtx_quarantine q JOIN sec.vcggtx_motifs m ON m.passage_id=q.passage_id AND m.effect='quarantaine'
            WHERE q.state='attente'
            AND NOT EXISTS (SELECT 1 FROM sec.vcggtx_banned_authors b WHERE b.pubkey=q.pubkey)
            AND NOT EXISTS (SELECT 1 FROM sec.vcggtx_banned_hashes b WHERE b.info_hash=q.info_hash)
            AND NOT EXISTS (SELECT 1 FROM sec.vcggtx_excluded_events x WHERE x.event_id=q.event_id)
            AND NOT EXISTS (SELECT 1 FROM sec.vcggtx_operations o WHERE o.state='attente' AND ((o.target_type='author'
              AND o.target=q.pubkey) OR (o.target_type='event' AND o.target=q.event_id) OR (o.target_type='hash' AND o.target=q.info_hash)))""").fetchall()
        target.execute("DELETE FROM quarantine_authors")
        target.execute(
            "DELETE FROM rejects WHERE reason NOT IN ('Alphabet non sélectionné','Catégorie non sélectionnée','Titre recherché absent','Mot-clé exclu','Doublon infohash','Exclusion éditoriale permanente')"
        )
        target.executemany(
            "INSERT OR REPLACE INTO quarantine_authors VALUES(?,?)", {(r[1], r[2]) for r in rows if r[2]}
        )
        target.executemany(
            "INSERT OR IGNORE INTO rejects(day,event_id,reason,title) VALUES(?,?,?,?)",
            ((d, i, r, clean(t)[:512]) for d, i, _a, r, t, _raw in rows),
        )
        # The preferences of the moment apply to every prose field of the held event, not to its title alone.
        quarantine_alphabet_scope({(r[1], held_prose(r[5]) or r[4]) for r in rows}, target, publication_settings())


def analysis_export(data: Any) -> str:
    # JSON escapes preserve the original values without placing live terminal
    # controls, bidi characters, or raw HTML delimiters on the clipboard.
    """JSON of an analysis export, with markup characters escaped so that it is safe to paste."""
    return json.dumps(data, ensure_ascii=True, indent=2).replace("<", r"\u003c").replace(">", r"\u003e")


def approval_blocker(action: str, reason: str, ident: str, blocked: Any, approved: Any) -> str:
    """Why a reintegration, or its cancellation, cannot apply to this quarantine line; empty when it can."""
    if action == "q-approve":
        if reason not in QUARANTINE_REINTEGRABLE:
            return "Réintégration impossible : ce motif est un refus certain, pas un doute."
        if not re.fullmatch(r"[a-f0-9]{64}", ident):
            return "Réintégration impossible : cette ligne ne désigne pas un événement (identifiant absent)."
        if blocked:
            return "Réintégration impossible : cet événement est bloqué ; lever le blocage d’abord."
        if approved:
            return "Déjà réintégré."
    if action == "q-revoke" and not approved:
        return "Rien à annuler : cette ligne n’a pas été réintégrée."
    return ""


EDITORIAL_REASONS = (
    "Alphabet non sélectionné",
    "Catégorie non sélectionnée",
    "Titre recherché absent",
    "Mot-clé exclu",
    "Doublon infohash",
    "Exclusion éditoriale permanente",
)


EXPORT_KINDS = (
    ("quarantine", "Quarantaine (sécurité)"),
    ("editorial", "Rejets éditoriaux"),
    ("moderation", "Registre de modération"),
    ("decisions", "Journal des décisions"),
    ("refusals", "Attaques refusées (compteurs)"),
    ("catalogue", "Catalogue"),
    ("oversize", "Messages trop gros"),
    ("relays", "Relais (listes par rôle)"),
)


EXPORT_FORMATS = (("CSV", "csv"), ("JSON", "json"))


def export_rows(kind: str) -> tuple:
    """(columns, rows) of one list, as plain values. Nothing is neutralised here: the file is not shown by the
    interface. CSV cells are protected against formula injection by export_text."""
    if kind in ("quarantine", "editorial"):
        if kind == "quarantine":
            sync_security_quarantine()
        marks = ",".join("?" for _ in EDITORIAL_REASONS)
        with closing(quarantine_db()) as db:
            rows = db.execute(
                "SELECT day,reason,COALESCE((SELECT author FROM quarantine_authors x WHERE x.event_id=rejects.event_id),''),title,event_id,reviewed FROM rejects WHERE reason "
                + ("NOT IN" if kind == "quarantine" else "IN")
                + " ("
                + marks
                + ") ORDER BY day DESC,event_id,reason",
                EDITORIAL_REASONS,
            ).fetchall()
        return ["jour", "gravite", "motif", "auteur", "titre", "identifiant", "examine"], [
            [d, quarantine_severity(r)[0], r, a, t, e, "oui" if v else "non"] for d, r, a, t, e, v in rows
        ]
    if kind == "moderation":
        return ["mesure", "cible", "auteur", "motif", "date_utc"], [list(r) for r in moderation_rows()]
    if kind == "decisions":
        return [
            "numero",
            "date_utc",
            "decision",
            "type_cible",
            "cible",
            "evenement_reference",
            "regle",
            "justification",
            "apprentissage",
            "etat",
            "resultat",
            "contribution",
        ], [list(r) for r in decision_rows()]
    if kind == "refusals":
        reasons, lines = refusal_lines()
        return ["portee", "cle", "motif", "nombre", "premier_utc", "dernier_utc", "extrait"], [
            [sc, k, r, c, f, last, smp] for sc, k, r, c, f, last, smp in lines
        ]
    if kind == "catalogue":
        with closing(ro(config.FACET_DB)) as db:
            rows = db.execute(
                "SELECT id,name,COALESCE(title,''),info_hash,category,size,datetime(first_seen_at,'unixepoch'),datetime(updated_at,'unixepoch') FROM torrents ORDER BY id"
            ).fetchall()
        return ["id", "nom", "titre", "infohash", "categorie", "taille_octets", "vu_le_utc", "mis_a_jour_utc"], [
            list(r) for r in rows
        ]
    if kind == "oversize":
        return ["date_locale", "relais", "taille_lue", "plafonne", "identifiant_vu"], [
            list(r) for r in oversize_lines()
        ]
    if kind == "relays":
        from .relays import relay_overview

        return ["liste", "relais"], [list(entry) for entry in relay_overview().entries]
    raise ValueError("Liste inconnue.")


def export_text(columns: list, rows: list, fmt: str) -> str:
    """CSV (RFC 4180, a cell that starts like a formula is prefixed by an apostrophe: CWE-1236) or JSON (ASCII escapes)."""
    if fmt == "json":
        return json.dumps([dict(zip(columns, row)) for row in rows], ensure_ascii=True, indent=1) + "\n"
    import csv
    import io

    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")

    def guard(v: Any) -> Any:
        """Neutralises a cell that a spreadsheet would read as a formula."""
        return ("'" + v) if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v

    writer.writerow(columns)
    for row in rows:
        writer.writerow([guard(v) for v in row])
    return out.getvalue()


def write_export(kind: str, fmt: str, path: str = "") -> tuple:
    """Write one list to a new file (mode 0600, never over an existing file). Returns (path, number of rows)."""
    columns, rows = export_rows(kind)
    if not path:
        path = str(Path.home() / f"vercinggtorix-{kind}-{__import__('time').strftime('%Y%m%d-%H%M%S')}.{fmt}")
    target = Path(path).expanduser()
    if not target.is_absolute():
        raise ValueError("Chemin absolu attendu.")
    if not target.parent.is_dir():
        raise ValueError("Dossier de destination introuvable : " + str(target.parent))
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        raise ValueError("Le fichier existe déjà, rien n'est écrasé : " + str(target)) from None
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
        handle.write(export_text(columns, rows, fmt))
    return str(target), len(rows)


QUARANTINE_SORTS = (
    (
        "gravité, auteur, date, titre",
        lambda r, a: (
            QUARANTINE_RANK.get(quarantine_severity(r[2])[0], 9),
            a.get(r[1], "~"),
            _neg(r[0]),
            r[3].casefold(),
        ),
    ),
    ("date (récent d'abord)", lambda r, a: (_neg(r[0]), r[3].casefold())),
    ("titre (A à Z)", lambda r, a: (r[3].casefold(), r[0])),
    ("auteur", lambda r, a: (a.get(r[1], "~"), _neg(r[0]))),
    ("motif", lambda r, a: (r[2].casefold(), _neg(r[0]))),
)


QUARANTINE_RANK: dict[str, int] = {"Élevée": 0, "À vérifier": 1, "Anomalie": 2, "Éditorial": 3}


def _neg(text: str) -> tuple:
    """Key that sorts a text in descending order."""
    return tuple(-ord(c) for c in str(text))


def bulletin_event(day: str, rows: Any, template: dict | None = None) -> dict:
    """Builds the unsigned NIP-23 event of the daily bulletin from its rows and the template."""
    from string import Template

    template = template or {}
    if any(re.search(r"<\s*/?\s*[a-zA-Z!]", v) for v in template.values()):
        raise ValueError("HTML interdit dans le modèle.")
    from datetime import date

    values = dict(date=date.fromisoformat(day).strftime("%d/%m/%y"), day=day, count=len(rows))
    title = Template(template.get("title", "Les torrents du $date")).substitute(values)
    lines = [
        Template(
            template.get("intro", "$count torrents annoncés dans le catalogue VercinGGtoriX, le $day (UTC).")
        ).substitute(values),
        "",
        "Disponibilité et droits de diffusion non vérifiés. Sélection éditoriale à contrôler avant publication.",
        "",
    ]
    tags = [
        ["d", "torrents-" + day],
        ["title", title],
        ["summary", f"{len(rows)} torrents — {day} UTC"],
        ["t", "torrent"],
        ["t", "vercinggtorix"],
    ]
    current = None
    for r in rows:
        code = r["category"]
        family = code // 1000 * 1000
        if current != code:
            if current is None or current // 1000 * 1000 != family:
                lines += ["", "## " + config.FAMILIES.get(family, ("Non classés", {}))[0]]
            if code != family:
                lines += ["", "### " + config.FAMILIES.get(family, ("", {}))[1].get(code, "Autre")]
            current = code
        title_safe = " ".join(clean(r["title"]).split())
        if len(title_safe) > 90:
            title_safe = title_safe[:89] + "…"
        title_safe = re.sub(r"([\\`*_{}\[\]<>#!|&~()+.:-])", r"\\\1", title_safe)
        # HTML and untrusted markdown are never copied from descriptions.
        magnet = "magnet:?xt=urn:btih:" + r["hash"]
        item = Template(template.get("item", "- [$title]($nostr) — $size — [Magnet]($magnet)"))
        fields = dict(
            title=title_safe, nostr="nostr:" + bulletin_nevent(r["event_id"]), size=human_size(r["size"]), magnet=magnet
        )
        line = item.substitute(fields)
        if not all("](" + fields[k] + ")" in line for k in ("nostr", "magnet")):
            raise ValueError("Le modèle doit conserver les liens Nostr et Magnet.")
        lines.append(line)
        tags.append(["e", r["event_id"]])
    lines.extend(["", Template(template.get("footer", "")).substitute(values)])
    return {"kind": 30023, "tags": tags, "content": "\n".join(lines)}


def bulletin_nevent(event_id: str) -> str:
    """``nevent`` (NIP-19) bech32 identifier of an event id."""
    hrp = "nevent"
    raw = b"\x00\x20" + bytes.fromhex(event_id)
    data = nip49_bits(raw, 8, 5, True)
    prefix = [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]
    check = nip49_polymod(prefix + data + [0] * 6) ^ 1
    return hrp + "1" + "".join(NIP49_ALPHABET[v] for v in data + [(check >> 5 * (5 - i)) & 31 for i in range(6)])


__all__ = [
    "BAYES_ABUSE",
    "BAYES_GOOD",
    "EDITORIAL_REASONS",
    "EXPORT_FORMATS",
    "EXPORT_KINDS",
    "QUARANTINE_RANK",
    "QUARANTINE_REINTEGRABLE",
    "QUARANTINE_SORTS",
    "REPORT_TYPES",
    "SECURITY_REINTEGRABLE",
    "SEVERAL_REASON",
    "STAT_REASON",
    "analysis_export",
    "approval_blocker",
    "bayes_words",
    "bulletin_event",
    "bulletin_nevent",
    "bulletin_rows",
    "DECISION_KINDS",
    "TARGET_TYPES",
    "clue_lines",
    "decision_rows",
    "derogation_engine",
    "clue_parts",
    "evict_events",
    "evict_sanctioned_rejects",
    "export_rows",
    "export_text",
    "held_prose",
    "highlight_pieces",
    "lift_moderation",
    "moderate_engine",
    "moderate_local",
    "moderation_outcome",
    "moderation_rows",
    "moderation_lock",
    "moderation_sql",
    "moderation_targets",
    "oversize_lines",
    "quarantine_alphabet_scope",
    "quarantine_db",
    "quarantine_reasons",
    "quarantine_severity",
    "quarantine_siblings",
    "quarantine_store",
    "reintegrate_engine",
    "reintegrate_security",
    "rejected_passages",
    "resume_purges",
    "run_operations",
    "security_explanation",
    "security_reintegrable",
    "send_report",
    "sync_security_quarantine",
    "unlearn_engine",
    "write_export",
]
