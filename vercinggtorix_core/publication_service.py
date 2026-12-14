# SPDX-License-Identifier: GPL-3.0-or-later
"""Publication service: creation of the torrent, signing and sending of the announcement, retry.

The logic that the publication screen used to hold. It knows nothing of the display: the screen runs
these blocking functions in a thread and passes callbacks (`report`, `status`, `progress`) that show
what happens. Nothing here prints, reads the keyboard or imports Textual.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .identity import (
    SESSION_IDENTITY,
    QRSigner,
    clear_session,
    connect_remote,
    generate_session,
    nip49_crypt,
    provider_command,
    provider_path,
    sign_with_prompt,
)
from .publication import (
    SCENE_FIELDS,
    category_references,
    local_media_metadata,
    make_torrent,
    media_reference,
    publication_keywords,
    relay_accepts,
    remember_upload,
    sanction_reason,
    sanctioned,
    save_pending_publication,
    scene_keywords,
    tor_publish,
)
from .text import clean
from .transport import tor_endpoint

Report = Callable[[str], None]
Progress = Callable[[int, int], None]
NfoChoice = tuple  # ("keep" | "new" | "exclude", text, path of the existing nfo or "")

__all__ = [
    "RetryState",
    "SendResult",
    "build_keywords",
    "build_references",
    "create_torrent",
    "failure_message",
    "find_nfo",
    "retry_unconfirmed",
    "scene_proposal",
    "sign_and_send",
]


@dataclass
class SendResult:
    """Outcome of a sending: the signed event, the relays that confirmed, and the identity to back up."""

    signed: dict
    accepted: list = field(default_factory=list)
    relays: list = field(default_factory=list)
    backup_offer: tuple | None = None  # (secret, npub) of an ephemeral identity not yet saved


@dataclass
class RetryState:
    """What a retry needs: the signed event, where it was kept, the relays to try again."""

    event: dict
    paths: tuple
    all_relays: list
    accepted: list
    pending: list


def find_nfo(source: str) -> Path | None:
    """First .nfo file (no link) found under a source folder, or None."""
    path = Path(source).expanduser().absolute()
    if not source or not path.is_dir():
        return None
    return next(
        (x for x in sorted(path.rglob("*")) if x.suffix.lower() == ".nfo" and x.is_file() and not x.is_symlink()), None
    )


def build_references(prefixes: dict, family: int, code: int | None, custom: str = "", url: str = "") -> tuple:
    """Reference tags of the announcement: the typed identifiers, the category and the address of the media.
    Returns (references, categories); the categories also give keywords (see build_keywords)."""
    refs = [p + ":" + v for p, v in prefixes.items() if v]
    categories = category_references(family, code, custom)
    refs.extend(categories)
    if url:
        ref = media_reference(url)
        if ref not in refs:
            refs.append(ref)
    return refs, categories


def build_keywords(typed: str, scene_values: dict, categories: list) -> list:
    """Typed keywords, those of the scene values and those of the category, without duplicate."""
    return list(
        dict.fromkeys(
            publication_keywords(typed) + scene_keywords(scene_values) + categories[0].removeprefix("tcat:").split(",")
        )
    )


def scene_proposal(name: str, scene_options: dict) -> dict:
    """What the name of a release suggests: family, subcategory, identifier, title and, for each scene field,
    ('select', value) when the value is a known option, else ('manual', value)."""
    values = local_media_metadata(name)
    fields = {}
    for field_name in SCENE_FIELDS:
        value = values.get(field_name, "")
        fields[field_name] = ("select", value) if value in scene_options.get(field_name, ()) else ("manual", value)
    return {
        "family": values.get("family"),
        "subcategory": values.get("subcategory"),
        "imdb": values.get("imdb"),
        "title": values.get("title"),
        "fields": fields,
    }


def create_torrent(
    source: Any,
    output: Any,
    trackers: list,
    title: str,
    description: str,
    refs: Any,
    keywords: Any,
    nfo: bool,
    overwrite: bool,
    nfo_choice: NfoChoice,
    progress: Progress,
    cancelled: Callable[[], bool],
) -> tuple:
    """Creates the .torrent (blocking). Returns (event, path of the shared source). A new NFO written for the
    torrent is taken back when the creation fails."""
    target = original = replacement = None
    try:
        path = Path(source).expanduser().absolute()
        if nfo_choice[0] == "new" and path.is_file() and not path.is_symlink():
            folder = path.parent / (path.stem + "-publication")
            folder.mkdir()
            try:
                os.link(path, folder / path.name)
            except OSError:
                folder.rmdir()
                raise
            path = folder
        if nfo_choice[0] == "new":
            target = Path(nfo_choice[2]) if nfo_choice[2] else path / (path.name + ".nfo")
            if target.is_symlink():
                raise ValueError("NFO symbolique refusé")
            original = target.read_bytes() if nfo_choice[2] else None
            replacement = nfo_choice[1].encode("utf-8")
            fd, tmp = tempfile.mkstemp(dir=target.parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(nfo_choice[1])
                if nfo_choice[2]:
                    os.replace(tmp, target)
                else:
                    os.link(tmp, target)
            finally:
                if os.path.exists(tmp):
                    os.unlink(tmp)
        last = 0.0

        def throttled(done: int, total: int) -> None:
            nonlocal last
            now = time.monotonic()
            if now - last >= 0.15 or done == total:
                last = now
                progress(done, total)

        event = make_torrent(
            path,
            output,
            trackers,
            title,
            description,
            refs,
            keywords,
            nfo,
            throttled,
            cancelled,
            overwrite,
            nfo_choice[0] == "exclude",
        )
        return event, str(path)
    except Exception:
        if target is not None and replacement is not None:
            try:
                if target.is_file() and not target.is_symlink() and target.read_bytes() == replacement:
                    if original is None:
                        target.unlink()
                    else:
                        fd, tmp = tempfile.mkstemp(dir=target.parent)
                        with os.fdopen(fd, "wb") as raw_handle:
                            raw_handle.write(original)
                        os.replace(tmp, target)
            except OSError:
                pass
        raise


def failure_message(exc: BaseException) -> str:
    """Message for a signing or sending error: the type, and the useful detail without secret."""
    message = "Signature/publication : " + type(exc).__name__
    if isinstance(exc, subprocess.CalledProcessError):
        message += f" (code {exc.returncode})"
    elif isinstance(exc, subprocess.TimeoutExpired):
        message += " — délai dépassé"
    elif isinstance(exc, (ValueError, RuntimeError)):
        message += " — " + (str(exc) if not isinstance(exc, json.JSONDecodeError) else "réponse JSON invalide")
    return message


def sign_and_send(
    event: dict,
    relays: list,
    mode: str,
    key: str,
    password: str,
    created_paths: tuple,
    report: Report,
    status: Report,
    notify: Callable[[str], None] | None = None,
) -> SendResult:
    """Signs the announcement with the chosen identity (mode 1 ephemeral, 2 encrypted key, 3 remote signer) and
    sends it to each relay (blocking). Raises on a signing error; a relay that fails only appears in the report."""
    signed = None
    try:
        executable = provider_path()
        env = {k: v for k, v in os.environ.items() if not k.startswith("NOSTR_")}
        if mode == "1":
            if SESSION_IDENTITY.get("mode") != "1":
                clear_session()
                SESSION_IDENTITY.update(generate_session())
            key = SESSION_IDENTITY["secret"]
        if mode == "2":
            key = nip49_crypt(key, password, False)
        # Sanction N1 at the first sending: checked before signing (info hashes) and again on the signed event
        # (author, identifier) before any transport. Nothing sanctioned leaves this machine.
        reason = sanction_reason(event)
        if reason:
            raise ValueError("Publication bloquée : " + reason + ".")
        event["created_at"] = int(time.time())
        if mode == "3":
            status("En attente de signature dans Amber…")
            remote = (
                connect_remote(key, lambda url: report("Authentification externe : " + url), notify)
                if key
                else SESSION_IDENTITY.get("remote")
            )
            if not remote:
                raise RuntimeError("Connecter Amber.")
            if isinstance(remote, QRSigner):
                remote.auth_notice = lambda url: report("Authentification externe : " + url + " — ouvrir manuellement")
            signed = remote.sign(event)
        else:
            signed = sign_with_prompt(executable, event, key, env)
        if mode in ("1", "2") and signed.get("pubkey") != provider_command("key", "public", data=key + "\n"):
            raise ValueError("La signature ne correspond pas à l’identité sélectionnée.")
        if (
            any(signed.get(k) != v for k, v in event.items())
            or not re.fullmatch(r"[a-f0-9]{64}", signed.get("id", ""))
            or not re.fullmatch(r"[a-f0-9]{128}", signed.get("sig", ""))
        ):
            raise ValueError("Événement signé différent du contenu confirmé")
        report("Signé : " + signed["id"])
        reason = sanction_reason(signed)
        if reason:
            raise ValueError("Publication bloquée : " + reason + ".")
        save_pending_publication(signed, relays, [], created_paths)
        accepted = []
        for index, relay in enumerate(relays, 1):
            status(f"Publication {index}/{len(relays)} : {relay}")
            try:
                if tor_endpoint():
                    ok = tor_publish(signed, relay)
                    diagnostic = "via proxy SOCKS5"
                else:
                    result = subprocess.run(
                        [executable, "event", relay],
                        input=json.dumps(signed),
                        text=True,
                        capture_output=True,
                        env=env,
                        timeout=60,
                    )
                    diagnostic = clean(
                        re.sub(r"\x1b\[[0-9;]*m", "", result.stderr).replace(key, "[masqué]") if key else result.stderr
                    ).strip()
                    ok = result.returncode == 0 and bool(re.search(r"\bsuccess\.", diagnostic, re.IGNORECASE))
                if ok:
                    accepted.append(relay)
                    try:
                        remember_upload(signed, accepted, *created_paths)
                        save_pending_publication(signed, relays, accepted, created_paths)
                    except OSError:
                        report("Annonce acceptée ; journal local non enregistré.")
                report(
                    relay
                    + (" : accepté" if ok else " : échec ou réponse non confirmée")
                    + ("" if ok else " — " + diagnostic[-300:])
                )
            except subprocess.TimeoutExpired:
                report(relay + " : délai dépassé")
            except Exception as exc:
                report(relay + " : " + type(exc).__name__)
        offer = (key, SESSION_IDENTITY["npub"]) if mode == "1" else None
        return SendResult(signed, accepted, list(relays), offer)
    except Exception as exc:
        # A signed announcement of an ephemeral identity must not leave without the offer to back it up.
        offer_for_backup = (
            (key, SESSION_IDENTITY["npub"])
            if mode == "1" and key and SESSION_IDENTITY.get("secret") == key and signed is not None
            else None
        )
        exc.backup_offer = offer_for_backup  # type: ignore[attr-defined]
        raise


def retry_unconfirmed(state: RetryState, report: Report) -> str:
    """Sends again the announcement to the relays that did not confirm (blocking). Returns the closing message;
    a sanctioned announcement is never sent again."""
    reason = sanction_reason(state.event)
    if reason and not sanctioned(reason):
        report("Non renvoyé : " + reason + ".")
        return "Registre des sanctions illisible : aucun renvoi, publication gardée dans la file."
    if reason:
        state.pending.clear()
        report("Non renvoyé : " + reason + ".")
        return "Publication retirée par la modération : aucun renvoi."
    for relay in list(state.pending):
        try:
            if relay_accepts(state.event, relay):
                state.accepted.append(relay)
                state.pending.remove(relay)
                remember_upload(state.event, state.accepted, *state.paths)
                save_pending_publication(state.event, state.all_relays, state.accepted, state.paths)
                message = relay + " : accepté"
            else:
                message = relay + " : non confirmé"
        except Exception as exc:
            message = relay + " : " + type(exc).__name__
        report(message)
    return f"Republier : {len(state.pending)} relais restent non confirmés."
