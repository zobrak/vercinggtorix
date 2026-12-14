# SPDX-License-Identifier: GPL-3.0-or-later
"""Publication settings and relay lists (read and written at call time)."""

import json
import os
from pathlib import Path
from typing import Any


def publication_settings() -> dict:
    """Reads the publication settings (identities, relays, folders) of the current user; refuses an unsafe file."""
    p = Path.home() / ".config/vercinggtorix/publication.json"
    if p.exists():
        import stat

        st = p.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise PermissionError("publication.json doit appartenir à l’utilisateur et être en mode 0600.")
    cfg = json.loads(p.read_text()) if p.exists() else {}
    import time

    if cfg.get("identity_expires") and time.time() >= cfg["identity_expires"]:
        cfg.pop("identity", None)
        cfg.pop("identity_expires", None)
        cfg["default_identity"] = "1"
        save_publication_settings(cfg)
    return cfg


def save_publication_settings(cfg: dict) -> None:
    """Writes the publication settings atomically with mode 0600."""
    import tempfile

    p = Path.home() / ".config/vercinggtorix/publication.json"
    p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(cfg, f, ensure_ascii=False)
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def publication_urls(raw: str, schemes: tuple) -> list:
    """Validates a list of relay URLs against the allowed schemes."""
    from urllib.parse import urlsplit

    values = list(dict.fromkeys(raw.split()))
    for v in values:
        u = urlsplit(v)
        if u.scheme not in schemes or not u.hostname or u.username or u.password:
            raise ValueError("URL invalide ou contenant des identifiants.")
    return values


DEFAULT_PUB_RELAYS = {
    "prives": ["wss://auth.nostr1.com", "wss://relay.nostrmap.net"],
    "indexation": ["wss://profiles.nostr1.com", "wss://purplepag.es"],
    "diffusion": ["wss://nos.lol", "wss://relay.ditto.pub", "wss://relay.primal.net"],
    "recherche": [],
}


def relay_list_default(group: str) -> list:
    """Default relays of one list (private, indexing, broadcast, nip46, search)."""
    if group == "nip46":
        return list(QR_DEFAULT_RELAYS)
    if group in DEFAULT_PUB_RELAYS:
        return list(DEFAULT_PUB_RELAYS[group])
    raise ValueError("liste inconnue : " + group)


def relay_list_urls(group: str, raw: Any) -> list:
    """Parses typed relay addresses of one list; a new list replaces the previous one."""
    return qr_relays(raw) if group == "nip46" else publication_urls(raw, ("wss", "ws"))


QR_DEFAULT_RELAYS = ("wss://relay.nip46.com", "wss://nrs.primal.net", "wss://auth.nostr1.com")


def qr_relays(value: str | list) -> list:
    """Relays used for the NIP-46 QR connection (typed value or defaults)."""
    from urllib.parse import urlsplit

    values = value.split() if isinstance(value, str) else value
    result = []
    for relay in values:
        r = urlsplit(relay)
        if r.scheme != "wss" or not r.hostname or r.username or r.password or r.fragment:
            raise ValueError("Indiquer des relais WSS valides.")
        if relay not in result:
            result.append(relay)
    if not result:
        raise ValueError("Aucun relais NIP-46.")
    return result


__all__ = [
    "DEFAULT_PUB_RELAYS",
    "QR_DEFAULT_RELAYS",
    "publication_settings",
    "publication_urls",
    "qr_relays",
    "relay_list_default",
    "relay_list_urls",
    "save_publication_settings",
]
