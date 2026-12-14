# SPDX-License-Identifier: GPL-3.0-or-later
"""Torrent creation and import, drafts, uploads, trash, signing and sending of announcements, metadata."""

import json
import os
import re
import sqlite3
import subprocess
import urllib.request
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, no_type_check
from urllib.parse import urlencode

from . import config
from .announce import announcement_meta, build_magnet, family_of, fill_origin, magnet_ok, prose_fields, stored_event
from .catalogue import SANCTION_FREE, alphabet_allowed, restitution_alphabets
from .identity import (
    NIP49_ALPHABET,
    SESSION_IDENTITY,
    QRSigner,
    RemoteSigner,
    identity_registry,
    nip49_bits,
    nip49_crypt,
    nip49_polymod,
    provider_command,
    provider_path,
    sign_with_prompt,
    verify_signed,
)
from .pubconfig import (
    DEFAULT_PUB_RELAYS,
    publication_settings,
    publication_urls,
    save_publication_settings,
)
from .security import SANCTION_LABELS, TARGET_UNREADABLE, SecurityUnavailable, open_ro, sanction_target
from .text import clean, human_size, ro, words
from .transport import nostr_socket, tor_endpoint, tor_socket


def torrent_details(item: dict) -> tuple:
    """Catalogue row of an item merged with the item; ValueError when withdrawn from the catalogue, when a sanction
    reaches it or while a purge is in progress on it or on one of its announcements (same condition as the lists,
    SANCTION_FREE; an unreadable security database fails the query: nothing is shown)."""
    with closing(ro(config.FACET_DB)) as db:
        row = db.execute("SELECT * FROM torrents t WHERE t.id=? AND " + SANCTION_FREE, (item["id"],)).fetchone()
        if row is None:
            raise ValueError("Torrent retiré du catalogue.")
        details = dict(row)
        details.update({k: v for k, v in item.items() if k not in details})
        fill_origin(db, details)
        uploads = [
            dict(r)
            for r in db.execute(
                "SELECT nostr_event_id AS event_id,uploader_npub AS pubkey,relay_url FROM torrent_uploads WHERE torrent_id=?",
                (item["id"],),
            )
        ]
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='vcggtx_announcements'").fetchone():
            for upload in uploads:
                meta = announcement_meta(db, upload["event_id"])
                if meta:
                    upload.update(dict(meta))
        # The preferences of the moment apply to every restitution: a sheet whose prose (any announcement) is
        # outside the selected alphabets is not shown, whatever was selected when it was admitted.
        allowed = restitution_alphabets(publication_settings())
        if allowed is not None:
            texts = [details.get("name"), details.get("title")]
            texts += [f.get("name") for f in json.loads(details.get("files") or "[]") if isinstance(f, dict)]
            texts += [t for u in uploads if (e := stored_event(db, u["event_id"])) for t in prose_fields(e)]
            if not all(alphabet_allowed(t, allowed) for t in texts):
                raise ValueError("Fiche hors des alphabets sélectionnés.")
        return details, uploads


def deletion_event(event_id: str, reason: str = "") -> dict:
    """Builds the NIP-09 deletion event of an announcement."""
    if not re.fullmatch(r"[a-f0-9]{64}", event_id):
        raise ValueError("Identifiant Nostr invalide.")
    return {"kind": 5, "content": reason, "tags": [["e", event_id], ["k", "2003"]]}


def replacement_event(upload: dict, title: str, description: str, category_code: Any) -> dict:
    """Builds the replacement event of an announcement."""
    if not upload.get("tags"):
        raise ValueError("Métadonnées originales indisponibles : attendre la réindexation.")
    tags = json.loads(upload["tags"])
    if not any(t and t[0] == "x" for t in tags):
        raise ValueError("Infohash NIP-35 original absent.")
    tags = [
        t
        for t in tags
        if t
        and t[0] not in ("title", "name")
        and not (t[0] == "i" and len(t) > 1 and t[1].startswith(("tcat:", "newznab:")))
    ]
    tags.append(["title", title])
    tags.extend([["i", v] for v in category_references(family_of(category_code), category_code)])
    return {"kind": 2003, "content": description, "tags": tags}


def key_for_author(pubkey: str, password: str) -> Any:
    """Decrypted key matching the author, with the password."""
    if not re.fullmatch(r"[0-9a-f]{64}", pubkey):
        raise ValueError("Auteur invalide.")
    if SESSION_IDENTITY.get("mode") == "3" and current_pubkey() == pubkey and SESSION_IDENTITY.get("remote"):
        return SESSION_IDENTITY["remote"]
    if SESSION_IDENTITY.get("mode") == "1" and SESSION_IDENTITY.get("secret"):
        key = SESSION_IDENTITY["secret"]
        if provider_command("key", "public", data=key + "\n") == pubkey:
            return key
    cfg = publication_settings()
    for entry in identity_registry(cfg).values():
        if not password:
            continue
        try:
            key = nip49_crypt(entry["encrypted"], password, False)
        except ValueError:
            continue
        if provider_command("key", "public", data=key + "\n") == pubkey:
            return key
    raise ValueError(
        "Identité de l’auteur introuvable ou phrase secrète incorrecte. Une identité éphémère perdue ne peut pas être récupérée."
    )


def sign_announcement(event: dict, key: Any, pubkey: str) -> dict:
    """Signs an announcement with the key and checks the author."""
    import time

    body = dict(event, created_at=int(time.time()))
    env = {k: v for k, v in os.environ.items() if not k.startswith("NOSTR_")}
    signed = (
        key.sign(body)
        if isinstance(key, (RemoteSigner, QRSigner))
        else sign_with_prompt(provider_path(), body, key, env)
    )
    if (
        signed.get("pubkey") != pubkey
        or any(signed.get(k) != v for k, v in body.items())
        or not re.fullmatch(r"[0-9a-f]{64}", signed.get("id", ""))
        or not re.fullmatch(r"[0-9a-f]{128}", signed.get("sig", ""))
    ):
        raise ValueError("Signature incohérente.")
    return signed


def lookup_profile_name(pub: str) -> str:
    """Read verified public kind-0 events through the configured transport."""
    import time

    try:
        import websocket
    except ImportError:
        return ""
    if not re.fullmatch(r"[a-f0-9]{64}", pub):
        return ""
    best = None
    try:
        relays = publication_settings().get("relays", {}).get("indexation", DEFAULT_PUB_RELAYS["indexation"])
    except Exception:
        return ""
    for relay in relays[:4]:
        sock = None
        try:
            if not relay.startswith("wss://"):
                continue
            sock = nostr_socket(relay, timeout=4)
            sock.settimeout(1)
            sock.send(json.dumps(["REQ", "profile", {"kinds": [0], "authors": [pub], "limit": 1}]))
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline:
                try:
                    raw = sock.recv()
                except websocket.WebSocketTimeoutException:
                    continue
                if not raw or len(raw) > 1024 * 1024:
                    break
                msg = json.loads(raw)
                if not isinstance(msg, list) or len(msg) < 2 or msg[1] != "profile":
                    continue
                if msg[0] in ("EOSE", "CLOSED"):
                    break
                if msg[0] != "EVENT" or len(msg) != 3:
                    continue
                ev = msg[2]
                if (
                    not isinstance(ev, dict)
                    or ev.get("kind") != 0
                    or ev.get("pubkey") != pub
                    or type(ev.get("created_at")) is not int
                ):
                    continue
                verify_signed({}, ev, pub)
                if best is None or (-ev["created_at"], ev["id"]) < (-best["created_at"], best["id"]):
                    best = ev
        except Exception:
            pass
        finally:
            if sock:
                try:
                    sock.close(timeout=1)
                except Exception:
                    pass
    if best:
        try:
            meta = json.loads(best["content"])
            for k in ("display_name", "name"):
                v = meta.get(k)
                if isinstance(v, str):
                    name = "".join(c for c in v if c.isprintable()).strip()[:40]
                    if name:
                        return name
        except Exception:
            pass
    return ""


def tor_publish(event: dict, relay: str) -> bool:
    """Sends an event to a relay through Tor."""
    import time

    import websocket

    sock = nostr_socket(relay, timeout=10)
    try:
        sock.settimeout(1)
        sock.send(json.dumps(["EVENT", event], ensure_ascii=False))
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                raw = sock.recv()
            except websocket.WebSocketTimeoutException:
                continue
            if not raw:
                break
            msg = json.loads(raw)
            if isinstance(msg, list) and len(msg) >= 4 and msg[0] == "OK" and msg[1] == event["id"]:
                return msg[2] is True
        return False
    finally:
        sock.close()


def still_catalogued(torrent_id: Any) -> bool:
    """False when the torrent left the catalogue (moderation, deletion) since a list or a sheet showed it."""
    try:
        with closing(ro(config.FACET_DB)) as db:
            return (
                db.execute("SELECT 1 FROM torrents t WHERE t.id=? AND " + SANCTION_FREE, (torrent_id,)).fetchone()
                is not None
            )
    except Exception:
        return True


SANCTION_NOTICE = "Retiré par la modération : ne sera plus envoyé."

#: Reason given when the security database cannot be read: nothing is sent (fail closed), nothing is deleted.
SANCTION_UNREADABLE = "registre des sanctions illisible : envoi suspendu"


def event_hashes(event: dict) -> list:
    """Info hashes an announcement refers to: its x/btih/infohash tags and the magnet link given as content."""
    tags = [t for t in event.get("tags", []) if isinstance(t, list) and len(t) > 1]
    hashes = {str(t[1]).lower() for t in tags if t[0] in ("x", "btih", "infohash")}
    found = re.match(r"(?i)magnet:\?.*?xt=urn:btih:([0-9a-f]{40})(?![0-9a-f])", str(event.get("content", "")).strip())
    if found:
        hashes.add(found.group(1).lower())
    return sorted(h for h in hashes if re.fullmatch(config.INFOHASH_RE, h))


