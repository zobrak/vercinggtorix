# SPDX-License-Identifier: GPL-3.0-or-later
"""Relays: catalogue and monitor lists, discovery state, administration of the six lists."""

import json
import re
import subprocess
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from . import config
from .events import render_table
from .pubconfig import (
    DEFAULT_PUB_RELAYS,
    publication_settings,
    relay_list_default,
    relay_list_urls,
    save_publication_settings,
)
from .rootops import admin_call
from .text import clean, ro


def relay_catalogue_urls() -> list:
    """Addresses of the relays the catalogue reads from (candidates of the discovery excluded)."""
    try:
        with closing(ro(config.FACET_DB)) as db:
            db.execute("BEGIN")
            return [
                clean(u)
                for (u,) in db.execute("SELECT url FROM relays WHERE COALESCE(preset,'')<>'candidate' ORDER BY url")
            ]
    except Exception:
        return []


def relay_monitors() -> list | None:
    """Public keys of the relay monitors read by the discovery; None when the file cannot be read."""
    try:
        return [
            line.split()[0]
            for line in Path("/etc/vercinggtorix/monitors").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
    except OSError:
        return None


RELAY_LISTS = (
    ("prives", "Messagerie privée"),
    ("indexation", "Indexation des profils"),
    ("diffusion", "Diffusion publique"),
    ("recherche", "Recherche (NIP-50)"),
    ("nip46", "Signataire distant NIP-46"),
)


def relay_list_get(cfg: dict, group: str) -> list:
    """The relays of one list of the interface, saved or by default (one source for the interface, `relays` and `config`)."""
    saved = (cfg.get("relays") or {}).get(group)
    return list(saved) if isinstance(saved, list) else relay_list_default(group)


def relay_list_set(group: str, change: Any) -> None:
    """Apply `change(list) -> list` to one list and save it in publication.json."""
    relay_list_default(group)
    cfg = publication_settings()
    relays = cfg.setdefault("relays", {k: list(v) for k, v in DEFAULT_PUB_RELAYS.items()})
    relays[group] = change(relay_list_get(cfg, group))
    save_publication_settings(cfg)


def relay_list_add(group: str, raw: Any) -> None:
    """Adds one or several addresses to a relay list of the settings."""
    urls = relay_list_urls(group, raw)
    relay_list_set(group, lambda current: list(dict.fromkeys(current + urls)))


def relay_list_remove(group: str, raw: Any) -> None:
    """Removes one or several addresses from a relay list of the settings."""
    urls = relay_list_urls(group, raw)

    def change(current: list) -> list:
        if not any(u in current for u in urls):
            raise ValueError("ce relais n'est pas dans la liste")
        kept = [u for u in current if u not in urls]
        if group == "nip46" and not kept:
            raise ValueError("conserver au moins un relais NIP-46")
        return kept

    relay_list_set(group, change)


def relay_list_reset(group: str) -> None:
    """Puts a relay list of the settings back to its defaults."""
    relay_list_set(group, lambda current: relay_list_default(group))


RELAY_GROUP_LABELS: dict[Any, str] = {
    "catalogue": "Catalogue NIP-35",
    "prives": "Messagerie privée",
    "indexation": "Indexation des profils",
    "diffusion": "Diffusion publique",
    "recherche": "Recherche (NIP-50)",
    "nip46": "Signataire distant NIP-46",
}


def relay_state_json(name: str, default: Any) -> Any:
    """A JSON state file written by the service in the relay state folder; ``default`` when missing or unreadable."""
    try:
        data = json.loads((config.RELAY_STATE_DIR / name).read_text(encoding="utf-8"))
        return data if isinstance(data, type(default)) else default
    except (OSError, ValueError):
        return default


def relay_state_lines(name: str, limit: int) -> list:
    """The last `limit` JSON lines of a history file (the file is bounded by the service)."""
    try:
        with open(config.RELAY_STATE_DIR / name, "rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            handle.seek(max(0, size - 1_000_000))
            raw = handle.read().decode("utf-8", "replace")
    except OSError:
        return []
    rows = []
    for line in raw.splitlines()[-limit:]:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            rows.append(item)
    return rows


def relay_clock(value: int) -> str:
    """Date and time of a Unix timestamp for the report; a dash when invalid."""
    try:
        return datetime.fromtimestamp(int(value)).strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError, OverflowError, OSError):
        return "—"


def relay_candidates() -> list | None:
    """Candidate relays followed by the indexer, with the real number of torrents each one brought."""
    try:
        with closing(ro(config.FACET_DB)) as db:
            db.execute("BEGIN")
            rows = db.execute("""SELECT r.url,r.status,COALESCE(p.state,'attente'),
                (SELECT count(*) FROM torrent_uploads u WHERE u.relay_url=r.url)
                FROM relays r LEFT JOIN vcggtx_history_progress p ON p.url=r.url
                WHERE r.preset='candidate' ORDER BY r.url""").fetchall()
        return [(clean(u), clean(s), clean(h), int(n)) for u, s, h, n in rows]
    except Exception:
        return None


def relay_last_observations() -> dict:
    """Last observation of each relay by the discovery, by address."""
    latest = {}
    for item in relay_state_lines("relay-observations.jsonl", 5000):
        if isinstance(item.get("url"), str):
            latest[item["url"]] = item
    return latest


# States of a tested relay, in the order of the totals line: one or two words each.
RELAY_STATES = ("OK", "sans NIP-35", "auth", "paiement", "délai", "HTTP", "TLS", "injoignable", "refusé", "échec")


def relay_state_word(announced: dict, observed: dict) -> str:
    """State of a tested relay in one or two words (see RELAY_STATES), from what it announced and what was observed."""
    if announced.get("payment_required"):
        return "paiement"
    if announced.get("auth_required"):
        return "auth"
    if observed.get("connected") is False or observed.get("error"):
        cause = str(observed.get("cause") or "").lower()
        for key, word in (
            ("délai", "délai"),
            ("http", "HTTP"),
            ("tls", "TLS"),
            ("certificat", "TLS"),
            ("injoignable", "injoignable"),
            ("refus", "refusé"),
        ):
            if key in cause:
                return word
        return "échec"
    if observed.get("serves_2003") is False:
        return "sans NIP-35"
    return "OK"


def relay_software_name(raw: object) -> str:
    """Name of the project behind the `software` of a relay (NIP-11): the last element of the address, without
    ``.git``; at most 18 characters."""
    text = clean(str(raw or "")).strip().rstrip("/")
    if not text:
        return ""
    text = text.split("?")[0].split("#")[0]
    name = text.rsplit("/", 1)[-1]
    if name.endswith(".git"):
        name = name[:-4]
    return name[:18]


def relay_state_totals(states: list) -> str:
    """Totals line by state, only the states present, in the fixed order: « OK 42 · sans NIP-35 7 »."""
    return " · ".join(f"{word} {states.count(word)}" for word in RELAY_STATES if word in states)


def discovery_report_events() -> list:
    """Events of the discovery report (codes DECOUV.*): state, monitors, followed relays, proposals, base, last passes, tests."""
    status = relay_state_json("relay-status.json", {})
    out: list = []
    if not status:
        out.append(("DECOUV.RESUME", {"etat": "aucun"}))
    else:
        if not status.get("enabled", True):
            state = "désactivée"
        elif status.get("running"):
            state = "en cours"
        else:
            state = "en attente"
        out.append(
            (
                "DECOUV.RESUME",
                {
                    "etat": state,
                    "derniere_passe": relay_clock(status.get("last_end_at")),
                    "prochaine_passe": relay_clock(status.get("next_at")),
                    "moniteurs": status.get("monitors", 0),
                    "candidats": status.get("candidates", 0),
                    "testes": status.get("tested", 0),
                    "nouveaux": status.get("last_new", 0),
                },
            )
        )
        if status.get("last_error"):
            out.append(("DECOUV.ERREUR", {"cause": clean(str(status["last_error"]))[:300]}))
    for m in [m for m in relay_state_json("relay-monitors.json", []) if isinstance(m, dict)][:30]:
        out.append(
            (
                "DECOUV.MONITEUR",
                {
                    "moniteur": str(m.get("key", ""))[:12] + "…",
                    "rapports": m.get("reports", 0),
                    "frais": m.get("fresh", 0),
                    "inconnus": m.get("unknown", 0),
                },
            )
        )
    try:
        with closing(ro(config.FACET_DB)) as db:
            db.execute("BEGIN")
            for kind, query in (
                ("relais", "SELECT state,count(*) FROM vcggtx_disc_relays GROUP BY state"),
                ("moniteurs", "SELECT state,count(*) FROM vcggtx_disc_monitors GROUP BY state"),
            ):
                for state, count in db.execute(query).fetchall():
                    out.append(("DECOUV.BASE", {"type": kind, "etat": clean(state), "nombre": count}))
            reprises = len(db.execute("SELECT run FROM vcggtx_disc_runs WHERE kind='relay' ORDER BY run").fetchall())
            out.append(("DECOUV.BASE", {"type": "reprises", "etat": "", "nombre": reprises}))
    except Exception:
        pass
    followed = relay_candidates()
    for url, state, path, count in followed or []:
        out.append(("DECOUV.SUIVI", {"relais": url, "torrents": count, "connexion": state, "parcours": path}))
    for x in [x for x in relay_state_json("relay-proposals.json", []) if isinstance(x, dict)][:50]:
        out.append(
            (
                "DECOUV.PROPOSITION",
                {
                    "relais": str(x.get("url", "")),
                    "liste": RELAY_GROUP_LABELS.get(x.get("group"), str(x.get("group", ""))),
                    "motif": str(x.get("why", "")),
                },
            )
        )
    for item in reversed(relay_state_lines("relay-passes.jsonl", 10)):
        out.append(
            (
                "DECOUV.PASSE",
                {
                    "date": clean(str(item.get("t", "")))[:25],
                    "mesures": clean(" ".join(f"{k}={v}" for k, v in item.items() if k != "t"))[:200],
                },
            )
        )
    observations = relay_last_observations()
    states = []
    for url in sorted(observations)[:100]:
        announced = observations[url].get("announced") or {}
        observed = observations[url].get("observed") or {}
        word = relay_state_word(announced, observed)
        states.append(word)
        count = observed.get("count")
        out.append(
            (
                "DECOUV.RELAIS",
                {
                    "relais": url,
                    "etat": word,
                    "logiciel": relay_software_name(announced.get("software")),
                    "annonces": count if isinstance(count, int) else "",
                },
            )
        )
    for word in RELAY_STATES:
        if states.count(word):
            out.append(("DECOUV.TOTAL", {"etat": word, "nombre": states.count(word)}))
    return out


def discovery_report_lines() -> list:
    """The discovery report as aligned tables (human rendering of the events)."""
    return render_table(discovery_report_events())


def relays_admin(data: dict) -> Any:
    """Root operation `relays`: delegates to the installed script (`relays-do`), after strict checks."""
    allowed_groups = ("catalogue", "prives", "indexation", "diffusion", "recherche", "nip46")
    action = data.get("action")
    if action in ("accept", "refuse") or action in ("list-add", "list-remove"):
        keys = {"action", "list", "url"}
    elif action == "list-default":
        keys = {"action", "list"}
    elif action in ("monitor-add", "monitor-remove"):
        keys = {"action", "key"}
    elif action == "discovery":
        keys = {"action", "state"}
    elif action in ("sync", "forget-refused"):
        keys = {"action"}
    else:
        raise ValueError("Paramètres invalides.")
    if set(data) != keys:
        raise ValueError("Paramètres invalides.")
    args = [action]
    if "list" in keys:
        if data["list"] not in allowed_groups or (action in ("accept", "refuse") and data["list"] == "nip46"):
            raise ValueError("Liste inconnue.")
        args.append(data["list"])
    if "url" in keys:
        url = data["url"]
        if (
            not isinstance(url, str)
            or len(url) > 300
            or re.fullmatch(r"wss?://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+", url) is None
        ):
            raise ValueError("Adresse de relais invalide.")
        args.append(url)
    if "key" in keys:
        key = data["key"]
        if not isinstance(key, str) or re.fullmatch(r"[a-f0-9]{64}", key) is None:
            raise ValueError("Clé de moniteur invalide (64 caractères hexadécimaux).")
        args.append(key)
    if "state" in keys:
        if data["state"] not in ("on", "off"):
            raise ValueError("État invalide.")
        args.append(data["state"])
    done = subprocess.run(
        ["/usr/local/lib/vercinggtorix/vercinggtorix.sh", "relays-do", *args],
        input="",
        text=True,
        capture_output=True,
        timeout=300,
        env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"},
    )
    text = clean((done.stdout or "") + (done.stderr or ""))[:800]
    if done.returncode != 0:
        raise RuntimeError(text or "Opération refusée.")
    return text


@dataclass
class RelayOverview:
    """Everything the relays screen shows besides the live connections."""

    entries: list = field(default_factory=list)  # (group, url) of every list, the catalogue first
    proposals: list = field(default_factory=list)  # proposals of the discovery, as written by the service
    report: list = field(default_factory=list)  # lines of the discovery report, the monitors last
    discovery_on: bool = True
    discovery_known: bool = False  # False until a pass of the discovery has written its state


def live_relays() -> tuple:
    """Excluded events and the enabled relays with their connection and history state, read in one snapshot."""
    with closing(ro(config.FACET_DB)) as db:
        db.execute("BEGIN")
        relays = db.execute("""SELECT r.url,r.status,COALESCE(p.state,'attente'),
            COALESCE(p.events,0),COALESCE(p.position,0)
            FROM relays r LEFT JOIN vcggtx_history_progress p ON p.url=r.url
            WHERE r.enabled=1 ORDER BY r.url""").fetchall()
        excluded = db.execute("SELECT COUNT(*) FROM vcggtx_excluded_events").fetchone()[0]
    return excluded, relays


def relay_overview() -> RelayOverview:
    """Reads the lists by role, the proposals, the discovery state and report, and the monitors."""
    cfg = publication_settings()
    entries = [("catalogue", url) for url in relay_catalogue_urls()]
    for group, _label in RELAY_LISTS:
        entries += [(group, url) for url in relay_list_get(cfg, group)]
    proposals = [item for item in relay_state_json("relay-proposals.json", []) if isinstance(item, dict)]
    report = discovery_report_lines()
    status = relay_state_json("relay-status.json", {})
    monitors = relay_monitors()
    report.append("")
    report.append(
        "Moniteurs : "
        + (
            ", ".join(key[:12] + "…" for key in monitors)
            if monitors
            else ("aucun" if monitors is not None else "fichier non lisible depuis l'interface")
        )
    )
    return RelayOverview(
        entries, proposals, report, bool(status.get("enabled", True)) if status else True, bool(status)
    )


def relay_admin(payload: dict) -> str:
    """Runs an administration action of the relays through the root operations; returns the text to show."""
    return admin_call("relays", payload, timeout=300) or "Fait."


def change_relay_list(action: str, group: str, url: str | None = None) -> Any:
    """One change of one list: the catalogue goes through the root operation, the others through the settings file."""
    if group == "catalogue":
        payload: dict[str, Any] = {
            "action": {"add": "list-add", "remove": "list-remove", "default": "list-default"}[action],
            "list": group,
        }
        if action != "default":
            payload["url"] = url
        return relay_admin(payload)
    if action == "add":
        relay_list_add(group, url)
    elif action == "remove":
        relay_list_remove(group, url)
    else:
        relay_list_reset(group)
    try:
        admin_call("relays", {"action": "sync"}, timeout=120)
    except RuntimeError:
        pass
    return "Liste mise à jour."


__all__ = [
    "RELAY_GROUP_LABELS",
    "RELAY_LISTS",
    "RELAY_STATES",
    "RelayOverview",
    "change_relay_list",
    "discovery_report_events",
    "discovery_report_lines",
    "live_relays",
    "relay_admin",
    "relay_candidates",
    "relay_catalogue_urls",
    "relay_clock",
    "relay_last_observations",
    "relay_list_add",
    "relay_list_get",
    "relay_list_remove",
    "relay_list_reset",
    "relay_list_set",
    "relay_monitors",
    "relay_overview",
    "relay_state_json",
    "relay_state_lines",
    "relay_software_name",
    "relay_state_totals",
    "relay_state_word",
    "relays_admin",
]