def sanction_reason(event: dict) -> str:
    """Why an announcement (kind 2003) or a bulletin (kind 30023) may not be sent to relays: its author, its
    identifier or one of its info hashes is under a sanction N1 (or under a purge not finished), or, for a
    bulletin, an event it cites was removed by the moderation. Fail closed: when the security database cannot
    be read, SANCTION_UNREADABLE (nothing is sent; callers keep the queues as they are). Empty when nothing forbids
    it. An unsigned event (no identifier yet) is checked on its info hashes. Never touches the network."""
    kind = event.get("kind")
    if kind not in (2003, 30023):
        return ""
    try:
        with closing(open_ro()) as db:
            if kind == 30023:
                cited = [
                    str(t[1])
                    for t in event.get("tags", [])
                    if isinstance(t, list) and len(t) > 1 and t[0] == "e" and re.fullmatch(r"[a-f0-9]{64}", str(t[1]))
                ]
                for ident in cited:
                    found = sanction_target(db, "", ident)
                    if found == TARGET_UNREADABLE:
                        return SANCTION_UNREADABLE
                    if (
                        found
                        or db.execute(
                            "SELECT 1 FROM sec.vcggtx_moderation_members WHERE event_id=?", (ident,)
                        ).fetchone()
                    ):
                        return "un torrent cité a été retiré par la modération"
                return ""
            found = sanction_target(db, str(event.get("pubkey", "")), str(event.get("id", "")), event_hashes(event))
    except (sqlite3.Error, OSError, SecurityUnavailable):
        return SANCTION_UNREADABLE
    if found == TARGET_UNREADABLE:
        return SANCTION_UNREADABLE
    return "sanction active : " + SANCTION_LABELS[found] if found else ""


def sanctioned(reason: str) -> bool:
    """True for a real sanction, False for none and for an unreadable registry (the queues are kept)."""
    return bool(reason) and reason != SANCTION_UNREADABLE


def purge_sanctioned_pending() -> int:
    """Remove from the queue of publications to resend those the moderation forbids. Returns how many."""
    folder = Path.home() / ".config/vercinggtorix/pending"
    removed = 0
    for path in sorted(folder.glob("*.json")):
        try:
            record = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if sanctioned(sanction_reason(record.get("event") or {})):
            path.unlink(missing_ok=True)
            removed += 1
    return removed


def evict_sanctioned_local() -> dict:
    """Eviction N1 in the user space of this machine, after a sanction and when the interface starts: the
    publications to resend, the drafts (and those of the bin) and the journal of the uploads lose what a sanction
    forbids; the bin keeps only identifiers and relays. Local only: nothing is sent, no deletion is asked of the
    relays. Nothing is touched while the registry cannot be read. Returns the counts by place."""
    counts = {"reprises": 0, "brouillons": 0, "journal": 0}
    probe = sanction_reason({"kind": 2003, "tags": []})
    if probe == SANCTION_UNREADABLE:
        return counts
    counts["reprises"] = purge_sanctioned_pending()
    for trash in (False, True):
        for path in sorted(drafts_folder(trash).glob("*.json")):
            try:
                if path.is_symlink() or not path.is_file():
                    continue
                event = json.loads(path.read_text()).get("event") or {}
            except (OSError, ValueError, AttributeError):
                continue
            if isinstance(event, dict) and sanctioned(sanction_reason(dict(event, kind=event.get("kind", 2003)))):
                path.unlink(missing_ok=True)
                counts["brouillons"] += 1
    try:
        journal = upload_journal()
    except (OSError, ValueError):
        journal = {}
    kept = {}
    for ident, record in journal.items():
        event = record.get("event") if isinstance(record, dict) else None
        if isinstance(event, dict) and sanctioned(sanction_reason(event)):
            counts["journal"] += 1
            continue
        kept[ident] = record
    if counts["journal"]:
        write_private_json(Path.home() / ".config/vercinggtorix/uploads.json", kept)
    return counts


def relay_accepts(event: dict, relay: str) -> bool:
    """True when the relay accepts the event; a sanctioned event is never sent."""
    if sanction_reason(event):
        return False  # nothing sanctioned leaves this machine, whatever the path
    if tor_endpoint():
        try:
            return tor_publish(event, relay)
        except Exception:
            return False
    try:
        result = subprocess.run(
            [provider_path(), "event", relay],
            input=json.dumps(event),
            text=True,
            capture_output=True,
            env={k: v for k, v in os.environ.items() if not k.startswith("NOSTR_")},
            timeout=60,
        )
        return result.returncode == 0 and bool(re.search(r"\bsuccess\.", result.stderr, re.IGNORECASE))
    except subprocess.TimeoutExpired:
        return False


def torrent_info_bytes(data: bytes) -> bytes:
    # Return original bencoded info dictionary bytes, not a reconstruction.
    """Raw info dictionary of a torrent file."""

    def end(i: int, depth: int = 0) -> int:
        if depth > 64 or i >= len(data):
            raise ValueError("Bencode invalide.")
        if data[i : i + 1] == b"i":
            j = data.index(b"e", i + 1)
            int(data[i + 1 : j])
            return j + 1
        if data[i : i + 1] in (b"l", b"d"):
            j = i + 1
            while data[j : j + 1] != b"e":
                j = end(j, depth + 1)
            return j + 1
        j = data.index(b":", i)
        n = int(data[i:j])
        if n < 0 or j + 1 + n > len(data):
            raise ValueError("Bencode invalide.")
        return j + 1 + n

    if not data.startswith(b"d"):
        raise ValueError("Fichier torrent invalide.")
    i = 1
    while data[i : i + 1] != b"e":
        j = end(i)
        k = end(j)
        if data[i:j] == b"4:info" and data[j : j + 1] == b"d":
            return data[j:k]
        i = k
    raise ValueError("Dictionnaire info absent.")


def qbit_enabled() -> bool:
    """The qBittorrent link is optional and off until the user turns it on."""
    try:
        return publication_settings().get("qbit_enabled") is True
    except Exception:
        return False


def qbit_add(url: str, username: str, password: str, magnet: str, output: str = "") -> Any:
    """Sends a magnet to qBittorrent (optional link)."""
    if not qbit_enabled():
        raise ValueError("Liaison qBittorrent désactivée (./vercinggtorix.sh config, rubrique 7).")
    from http.cookiejar import CookieJar
    from urllib.parse import urlsplit

    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or u.query or u.fragment:
        raise ValueError("URL WebUI invalide.")
    if u.scheme == "http" and u.hostname not in ("localhost", "127.0.0.1", "::1") and password:
        import ipaddress
        import socket

        try:
            address = ipaddress.ip_address(u.hostname)
            with socket.socket(
                socket.AF_INET6 if address.version == 6 else socket.AF_INET, socket.SOCK_STREAM
            ) as local:
                local.bind((str(address), 0))
        except (ValueError, OSError):
            raise ValueError("Utiliser HTTPS pour envoyer un mot de passe à une adresse distante.") from None

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        """Handler that refuses redirections."""

        def redirect_request(self, *args: Any, **kwargs: Any) -> None:
            return None

    base = url.rstrip("/")
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), NoRedirect(), urllib.request.HTTPCookieProcessor(CookieJar())
    )

    def post(path: str, data: Any) -> tuple:
        req = urllib.request.Request(
            base + path, data=urlencode(data).encode(), headers={"Referer": base, "Origin": u.scheme + "://" + u.netloc}
        )
        with opener.open(req, timeout=15) as response:
            return response.status, response.read(1024)

    if username or password:
        status, body = post("/api/v2/auth/login", {"username": username, "password": password})
        if status != 204 and body.strip() != b"Ok.":
            raise ValueError("Authentification qBittorrent refusée.")
    if not magnet_ok(magnet):
        raise ValueError("Magnet invalide.")
    if output:
        from hashlib import sha1
        from urllib.parse import parse_qs

        xt = parse_qs(urlsplit(magnet).query).get("xt", [""])[0]
        hash_ = xt.removeprefix("urn:btih:").lower()
        if not re.fullmatch(r"[a-f0-9]{40}", hash_):
            raise ValueError("Infohash v1 invalide.")
        req = urllib.request.Request(
            base + "/api/v2/torrents/export?" + urlencode({"hash": hash_}), headers={"Referer": base}
        )
        with opener.open(req, timeout=15) as response:
            data = response.read(32 * 1024 * 1024 + 1)
        if len(data) > 32 * 1024 * 1024 or sha1(torrent_info_bytes(data)).hexdigest() != hash_:
            raise ValueError("Fichier .torrent exporté non conforme.")
        path = Path(output).expanduser()
        with path.open("xb") as f:
            f.write(data)
        return path
    status, body = post("/api/v2/torrents/add", {"urls": magnet})
    if body.strip() not in (b"", b"Ok."):
        raise ValueError("Ajout qBittorrent refusé.")
    return status


def current_pubkey() -> str:
    """Public key of the active identity."""
    try:
        npub = SESSION_IDENTITY.get("npub", "")
        if re.fullmatch(r"[a-f0-9]{64}", npub):
            return npub
        if not npub.startswith("npub1"):
            return ""
        data = [NIP49_ALPHABET.index(c) for c in npub[5:]]
        prefix = [ord(c) >> 5 for c in "npub"] + [0] + [ord(c) & 31 for c in "npub"]
        if nip49_polymod(prefix + data) != 1:
            return ""
        raw = bytes(nip49_bits(data[:-6], 5, 8, False))
        return raw.hex() if len(raw) == 32 else ""
    except Exception:
        return ""


def owned_torrent_ids() -> set:
    """Identifiers of the announcements of the active identity."""
    pub = current_pubkey()
    if not pub:
        return set()
    try:
        with closing(ro(config.FACET_DB)) as db:
            return {
                r[0]
                for r in db.execute("SELECT DISTINCT torrent_id FROM torrent_uploads WHERE uploader_npub=?", (pub,))
            }
    except sqlite3.Error:
        return set()


def upload_journal() -> dict:
    """Journal of the uploads of the user."""
    path = Path.home() / ".config/vercinggtorix/uploads.json"
    return json.loads(path.read_text()) if path.exists() else {}


def remember_upload(event: dict | None, relays: Any, torrent: Any, source: Any, withdrawn: Any = None) -> None:
    """Records an upload in the journal."""
    import tempfile

    path = Path.home() / ".config/vercinggtorix/uploads.json"
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    records = upload_journal()
    if withdrawn and withdrawn in records:
        records[withdrawn]["withdrawn"] = True
    if event:
        records[event["id"]] = {"event": event, "relays": relays, "torrent": torrent, "source": source}
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(records, f, ensure_ascii=False)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def trash_journal() -> dict:
    """Announcements whose deletion (NIP-09) was requested from here and accepted by at least one relay."""
    path = Path.home() / ".config/vercinggtorix/corbeille.json"
    try:
        return json.loads(path.read_text()) if path.exists() else {}
    except ValueError:
        return {}


def remember_trash(event_id: str, relays: Any, reason: str) -> None:
    """Records a withdrawn upload in the trash."""
    import tempfile
    import time

    if not re.fullmatch(r"[a-f0-9]{64}", event_id) or not relays:
        return
    path = Path.home() / ".config/vercinggtorix/corbeille.json"
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    records = trash_journal()
    entry = records.setdefault(event_id, {"at": int(time.time()), "relays": [], "reason": reason})
    entry["relays"] = list(dict.fromkeys(entry["relays"] + list(relays)))
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(records, f, ensure_ascii=False)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def write_private_json(path: Path, records: Any) -> None:
    """Writes records atomically with mode 0600."""
    import tempfile

    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(records, f, ensure_ascii=False)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def restore_upload(event_id: str) -> None:
    """Bin → My uploads. Nothing is published: the deletion asked of the relays stays in force until a replacement is published."""
    if not re.fullmatch(r"[a-f0-9]{64}", event_id):
        raise ValueError("Identifiant d'annonce invalide.")
    trash = trash_journal()
    trash.pop(event_id, None)
    write_private_json(Path.home() / ".config/vercinggtorix/corbeille.json", trash)
    journal = upload_journal()
    if event_id in journal:
        journal[event_id]["withdrawn"] = False
        journal[event_id]["restored"] = True
        write_private_json(Path.home() / ".config/vercinggtorix/uploads.json", journal)


def purge_trash(event_ids: Any) -> None:
    """Definitive removal from the bin: the local record is erased and the identifier is remembered so it never comes back from the catalogue."""
    import time

    trash = trash_journal()
    journal = upload_journal()
    for event_id in event_ids:
        if not re.fullmatch(r"[a-f0-9]{64}", event_id):
            raise ValueError("Identifiant d'annonce invalide.")
        entry = trash.setdefault(event_id, {"at": int(time.time()), "relays": [], "reason": "Suppression définitive"})
        entry["purged"] = True
        journal.pop(event_id, None)
    write_private_json(Path.home() / ".config/vercinggtorix/corbeille.json", trash)
    write_private_json(Path.home() / ".config/vercinggtorix/uploads.json", journal)


def split_uploads(results: dict, journal: dict, trash: dict, wanted: bool) -> list:
    """Keeps the announcements still published (wanted False) or those sent to the bin (wanted True); purged ones are in neither."""
    kept = []
    for eventid, d in results.items():
        if trash.get(eventid, {}).get("purged"):
            continue
        gone = eventid in trash or bool(journal.get(eventid, {}).get("withdrawn"))
        if gone != wanted:
            continue
        d["_trash"] = trash.get(eventid, {})
        d["_restored"] = bool(journal.get(eventid, {}).get("restored"))
        kept.append(d)
    return sorted(kept, key=lambda d: str(d.get("last_publication") or ""), reverse=True)


# Records set aside by the last call of ``my_uploads`` (journal lines without relay or content) and of ``list_drafts``
# (unreadable files); the screens report them.
SKIPPED: dict[str, int] = {"uploads": 0, "drafts": 0}


def my_uploads(trash: bool = False) -> list:
    """Uploads of the active identity, or its trash. A journal record without event, relay or content is set aside
    (counted in ``SKIPPED["uploads"]``) instead of failing the whole list."""
    SKIPPED["uploads"] = 0
    pub = current_pubkey()
    if not pub:
        return []
    results = {}
    journal = upload_journal()
    with closing(ro(config.FACET_DB)) as db:
        for row in db.execute(
            "SELECT t.*,u.nostr_event_id AS own_event,u.relay_url AS own_relay FROM torrents t JOIN torrent_uploads u ON u.torrent_id=t.id WHERE u.uploader_npub=?",
            (pub,),
        ):
            d = fill_origin(db, dict(row))
            eventid = d["own_event"]
            upload = {"event_id": eventid, "pubkey": pub, "relay_url": d["own_relay"]}
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='vcggtx_announcements'").fetchone():
                meta = announcement_meta(db, eventid)
                if meta:
                    upload.update(dict(meta))
            d["_uploads"] = [upload]
            d["_local"] = journal.get(eventid, {})
            results[eventid] = d
    for eventid, record in journal.items():
        try:
            ev = record["event"]
            relay, content, tags = record["relays"][0], ev["content"], ev["tags"]
            if ev["pubkey"] != pub or eventid in results:
                continue
            _ = ev["created_at"]
        except (KeyError, IndexError, TypeError):
            SKIPPED["uploads"] += 1
            continue

        def first(k: str, tags: list = tags) -> str:
            return next((t[1] for t in tags if len(t) > 1 and t[0] == k), "")

        files = [{"name": t[1], "size": int(t[2])} for t in tags if len(t) > 2 and t[0] == "file"]
        size = sum(f["size"] for f in files)
        title = first("title")
        hash_ = first("x")
        magnet = build_magnet(hash_, title, size, [t[1] for t in tags if len(t) > 1 and t[0] == "tracker"])
        date = datetime.fromtimestamp(ev["created_at"], timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        results[eventid] = {
            "name": title,
            "info_hash": hash_,
            "size": size,
            "magnet_uri": magnet,
            "last_publication": date,
            "files": json.dumps(files),
            "tags": ", ".join(t[1] for t in tags if len(t) > 1 and t[0] == "t"),
            "_uploads": [
                {
                    "event_id": eventid,
                    "pubkey": pub,
                    "relay_url": relay,
                    "description": content,
                    "tags": json.dumps(tags),
                }
            ],
            "_local": record,
        }
    return split_uploads(results, journal, trash_journal(), trash)


def pending_publications() -> list:
    """Publications not yet accepted by every relay."""
    folder = Path.home() / ".config/vercinggtorix/pending"
    return [json.loads(p.read_text()) for p in sorted(folder.glob("*.json"))]


def discard_pending_publication(event: dict) -> None:
    """Removes a publication from the queue to retry."""
    (Path.home() / ".config/vercinggtorix/pending" / (str(event.get("id", "")) + ".json")).unlink(missing_ok=True)


def save_pending_publication(event: dict, relays: list, accepted: list, paths: tuple) -> None:
    """Keeps a publication to retry."""
    import tempfile

    folder = Path.home() / ".config/vercinggtorix/pending"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not re.fullmatch(r"[a-f0-9]{64}", event["id"]):
        raise ValueError("ID invalide")
    path = folder / (event["id"] + ".json")
    if sanctioned(sanction_reason(event)) or all(r in accepted for r in relays):
        path.unlink(missing_ok=True)
        return
    fd, tmp = tempfile.mkstemp(dir=folder)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(dict(event=event, relays=relays, accepted=accepted, paths=paths), f)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def seed_validation(torrent: Any, savepath: Any, expected: str) -> tuple:
    """Checks that the .torrent matches the infohash of the announcement (ValueError otherwise)."""
    import hashlib

    data = Path(torrent).expanduser().read_bytes()
    info = torrent_info_bytes(data)
    if hashlib.sha1(info).hexdigest() != expected:
        raise ValueError("Infohash du .torrent différent de l’annonce.")

    def decode(i: int) -> tuple:
        c = info[i : i + 1]
        if c == b"i":
            j = info.index(b"e", i)
            return int(info[i + 1 : j]), j + 1
        if c in (b"l", b"d"):
            arr = []
            i += 1
            while info[i : i + 1] != b"e":
                v, i = decode(i)
                arr.append(v)
            return (dict(zip(arr[::2], arr[1::2])) if c == b"d" else arr), i + 1
        j = info.index(b":", i)
        n = int(info[i:j])
        return info[j + 1 : j + 1 + n], j + 1 + n

    meta, _ = decode(0)
    root = Path(savepath).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Le dossier de sauvegarde doit exister.")

    def component(v: Any) -> Any:
        x = v.decode("utf-8")
        if x in ("", ".", "..") or "/" in x or "\\" in x or "\x00" in x:
            raise ValueError("Chemin torrent dangereux.")
        return x

    name = component(meta[b"name"])
    entries = (
        [([name] + [component(x) for x in f[b"path"]], f[b"length"]) for f in meta[b"files"]]
        if b"files" in meta
        else [([name], meta[b"length"])]
    )
    piece = meta[b"piece length"]
    pieces = meta[b"pieces"]
    if not 0 < piece <= 64 * 1024 * 1024:
        raise ValueError("Taille de pièce invalide.")
    buf = bytearray()
    hashes = []
    for parts, size in entries:
        path = root
        for part in parts:
            path = path / part
            if path.is_symlink():
                raise ValueError("Lien symbolique refusé : " + str(path))
        if not path.is_file() or path.stat().st_size != size:
            raise ValueError("Fichier absent ou taille incorrecte : " + str(path))
        with path.open("rb") as f:
            while chunk := f.read(piece - len(buf)):
                buf.extend(chunk)
                if len(buf) == piece:
                    hashes.append(hashlib.sha1(buf).digest())
                    buf.clear()
    if buf:
        hashes.append(hashlib.sha1(buf).digest())
    if b"".join(hashes) != pieces:
        raise ValueError("Empreintes des données incorrectes.")
    return data, str(root)


def qbit_seed(url: str, user: str, password: str, torrent: Any, savepath: Any, expected: str) -> str:
    """Asks qBittorrent to seed a torrent."""
    if not qbit_enabled():
        raise ValueError("Liaison qBittorrent désactivée (./vercinggtorix.sh config, rubrique 7).")
    import ipaddress
    import socket
    import time
    import uuid
    from http.cookiejar import CookieJar
    from urllib.parse import urlsplit

    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or u.query or u.fragment:
        raise ValueError("URL WebUI invalide.")
    try:
        addr = ipaddress.ip_address("127.0.0.1" if u.hostname == "localhost" else u.hostname)
        with socket.socket(socket.AF_INET6 if addr.version == 6 else socket.AF_INET, socket.SOCK_STREAM) as local:
            local.bind((str(addr), 0))
    except (ValueError, OSError):
        raise ValueError("La mise en partage exige qBittorrent sur cette machine.") from None
    data, root = seed_validation(torrent, savepath, expected)

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        """Handler that refuses redirections."""

        def redirect_request(self, *args: Any, **kwargs: Any) -> None:
            return None

    base = url.rstrip("/")
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), NoRedirect(), urllib.request.HTTPCookieProcessor(CookieJar())
    )

    def request(path: str, fields: Any = None, raw: Any = None, ctype: Any = None) -> bytes:
        headers = {"Referer": base, "Origin": u.scheme + "://" + u.netloc}
        if ctype:
            headers["Content-Type"] = ctype
        req = urllib.request.Request(
            base + path,
            data=raw if raw is not None else urlencode(fields).encode() if fields is not None else None,
            headers=headers,
        )
        with opener.open(req, timeout=15) as response:
            return response.read()

    if user or password:
        if request("/api/v2/auth/login", {"username": user, "password": password}).strip() != b"Ok.":
            raise ValueError("Authentification refusée.")

    def state() -> Any:
        return json.loads(request("/api/v2/torrents/info?" + urlencode({"hashes": expected})))

    if state():
        raise ValueError("Torrent déjà présent dans qBittorrent ; aucun changement effectué.")
    boundary = uuid.uuid4().hex
    body = b""
    for k, v in {
        "savepath": root,
        "stopped": "true",
        "skip_checking": "false",
        "autoTMM": "false",
        "contentLayout": "Original",
    }.items():
        body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n').encode()
    body += (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="torrents"; filename="publication.torrent"\r\nContent-Type: application/x-bittorrent\r\n\r\n'
        ).encode()
        + data
        + b"\r\n"
        + f"--{boundary}--\r\n".encode()
    )
    if request("/api/v2/torrents/add", raw=body, ctype="multipart/form-data; boundary=" + boundary).strip() not in (
        b"",
        b"Ok.",
    ):
        raise ValueError("Ajout refusé.")
    for _ in range(20):
        rows = state()
        if rows:
            break
        time.sleep(1)
    else:
        raise ValueError("Ajout non confirmé.")
    request("/api/v2/torrents/recheck", {"hashes": expected})
    seen_check = False
    for _ in range(60):
        rows = state()
        if rows and rows[0].get("state") in ("checkingUP", "checkingDL", "checkingResumeData"):
            seen_check = True
        if (
            seen_check
            and rows
            and rows[0].get("state") in ("stoppedUP", "pausedUP")
            and rows[0].get("progress") == 1
            and rows[0].get("amount_left") == 0
        ):
            request("/api/v2/torrents/start", {"hashes": expected})
            return "Données vérifiées à 100 % ; démarrage du partage demandé."
        time.sleep(1)
    return "Torrent ajouté arrêté. Vérification qBittorrent non confirmée à 100 % ; ne démarrer qu’après vérification."


def bencode(value: Any) -> bytes:
    """Bencodes a value."""
    if isinstance(value, int):
        return b"i" + str(value).encode() + b"e"
    if isinstance(value, str):
        value = value.encode("utf-8")
    if isinstance(value, bytes):
        return str(len(value)).encode() + b":" + value
    if isinstance(value, list):
        return b"l" + b"".join(map(bencode, value)) + b"e"
    if isinstance(value, dict):
        return b"d" + b"".join(bencode(k) + bencode(value[k]) for k in sorted(value)) + b"e"
    raise TypeError("Type bencode invalide")


def make_torrent(
    source: Any,
    output: Any,
    trackers: list,
    title: str,
    description: str,
    references: Any,
    keywords: Any,
    nfo: bool = False,
    progress: Any = None,
    cancelled: Any = None,
    overwrite: bool = False,
    exclude_nfo: bool = False,
) -> dict:
    """Creates a .torrent file and its NIP-35 announcement."""
    import hashlib
    import stat

    source = Path(source).expanduser().absolute()
    output = Path(output).expanduser().absolute()
    if source.is_symlink() or not (source.is_file() or source.is_dir()):
        raise ValueError("Source invalide ou lien symbolique")
    if output.is_symlink() or (output.exists() and (not overwrite or not output.is_file())):
        raise ValueError("Destination existante : aucun écrasement autorisé.")
    if output == source:
        raise ValueError("La destination ne peut être la source.")
    if output.suffix.lower() != ".torrent":
        raise ValueError("La destination doit être un fichier .torrent.")
    if cancelled and cancelled():
        raise InterruptedError("Calcul interrompu")
    if nfo:
        if source.is_file():
            raise ValueError("Pour ajouter un NFO, sélectionner un dossier contenant le média.")
        nfo_path = source / (source.name + ".nfo")
        if not nfo_path.exists():
            with nfo_path.open("x", encoding="utf-8") as f:
                f.write(title + "\n\n" + description + "\n" + "\n".join(references) + "\n")
    directory = source.is_dir()
    files = sorted(source.rglob("*")) if directory else [source]
    entries = []
    for path in files:
        if path == output or (exclude_nfo and path.suffix.lower() == ".nfo"):
            continue
        if cancelled and cancelled():
            raise InterruptedError("Calcul interrompu")
        st = path.lstat()
        if stat.S_ISDIR(st.st_mode):
            continue
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"Fichier spécial ou lien refusé : {path}")
        entries.append((path, st))
    total = sum(st.st_size for _, st in entries)
    if not total:
        raise ValueError("Source vide")
    piece_length = 256 * 1024
    while total // piece_length > 4096 and piece_length < 16 * 1024 * 1024:
        piece_length *= 2
    pieces, buf = [], bytearray()
    done = 0
    if progress:
        progress(0, total)
    for path, st in entries:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as f:
            while chunk := f.read(piece_length - len(buf)):
                if cancelled and cancelled():
                    raise InterruptedError("Calcul interrompu")
                done += len(chunk)
                if progress:
                    progress(done, total)
                buf.extend(chunk)
                if len(buf) == piece_length:
                    pieces.append(hashlib.sha1(buf).digest())
                    buf.clear()
            after = os.fstat(f.fileno())
        if (st.st_ino, st.st_dev, st.st_size, st.st_mtime_ns) != (
            after.st_ino,
            after.st_dev,
            after.st_size,
            after.st_mtime_ns,
        ):
            raise ValueError("Source modifiée pendant le calcul")
    if buf:
        pieces.append(hashlib.sha1(buf).digest())
    info: dict[str, Any] = {"name": source.name, "piece length": piece_length, "pieces": b"".join(pieces)}
    if directory:
        info["files"] = [{"length": st.st_size, "path": list(path.relative_to(source).parts)} for path, st in entries]
    else:
        info["length"] = total
    digest = hashlib.sha1(bencode(info)).hexdigest()
    meta: dict[str, Any] = {"info": info}
    if trackers:
        meta.update({"announce": trackers[0], "announce-list": [[t] for t in trackers]})
    tags = [["title", title], ["x", digest]]
    tags += [["file", str(path.relative_to(source.parent)), str(st.st_size)] for path, st in entries]
    tags += [["tracker", t] for t in trackers] + [["i", r] for r in references] + [["t", t] for t in keywords]
    event = {"kind": 2003, "content": description, "tags": tags}
    data = bencode(meta)
    if cancelled and cancelled():
        raise InterruptedError("Calcul interrompu")
    output.parent.mkdir(parents=True, exist_ok=True)
    if overwrite:
        import tempfile

        fd, tmp = tempfile.mkstemp(dir=output.parent)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            if cancelled and cancelled():
                raise InterruptedError("Calcul interrompu")
            os.replace(tmp, output)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    else:
        with output.open("xb") as f:
            f.write(data)
    return event


def import_torrent(path: str | Path) -> tuple:
    """Parse bounded, public BitTorrent v1 metadata; hash the original info bytes."""
    path = Path(path).expanduser().absolute()
    torrent_file_check(path)
    data = path.read_bytes()
    try:
        return parse_torrent(data)
    except ValueError:
        raise
    except (KeyError, IndexError, TypeError, AttributeError, RecursionError, UnicodeError, OverflowError):
        raise ValueError("Ce fichier n’est pas un torrent valide : contenu illisible.") from None


def torrent_file_check(path: Path) -> None:
    """Says exactly why a selection cannot be a .torrent, before anything but its first byte is read."""
    if path.is_dir():
        raise ValueError("C’est un dossier : sélectionner un fichier .torrent dans l’arborescence.")
    if not path.is_file() or path.is_symlink():
        raise ValueError("Sélectionner un fichier .torrent (ni lien, ni fichier spécial).")
    if path.suffix.lower() != ".torrent":
        raise ValueError("Ce fichier n’a pas l’extension .torrent : " + clean(path.name))
    size = path.stat().st_size
    if size > 32 * 1024 * 1024:
        raise ValueError(
            f"Fichier trop volumineux pour un .torrent : {human_size(size)} (limite 32 Mio). Il n’a pas été lu."
        )
    with path.open("rb") as handle:
        if handle.read(1) != b"d":
            raise ValueError("Ce fichier porte l’extension .torrent mais n’en est pas un : contenu non reconnu.")


def parse_torrent(data: bytes) -> tuple:
    """Parses and bounds a .torrent file; any error is « not a valid torrent »."""
    import hashlib

    def decode(i: int, depth: int = 0) -> tuple:
        if depth > 64 or i >= len(data):
            raise ValueError("Bencode invalide.")
        c = data[i : i + 1]
        if c == b"i":
            j = data.find(b"e", i + 1)
            if j < 0 or j - i > 24:
                raise ValueError("Bencode invalide.")
            return int(data[i + 1 : j]), j + 1
        if c in (b"l", b"d"):
            arr = []
            i += 1
            while data[i : i + 1] != b"e":
                v, i = decode(i, depth + 1)
                arr.append(v)
            if c == b"d":
                if (
                    len(arr) % 2
                    or any(not isinstance(k, bytes) for k in arr[::2])
                    or len(set(arr[::2])) != len(arr[::2])
                ):
                    raise ValueError("Dictionnaire bencode invalide.")
                return dict(zip(arr[::2], arr[1::2])), i + 1
            return arr, i + 1
        j = data.find(b":", i, i + 12)
        if j < 0 or not data[i:j].isdigit():
            raise ValueError("Bencode invalide.")
        n = int(data[i:j])
        if j + 1 + n > len(data):
            raise ValueError("Bencode invalide.")
        return data[j + 1 : j + 1 + n], j + 1 + n

    meta, end = decode(0)
    if end != len(data) or not isinstance(meta, dict) or not isinstance(meta.get(b"info"), dict):
        raise ValueError("Ce fichier n’est pas un torrent valide : dictionnaire « info » absent.")
    info = meta[b"info"]
    if info.get(b"private", 0):
        raise ValueError("Torrent privé : publication publique interdite.")
    if b"meta version" in info or b"pieces" not in info:
        raise ValueError("Torrent v1 uniquement (v2/hybride non pris en charge).")

    def component(v: Any) -> Any:
        x = v.decode("utf-8")
        if x in ("", ".", "..") or "/" in x or "\\" in x or any(ord(c) < 32 or ord(c) == 127 for c in x):
            raise ValueError("Chemin torrent invalide.")
        return x

    name = component(info[b"name"])
    if b"files" in info:
        entries = [([name] + [component(x) for x in f[b"path"]], f[b"length"]) for f in info[b"files"]]
    else:
        entries = [([name], info[b"length"])]
    if not entries or any(not isinstance(n, int) or n < 0 for _, n in entries):
        raise ValueError("Taille de fichier invalide.")
    if len({tuple(parts) for parts, _ in entries}) != len(entries):
        raise ValueError("Chemins dupliqués.")
    total = sum(n for _, n in entries)
    piece = info[b"piece length"]
    pieces = info[b"pieces"]
    if (
        not isinstance(piece, int)
        or not 0 < piece <= 64 * 1024 * 1024
        or not isinstance(pieces, bytes)
        or total <= 0
        or len(pieces) != 20 * ((total + piece - 1) // piece)
    ):
        raise ValueError("Empreintes torrent invalides.")
    trackers = []
    raw = ([meta[b"announce"]] if b"announce" in meta else []) + [
        x for tier in meta.get(b"announce-list", []) for x in tier
    ]
    for v in raw:
        tracker = v.decode("utf-8")
        if not tracker:
            continue
        trackers.extend(publication_urls(tracker, ("http", "https", "udp")))
    trackers = list(dict.fromkeys(trackers))
    h = hashlib.sha1(torrent_info_bytes(data)).hexdigest()
    ev = {
        "kind": 2003,
        "content": meta.get(b"comment", b"").decode("utf-8", errors="replace"),
        "tags": [["title", name], ["x", h]]
        + [["file", "/".join(parts), str(n)] for parts, n in entries]
        + [["tracker", t] for t in trackers],
    }
    return ev, trackers


def media_mismatch(root: Path, event: dict) -> str | None:
    """None when `root` holds exactly what the torrent describes (same layout, same sizes), else the reason in plain words."""
    files = [(t[1], int(t[2])) for t in event["tags"] if len(t) > 2 and t[0] == "file"]
    if not files:
        return "le torrent ne décrit aucun fichier"
    root = Path(root).expanduser()
    if root.is_symlink():
        return "lien symbolique refusé"
    if "/" not in files[0][0] and len(files) == 1:
        if not root.is_file():
            return "le torrent décrit un fichier, pas un dossier"
        return (
            None
            if root.stat().st_size == files[0][1]
            else f"taille différente ({human_size(root.stat().st_size)} au lieu de {human_size(files[0][1])})"
        )
    if not root.is_dir():
        return "le torrent décrit un dossier, pas un fichier"
    for path, size in files:
        parts = path.split("/")[1:]
        if not parts:
            return "chemin inattendu dans le torrent"
        target = root.joinpath(*parts)
        if target.is_symlink():
            return "lien symbolique refusé : " + clean(str(target))
        if not target.is_file():
            return "fichier absent : " + clean("/".join(parts))
        if target.stat().st_size != size:
            return "taille différente : " + clean("/".join(parts))
    return None


def find_media_beside(torrent: str, event: dict) -> Path | None:
    """The media a .torrent describes, looked for next to it (same name, same layout and sizes). None when not found."""
    files = [t[1] for t in event["tags"] if len(t) > 2 and t[0] == "file"]
    if not files:
        return None
    candidate = Path(torrent).expanduser().absolute().parent / files[0].split("/")[0]
    try:
        return candidate if media_mismatch(candidate, event) is None else None
    except OSError:
        return None


def draft_path(event: dict) -> Path:
    """Path of the draft of an announcement."""
    h = next((t[1] for t in event["tags"] if len(t) > 1 and t[0] == "x"), "")
    if not re.fullmatch(r"[a-f0-9]{40}", h):
        raise ValueError("Infohash du brouillon invalide.")
    return Path.home() / ".config/vercinggtorix/drafts" / (h + ".json")


def save_draft(event: dict, paths: tuple, form: dict) -> Path:
    """Writes the draft of an announcement."""
    import tempfile

    p = draft_path(event)
    p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump({"event": event, "paths": list(paths), "form": form}, f, ensure_ascii=False)
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return p


def save_form_draft(form: dict, existing: Any = None) -> Path:
    """Writes the draft of a form."""
    import tempfile
    import uuid

    folder = Path.home() / ".config/vercinggtorix/drafts"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    p = Path(existing) if existing else folder / ("form-" + uuid.uuid4().hex + ".json")
    fd, tmp = tempfile.mkstemp(dir=folder)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump({"event": None, "paths": [], "form": form}, f, ensure_ascii=False)
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return p


def read_draft(path: Path) -> dict:
    """Reads a draft."""
    p = Path(path)
    if p.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("Brouillon trop volumineux.")
    d = json.loads(p.read_text())
    ev = d["event"]
    paths = d["paths"]
    if ev is None and isinstance(d.get("form"), dict) and paths == []:
        d["draft_file"] = str(p)
        return d
    if ev.get("kind") != 2003 or not isinstance(ev.get("tags"), list) or len(paths) != 2:
        raise ValueError("Brouillon invalide.")
    actual, _ = import_torrent(paths[0])
    # Never publish a stale draft referring to a substituted .torrent.
    if draft_path(actual).name != draft_path(ev).name:
        raise ValueError("Le .torrent du brouillon a changé.")
    if [t for t in actual["tags"] if t[0] == "file"] != [t for t in ev["tags"] if t[0] == "file"]:
        raise ValueError("Liste de fichiers du brouillon incohérente.")
    return d


def drafts_folder(trash: bool = False) -> Path:
    """Folder of the drafts, or of the drafts put in the bin."""
    folder = Path.home() / ".config/vercinggtorix/drafts"
    return folder / "corbeille" if trash else folder


def list_drafts(trash: bool = False) -> list:
    """The drafts (or those of the bin) as dicts: path, title, kind ('formulaire' or 'torrent créé'), reference.
    A file that cannot be read is left out and counted in ``SKIPPED["drafts"]``. Most recently modified first."""
    folder = drafts_folder(trash)
    SKIPPED["drafts"] = 0
    rows = []
    for p in folder.glob("*.json"):
        try:
            if p.is_symlink() or not p.is_file() or p.stat().st_size > 32 * 1024 * 1024:
                continue
            d = json.loads(p.read_text())
            event = d["event"]
            title = (
                next(t[1] for t in event["tags"] if t[0] == "title")
                if event
                else (d.get("form") or {}).get("title") or "Sans titre"
            )
            rows.append(
                {
                    "path": str(p),
                    "title": title,
                    "kind": "torrent créé" if event else "formulaire",
                    "ref": p.stem[:12],
                    "mtime": p.stat().st_mtime,
                }
            )
        except (OSError, ValueError, KeyError, StopIteration, TypeError, AttributeError):
            SKIPPED["drafts"] += 1
            continue
    return sorted(rows, key=lambda r: -r["mtime"])


def _draft_files(paths: list, trash: bool) -> list:
    """Checks that every path is a draft file of the folder (no link, no other place) and returns them."""
    folder = drafts_folder(trash).resolve()
    out = []
    for raw in paths:
        p = Path(raw)
        if p.is_symlink() or p.parent.resolve() != folder or p.suffix != ".json" or not p.is_file():
            raise ValueError("Brouillon introuvable ou hors de son dossier : " + p.name)
        out.append(p)
    return out


def trash_drafts(paths: list) -> int:
    """Puts drafts in the bin (moved, not erased). Returns their number."""
    files = _draft_files(paths, False)
    target = drafts_folder(True)
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    for p in files:
        os.replace(p, target / p.name)
    return len(files)


def restore_drafts(paths: list) -> tuple:
    """Brings drafts back from the bin. A draft of the same name already written since (the newer one wins) is not
    overwritten: that file stays in the bin. Returns (restored, kept in the bin)."""
    files = _draft_files(paths, True)
    target = drafts_folder(False)
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    kept = 0
    for p in files:
        if (target / p.name).exists():
            kept += 1
        else:
            os.replace(p, target / p.name)
    return len(files) - kept, kept


def purge_drafts(paths: list) -> int:
    """Erases drafts of the bin for good. Returns their number."""
    files = _draft_files(paths, True)
    for p in files:
        p.unlink()
    return len(files)


def publication_keywords(raw: str) -> list:
    """Normalises typed keywords."""
    return list(
        dict.fromkeys(
            " ".join(v.strip().lstrip("#").split()).lower() for v in raw.split(",") if v.strip().lstrip("#").strip()
        )
    )


def category_references(family: int, code: int | None, custom: str = "") -> list:
    """Reference tags of a category."""
    if not isinstance(code, int) or code // 1000 * 1000 != family:
        code = family
    paths = {
        1000: "game,console",
        2000: "video,movie",
        3000: "audio,music",
        4000: "software",
        5000: "video,tv",
        6000: "adult",
        7000: "book",
        8000: "other",
    }
    suffix = {
        2030: "sd",
        2040: "hd",
        2045: "4k",
        2050: "bluray",
        2060: "3d",
        2070: "dvd",
        2080: "web",
        5020: "foreign",
        5030: "sd",
        5040: "hd",
        5045: "4k",
        5070: "anime",
        7020: "ebook",
        7030: "comic",
        3010: "mp3",
        3040: "lossless",
    }
    path = paths.get(family, "other")
    if code in suffix:
        path += "," + suffix[code]
    if custom:
        path += "," + custom.strip().lower().replace(",", " ")
    return ["tcat:" + path, "newznab:" + str(code)]


def media_reference(url: str) -> str:
    """Extracts the reference of a media from its address."""
    from urllib.parse import urlsplit

    u = urlsplit(url)
    if u.scheme != "https" or u.username or u.password:
        raise ValueError("URL HTTPS de fiche requise")
    host = (u.hostname or "").removeprefix("www.")
    patterns = {
        "imdb.com": ("imdb", r"/title/(tt\d+)"),
        "themoviedb.org": ("tmdb", r"/(movie|tv)/(\d+)(?:[-/]|$)"),
        "thetvdb.com": ("ttvdb", r"/(series|movies)/(\d+)(?:[-/]|$)"),
        "myanimelist.net": ("mal", r"/(anime|manga)/(\d+)(?:/|$)"),
        "anilist.co": ("anilist", r"/(anime|manga)/(\d+)(?:/|$)"),
    }
    if host not in patterns:
        raise ValueError("Site non pris en charge")
    prefix, pattern = patterns[host]
    match = re.match(pattern, u.path)
    if not match:
        raise ValueError("Identifiant numérique introuvable dans l'URL")
    return prefix + ":" + ":".join(match.groups())


METADATA_PROVIDERS = {
    "tmdb": (
        "TMDB",
        "https://www.themoviedb.org/settings/api",
        "Compte, demander une clé API v3 ou un jeton API Read Access (Bearer). Gratuit non commercial, attribution TMDB.",
        True,
    ),
    "omdb": (
        "OMDb",
        "https://www.omdbapi.com/apikey.aspx",
        "Demander FREE, confirmer par courriel. 1000 requêtes/jour, CC BY-NC.",
        True,
    ),
    "tvmaze": (
        "TVmaze",
        "https://www.tvmaze.com/api",
        "Sans clé, séries uniquement, 20 requêtes/10 s, CC BY-SA.",
        False,
    ),
    "musicbrainz": (
        "MusicBrainz",
        "https://musicbrainz.org/doc/MusicBrainz_API",
        "Sans clé, une requête/seconde, données sous licences variables.",
        False,
    ),
    "openlibrary": ("Open Library", "https://openlibrary.org/developers/api", "Sans clé, une requête/seconde.", False),
    "googlebooks": (
        "Google Books",
        "https://console.cloud.google.com/apis/library/books.googleapis.com",
        "Créer un projet, activer Books API, créer une clé restreinte à cette API. Quotas dans la console.",
        True,
    ),
    "github": ("GitHub", "https://docs.github.com/en/rest/search/search", "Sans clé, 10 recherches/minute.", False),
    "wikidata": (
        "Wikidata",
        "https://www.wikidata.org/w/api.php",
        "Sans clé, limiter les appels et respecter Retry-After.",
        False,
    ),
}


METADATA_FAMILIES = {
    "tmdb": (2000, 5000),
    "omdb": (2000, 5000),
    "tvmaze": (5000,),
    "musicbrainz": (3000,),
    "openlibrary": (7000,),
    "googlebooks": (7000,),
    "github": (4000,),
    "wikidata": tuple(range(1000, 9000, 1000)),
}


_METADATA_CACHE: dict = {}


_METADATA_LAST: dict = {}


def metadata_http(host: str, path: str, headers: dict | None = None) -> Any:
    """HTTPS request to a metadata provider (through Tor when set)."""
    import http.client
    import ssl
    import time

    cache_key = (host, path, tuple(sorted((headers or {}).items())))
    now = time.monotonic()
    if cache_key in _METADATA_CACHE and now - _METADATA_CACHE[cache_key][0] < 600:
        return json.loads(_METADATA_CACHE[cache_key][1])
    interval = 6 if host == "api.github.com" else 1
    time.sleep(max(0, interval - (now - _METADATA_LAST.get(host, 0))))
    _METADATA_LAST[host] = time.monotonic()
    headers = {"User-Agent": "VercinGGtoriX/" + config.VERSION, "Accept": "application/json", **(headers or {})}
    conn = http.client.HTTPSConnection(host, timeout=15)
    try:
        if tor_endpoint():
            conn.sock = ssl.create_default_context().wrap_socket(tor_socket(host, 443, 15), server_hostname=host)
        conn.request("GET", path, headers=headers)
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("HTTP " + str(response.status))
        raw = response.read(4 * 1024 * 1024 + 1)
        if len(raw) > 4 * 1024 * 1024:
            raise ValueError("Réponse trop volumineuse")
        data = json.loads(raw)
        if len(_METADATA_CACHE) >= 64:
            _METADATA_CACHE.pop(next(iter(_METADATA_CACHE)))
        _METADATA_CACHE[cache_key] = (time.monotonic(), raw)
        return data
    finally:
        conn.close()


def tmdb_auth(key: str, params: dict) -> tuple:
    """Authentication of a TMDB request."""
    params = dict(params)
    if re.fullmatch(r"[a-fA-F0-9]{32}", key):
        params["api_key"] = key
        return params, {}
    return params, {"Authorization": "Bearer " + key.removeprefix("Bearer ").strip()}


def metadata_status(name: str, p: dict) -> str:
    """State of a metadata provider."""
    required = METADATA_PROVIDERS[name][3]
    if required and not p.get("key"):
        return "INACTIVE — identifiant absent"
    if not p.get("enabled", True):
        return "DÉSACTIVÉE — " + ("identifiant conservé" if required else "sans clé")
    mode = "avec identifiant" if required else "API publique sans clé"
    state = p.get("test_state", "non testée")
    return "ACTIVE — " + mode + " — " + state


def metadata_validate(name: str, cfg: dict, report: Any = None) -> int:
    """Tests one provider; report receives the progress lines."""
    say = report or (lambda *_: None)
    import time

    required = METADATA_PROVIDERS[name][3]
    p = cfg.get("metadata", {}).get(name, {})
    if required and not p.get("key"):
        raise ValueError("Identifiant obligatoire absent ; aucune requête envoyée.")
    _METADATA_CACHE.clear()
    trial = dict(cfg)
    trial["metadata"] = {k: dict(v) for k, v in cfg.get("metadata", {}).items()}
    trial["metadata"].setdefault(name, {})["enabled"] = True
    queries = {
        "tmdb": "tt0111161",
        "omdb": "tt0111161",
        "tvmaze": "Breaking Bad",
        "musicbrainz": "Abbey Road",
        "openlibrary": "Pride and Prejudice",
        "googlebooks": "Pride and Prejudice",
        "github": "ffmpeg",
        "wikidata": "Paris",
    }
    hosts = {
        "tmdb": "api.themoviedb.org",
        "omdb": "www.omdbapi.com",
        "tvmaze": "api.tvmaze.com",
        "musicbrainz": "musicbrainz.org",
        "openlibrary": "openlibrary.org",
        "googlebooks": "www.googleapis.com",
        "github": "api.github.com",
        "wikidata": "www.wikidata.org",
    }
    mode = (
        ("clé API v3" if re.fullmatch(r"[a-fA-F0-9]{32}", p.get("key", "")) else "jeton Bearer")
        if name == "tmdb"
        else "clé API"
        if required
        else "aucune (API publique)"
    )
    say(f"  {METADATA_PROVIDERS[name][0]} — HTTPS {hosts[name]} | authentification : {mode}")
    say(f"  Transport : {'Tor SOCKS5' if tor_endpoint() else 'direct'} | recherche de contrôle : {queries[name]}")
    start = time.monotonic()
    rows = metadata_search(name, queries[name], METADATA_FAMILIES[name][0], trial)
    if not rows:
        raise ValueError("Aucun résultat pour la requête de contrôle")
    say(f"  HTTP 200 — JSON valide — {len(rows)} résultat(s) — {time.monotonic() - start:.1f} s")
    say(
        "  Identifiant accepté par le fournisseur."
        if required
        else "  Accès public confirmé ; aucune clé nécessaire ni testée."
    )
    return len(rows)


def metadata_test_all(cfg: dict, report: Any = None) -> None:
    """Tests every enabled provider; report receives the progress lines."""
    say = report or (lambda *_: None)
    settings = cfg.setdefault("metadata", {})
    say("\nContrôle des sources de métadonnées")
    for name, (_, _, _, required) in METADATA_PROVIDERS.items():
        p = settings.setdefault(name, {})
        if required and not p.get("key"):
            p["test_state"] = "non testée"
            continue
        if not p.get("enabled", True):
            continue
        p.setdefault("enabled", True)
        try:
            metadata_validate(name, cfg)
            p["test_state"] = "accessible"
        except Exception as exc:
            p["test_state"] = "échec du dernier test"
            say("  Échec :", str(exc) if isinstance(exc, ValueError) else type(exc).__name__)
    save_publication_settings(cfg)


@no_type_check  # one branch per provider reuse the names x, d, rows with other shapes: the signature is the contract
def metadata_search(provider: str, q: str, family: Any, cfg: dict) -> list:
    """Searches a provider."""
    p = cfg.get("metadata", {}).get(provider, {})
    key = p.get("key", "")
    if p.get("enabled", True) == False or (METADATA_PROVIDERS[provider][3] and not key):  # noqa: E712
        raise ValueError("Source désactivée ou clé absente")
    lang = cfg.get("metadata_language", "fr")
    imdb = re.fullmatch(r"tt\d+", q)

    def get(host: str, route: str, params: dict | None = None, headers: dict | None = None) -> Any:
        return metadata_http(host, route + "?" + urlencode(params or {}), headers)

    def item(
        title: Any,
        year: str = "",
        url: str = "",
        description: str = "",
        keywords: Any = (),
        refs: Any = None,
        **extra: Any,
    ) -> dict:
        return dict(
            title=str(title or ""),
            year=str(year or "")[:4],
            url=url,
            description=description or "",
            keywords=list(keywords or []),
            refs=refs or {},
            provider=provider,
            **extra,
        )

    if provider == "tmdb":
        auth, h = tmdb_auth(key, {})
        typ = "tv" if family == 5000 else "movie"
        if imdb:
            d = get("api.themoviedb.org", "/3/find/" + q, {"external_source": "imdb_id", "language": lang, **auth}, h)
            rows = [(t, x) for t in ("movie", "tv") for x in d.get(t + "_results", [])]
        else:
            d = get("api.themoviedb.org", "/3/search/" + typ, {"query": q, "language": lang, **auth}, h)
            rows = [(typ, x) for x in d.get("results", [])]
        return [
            item(
                x.get("title") or x.get("name"),
                x.get("release_date") or x.get("first_air_date"),
                "https://www.themoviedb.org/" + t + "/" + str(x["id"]),
                x.get("overview"),
                refs={"tmdb": t + ":" + str(x["id"]), **({"imdb": q} if imdb else {})},
                family=5000 if t == "tv" else 2000,
                detail=(t, x["id"]),
            )
            for t, x in rows[:15]
        ]
    if provider == "omdb":
        d = get(
            "www.omdbapi.com",
            "/",
            {
                "apikey": key,
                **({"i": q, "plot": "full"} if imdb else {"s": q, "type": "series" if family == 5000 else "movie"}),
            },
        )
        rows = [d] if imdb and d.get("Response") == "True" else d.get("Search", [])
        return [
            item(
                x.get("Title"),
                x.get("Year"),
                "https://www.imdb.com/title/" + x["imdbID"] + "/",
                refs={"imdb": x["imdbID"]},
                family=5000 if x.get("Type") == "series" else 2000,
                detail=x["imdbID"],
            )
            for x in rows[:15]
        ]
    if provider == "tvmaze":
        import html

        rows = (
            [get("api.tvmaze.com", "/lookup/shows", {"imdb": q})]
            if imdb
            else [x["show"] for x in get("api.tvmaze.com", "/search/shows", {"q": q})]
        )
        return [
            item(
                x.get("name"),
                x.get("premiered"),
                x.get("url"),
                html.unescape(re.sub(r"<[^>]*>", "", x.get("summary") or "")),
                x.get("genres"),
                {"imdb": x["externals"]["imdb"]} if x.get("externals", {}).get("imdb") else {},
                family=5000,
            )
            for x in rows[:15]
        ]
    if provider == "musicbrainz":
        rows = get("musicbrainz.org", "/ws/2/release/", {"query": "release:" + q, "fmt": "json", "limit": 15}).get(
            "releases", []
        )
        return [
            item(
                x.get("title"),
                x.get("date"),
                "https://musicbrainz.org/release/" + x["id"],
                keywords=[a.get("name", "") for a in x.get("artist-credit", [])],
                family=3000,
            )
            for x in rows
        ]
    if provider == "openlibrary":
        rows = get(
            "openlibrary.org",
            "/search.json",
            {"q": q, "lang": lang, "limit": 15, "fields": "key,title,author_name,first_publish_year,subject,isbn"},
        ).get("docs", [])
        return [
            item(
                x.get("title"),
                x.get("first_publish_year"),
                "https://openlibrary.org" + x["key"],
                keywords=x.get("author_name", []) + x.get("subject", [])[:5],
                family=7000,
            )
            for x in rows
        ]
    if provider == "googlebooks":
        rows = get("www.googleapis.com", "/books/v1/volumes", {"q": q, "key": key, "maxResults": 15}).get("items", [])
        return [
            item(
                v.get("title"),
                v.get("publishedDate"),
                v.get("infoLink"),
                v.get("description"),
                v.get("authors", []) + v.get("categories", []),
                family=7000,
            )
            for x in rows
            for v in [x["volumeInfo"]]
        ]
    if provider == "github":
        rows = get("api.github.com", "/search/repositories", {"q": q, "per_page": 15}).get("items", [])
        return [
            item(
                x.get("full_name"), "", x.get("html_url"), x.get("description"), [x.get("language") or ""], family=4000
            )
            for x in rows
        ]
    rows = get(
        "www.wikidata.org",
        "/w/api.php",
        {"action": "wbsearchentities", "search": q, "language": lang, "format": "json", "limit": 15},
    ).get("search", [])
    return [
        item(x.get("label"), "", "https://www.wikidata.org/wiki/" + x["id"], x.get("description"), family=family)
        for x in rows
    ]


def metadata_detail(row: dict, cfg: dict) -> dict:
    """Detail of one result."""
    row = dict(row)
    provider = row["provider"]
    key = cfg.get("metadata", {}).get(provider, {}).get("key", "")
    if provider == "tmdb" and row.get("detail"):
        t, i = row["detail"]
        params, h = tmdb_auth(
            key, {"language": cfg.get("metadata_language", "fr"), "append_to_response": "credits,external_ids"}
        )
        d = metadata_http("api.themoviedb.org", "/3/" + t + "/" + str(i) + "?" + urlencode(params), h)
        row["description"] = d.get("overview") or row["description"]
        row["keywords"] = [x["name"] for x in d.get("genres", []) if x.get("name")]
        if d.get("external_ids", {}).get("imdb_id"):
            row["refs"]["imdb"] = d["external_ids"]["imdb_id"]
        row["cover"] = "https://image.tmdb.org/t/p/w500" + d["poster_path"] if d.get("poster_path") else ""
        row["runtime"] = d.get("runtime") or d.get("episode_run_time")
        row["cast"] = [x["name"] for x in d.get("credits", {}).get("cast", [])[:8]]
    elif provider == "omdb" and row.get("detail"):
        d = metadata_http("www.omdbapi.com", "/?" + urlencode({"apikey": key, "i": row["detail"], "plot": "full"}))
        row.update(
            description=d.get("Plot", ""),
            keywords=d.get("Genre", "").split(", "),
            cover=d.get("Poster"),
            runtime=d.get("Runtime"),
            cast=d.get("Actors", "").split(", "),
        )
    return row


def media_description(ref: str) -> str:
    """Description of a media from its reference."""
    import html

    if not ref.startswith("imdb:"):
        raise ValueError("Récupération automatique disponible pour les séries IMDb via TVmaze uniquement")
    endpoint = "https://api.tvmaze.com/lookup/shows?" + urlencode({"imdb": ref.split(":", 1)[1]})
    if tor_endpoint():
        import http.client
        import ssl

        conn = http.client.HTTPSConnection("api.tvmaze.com", timeout=15)
        conn.sock = ssl.create_default_context().wrap_socket(
            tor_socket("api.tvmaze.com", 443, 15), server_hostname="api.tvmaze.com"
        )
        try:
            conn.request("GET", endpoint.split("api.tvmaze.com", 1)[1])
            response = conn.getresponse()
            if response.status != 200:
                raise ValueError("TVmaze : HTTP " + str(response.status))
            data = json.loads(response.read(1024 * 1024))
        finally:
            conn.close()
    else:
        with urllib.request.urlopen(endpoint, timeout=15) as response:
            data = json.loads(response.read(1024 * 1024))
    desc = html.unescape(re.sub(r"<[^>]*>", "", data.get("summary") or ""))
    if not desc:
        raise ValueError("Aucune description")
    return desc + "\n\nSource : TVmaze — " + str(data.get("url", ""))


def torrent_directory(cfg: dict) -> Path:
    """Folder where the .torrent files are written."""
    raw = cfg.get("torrent_directory")
    if not raw:
        path = Path("/etc/vercinggtorix/publication-torrent-directory")
        raw = path.read_text().strip() if path.is_file() else "~/torrents"
    return Path(raw or "~/torrents").expanduser().absolute()


def default_torrent_output(source: Any, cfg: dict) -> str:
    """Default path of the .torrent file of a source."""
    p = Path(source).expanduser()
    dest = torrent_directory(cfg)
    # User override always wins, including an explicit ~/torrents.
    # An installer override is also authoritative unless it is the stock fallback.
    custom = bool(cfg.get("torrent_directory")) or dest != Path("~/torrents").expanduser().absolute()
    return str((dest if custom or not p.is_dir() else p) / (p.name + ".torrent"))


def media_directory(cfg: dict) -> Path:
    """Configured media folder when it exists, else the current folder."""
    raw = cfg.get("media_directory", "")
    return Path(raw).expanduser() if raw and Path(raw).expanduser().is_dir() else Path.cwd()


SCENE_RULES = {
    "language": [
        ("Français", "french|truefrench|vff|vfq|vfi|vf|fra|fre|fr"),
        ("Anglais", "english|eng|en"),
        ("Multilingue", "multi|multilang|dual|dual audio"),
        ("VOSTFR", "vostfr|vo st fr"),
        ("Espagnol", "spanish|espanol|castellano|spa|esp"),
        ("Allemand", "german|deutsch|ger|deu"),
        ("Italien", "italian|italiano|ita"),
        ("Japonais", "japanese|jpn|jap"),
        ("Portugais", "portuguese|portugues|por|ptbr"),
    ],
    "source": [
        ("BluRay", "blu ray|bluray"),
        ("BRRip", "brrip"),
        ("BDRip", "bdrip"),
        ("WEB-DL", "web dl|webdl"),
        ("WEBRip", "web rip|webrip"),
        ("DVD", "dvd"),
        ("DVDRip", "dvd rip|dvdrip"),
        ("HDTV", "hdtv"),
        ("HDRip", "hdrip"),
        ("REMUX", "remux"),
        ("CAM", "cam|hdcam"),
        ("HDTS", "hdts|telesync"),
        ("DVDScr", "dvdscr"),
    ],
    "video": [
        ("H.264", "x264|h264|h 264|avc"),
        ("H.265", "x265|h265|h 265|hevc"),
        ("AV1", "av1"),
        ("XviD", "xvid"),
        ("DivX", "divx"),
        ("VP9", "vp9"),
        ("MPEG-2", "mpeg2|mpeg 2"),
    ],
    "audio": [
        ("AC3", "ac3|ac 3"),
        ("E-AC3", "eac3|e ac 3|e ac3|ddp"),
        ("AAC", "aac"),
        ("DTS", "dts"),
        ("TrueHD", "truehd"),
        ("FLAC", "flac"),
        ("MP3", "mp3"),
        ("Opus", "opus"),
        ("WAV", "wav"),
    ],
    "format": [
        ("MKV", "mkv"),
        ("MP4", "mp4"),
        ("AVI", "avi"),
        ("MOV", "mov"),
        ("MP3", "mp3"),
        ("FLAC", "flac"),
        ("PDF", "pdf"),
        ("EPUB", "epub"),
        ("ISO", "iso"),
        ("ZIP", "zip"),
        ("RAR", "rar"),
        ("7z", "7z"),
    ],
    "resolution": [("UHD", "2160p|4k|uhd|4320p|8k"), ("HD", "1080[pi]|720p|hd"), ("SD", "480p|576p|sd")],
}


SCENE_FIELDS = ("year", "language", "source", "video", "audio", "format", "resolution", "team")


SCENE_LABELS = {
    "year": "Année",
    "language": "Langue",
    "source": "Source",
    "video": "Codec vidéo",
    "audio": "Codec audio",
    "format": "Conteneur / extension",
    "resolution": "Résolution",
    "team": "Groupe de diffusion",
}


SCENE_TAGS = {
    "Français": "french",
    "Anglais": "english",
    "Multilingue": "multi",
    "Espagnol": "spanish",
    "Allemand": "german",
    "Italien": "italian",
    "Japonais": "japanese",
    "Portugais": "portuguese",
}


def scene_metadata(name: str) -> dict:
    """Scene information read from a release name."""
    from datetime import date

    name = Path(name).name
    stem = name
    result = {}
    ext = Path(name).suffix.lstrip(".").upper()
    if ext in {v for v, _ in SCENE_RULES["format"]}:
        result["format"] = ext
        stem = name[: -(len(ext) + 1)]
    # Only use technical tokens after an unambiguous year for dotted scene names.
    years = list(re.finditer(r"(?<![A-Za-z0-9])(?:18[89][0-9]|19[0-9]{2}|20[0-9]{2})(?![A-Za-z0-9])", stem))
    years = [m for m in years if 1888 <= int(m.group()) <= date.today().year + 1]
    if len(years) != 1:
        return result
    year = years[0]
    tail = stem[year.end() :]
    normalized = " ".join(words(tail))
    for field in ("language", "source", "video", "audio", "resolution"):
        matches = [
            label for label, pat in SCENE_RULES[field] if re.search(r"(?:^| )(?:" + pat + r")(?: |$)", normalized)
        ]
        if len(matches) == 1:
            result[field] = matches[0]
        elif field == "audio" and "E-AC3" in matches and "AC3" in matches:
            result[field] = "E-AC3"
    if not any(k in result for k in ("language", "source", "video", "audio", "resolution")):
        return result
    result["year"] = year.group()
    result["title"] = stem[: year.start()].strip(" ._-").replace(".", " ").replace("_", " ")
    team = re.search(r"-([A-Za-z][A-Za-z0-9]{1,30})$", stem)
    if (
        team
        and not any(team.group(1).casefold() == v.casefold() for field in SCENE_RULES for v, _ in SCENE_RULES[field])
        and team.group(1).casefold() not in ("dl", "rip", "ac3", "eac3", "aac", "hevc", "x264", "x265")
    ):
        result["team"] = team.group(1)
    return result


def local_media_metadata(path: str) -> dict:
    """Metadata read from a local media file."""
    import shutil

    p = Path(path).expanduser()
    values = scene_metadata(p.name)
    videos = {".avi", ".mkv", ".mp4", ".mov", ".webm", ".m4v"}
    audio = {".flac", ".mp3", ".wav", ".opus", ".m4a", ".ogg"}
    books = {".epub", ".pdf", ".cbz", ".cbr", ".mobi"}
    files = [p] if p.is_file() else sorted(x for x in p.iterdir() if x.is_file()) if p.is_dir() else []
    media = next((x for x in files if x.suffix.lower() in videos | audio | books), None)
    if not media:
        return values
    values.update({k: v for k, v in scene_metadata(media.name).items() if v})
    ext = media.suffix.lower()
    family = 2000 if ext in videos else 3000 if ext in audio else 7000
    if family == 2000 and re.search(r"(?i)\bS\d{1,2}E\d{1,3}\b", media.stem):
        family = 5000
    values["family"] = family
    values["format"] = ext[1:].upper()
    nfo = media.with_suffix(".nfo")
    if nfo.is_file() and nfo.stat().st_size <= 262144:
        raw = nfo.read_text(errors="replace")
        for field in ("video", "audio", "source", "resolution"):
            for label, pat in SCENE_RULES[field]:
                if field not in values and re.search(r"(?i)\b(?:" + pat + r")\b", raw):
                    values[field] = label
        m = re.search(r"(?i)\btt\d{7,10}\b", raw)
        if m:
            values["imdb"] = m.group()
    if ext in videos | audio and shutil.which("ffprobe"):
        try:
            d = json.loads(
                subprocess.check_output(
                    [
                        "ffprobe",
                        "-v",
                        "error",
                        "-protocol_whitelist",
                        "file,crypto,data",
                        "-show_streams",
                        "-of",
                        "json",
                        str(media.resolve()),
                    ],
                    timeout=12,
                    stderr=subprocess.DEVNULL,
                )
            )
            for stream in d.get("streams", []):
                codec = stream.get("codec_name", "")
                if stream.get("codec_type") == "video" and not stream.get("disposition", {}).get("attached_pic"):
                    values["video"] = {
                        "h264": "H.264",
                        "hevc": "H.265",
                        "mpeg4": "XviD" if str(stream.get("codec_tag_string", "")).lower() == "xvid" else "MPEG-4",
                        "av1": "AV1",
                    }.get(codec, codec)
                    w = stream.get("width", 0)
                    h = stream.get("height", 0)
                    if w and h:
                        values["resolution"] = (
                            "UHD" if w >= 3000 or h >= 2000 else "HD" if w >= 1200 or h >= 720 else "SD"
                        )
                elif stream.get("codec_type") == "audio" and codec:
                    values["audio"] = {
                        "ac3": "AC3",
                        "eac3": "E-AC3",
                        "aac": "AAC",
                        "dts": "DTS",
                        "mp3": "MP3",
                        "flac": "FLAC",
                    }.get(codec, codec)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    if family in (2000, 5000):
        values["subcategory"] = {
            2000: {"SD": 2030, "HD": 2040, "UHD": 2045},
            5000: {"SD": 5030, "HD": 5040, "UHD": 5045},
        }[family].get(values.get("resolution"), family)  # type: ignore[arg-type]
    elif family == 7000:
        values["subcategory"] = 7030 if ext in {".cbz", ".cbr"} else 7020
    return values


def catalogue_scene_options() -> dict:
    """Scene values already seen in the catalogue."""
    options: dict[str, list] = {field: [] for field in SCENE_FIELDS}
    try:
        with closing(ro(config.FACET_DB)) as db:
            for index, field in enumerate(config.FIELDS):
                if field in options:
                    options[field] = [
                        str(row[0])
                        for row in db.execute(
                            "SELECT DISTINCT value FROM vcggtx_facets WHERE field=? AND value<>? ORDER BY value",
                            (index, config.UNKNOWN),
                        )
                    ]
    except (OSError, sqlite3.Error):
        pass
    for field in SCENE_RULES:
        options[field] = sorted(set(options[field]) | {v for v, _ in SCENE_RULES[field]})
    options["year"].sort(reverse=True)
    return options


def scene_keywords(values: dict) -> list:
    """Keywords derived from the scene values."""
    return [SCENE_TAGS.get(value, value) for field, value in values.items() if value and field != "title"]


__all__ = [
    "METADATA_FAMILIES",
    "METADATA_PROVIDERS",
    "SANCTION_NOTICE",
    "SCENE_FIELDS",
    "SCENE_LABELS",
    "SCENE_RULES",
    "SCENE_TAGS",
    "bencode",
    "catalogue_scene_options",
    "category_references",
    "current_pubkey",
    "default_torrent_output",
    "deletion_event",
    "discard_pending_publication",
    "draft_path",
    "drafts_folder",
    "find_media_beside",
    "import_torrent",
    "key_for_author",
    "list_drafts",
    "local_media_metadata",
    "lookup_profile_name",
    "make_torrent",
    "media_description",
    "media_directory",
    "media_mismatch",
    "media_reference",
    "metadata_detail",
    "metadata_http",
    "metadata_search",
    "metadata_status",
    "metadata_test_all",
    "metadata_validate",
    "SKIPPED",
    "my_uploads",
    "owned_torrent_ids",
    "parse_torrent",
    "pending_publications",
    "publication_keywords",
    "purge_drafts",
    "evict_sanctioned_local",
    "purge_sanctioned_pending",
    "purge_trash",
    "qbit_add",
    "qbit_enabled",
    "qbit_seed",
    "read_draft",
    "relay_accepts",
    "remember_trash",
    "remember_upload",
    "replacement_event",
    "restore_drafts",
    "restore_upload",
    "SANCTION_UNREADABLE",
    "event_hashes",
    "sanction_reason",
    "sanctioned",
    "save_draft",
    "save_form_draft",
    "save_pending_publication",
    "scene_keywords",
    "scene_metadata",
    "seed_validation",
    "sign_announcement",
    "split_uploads",
    "still_catalogued",
    "tmdb_auth",
    "tor_publish",
    "torrent_details",
    "torrent_directory",
    "torrent_file_check",
    "torrent_info_bytes",
    "trash_drafts",
    "trash_journal",
    "upload_journal",
    "write_private_json",
]
