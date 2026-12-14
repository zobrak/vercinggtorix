# SPDX-License-Identifier: GPL-3.0-or-later
"""Settings of the interface and of the service: rows, snapshots, application of each rubric, health and documents."""

import json
import os
import re
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path
from typing import Any

from . import config
from .catalogue import SCRIPT_CHOICES, send_alphabets
from .identity import SESSION_IDENTITY
from .pubconfig import publication_settings, publication_urls, save_publication_settings
from .publication import (
    METADATA_PROVIDERS,
    metadata_status,
    metadata_validate,
    qbit_enabled,
)
from .quarantine import bulletin_event
from .rootops import admin_call, backups_kept
from .text import clean, ro
from .transport import tor_endpoint

MAINTENANCE_HELP = {
    "check": "Effet : contrôle la cohérence physique et logique de la base SQLite.\n"
    "Modification : aucune ; le service reste actif.\n"
    "Limite : les erreurs sont signalées, non réparées.",
    "backup": "Effet : crée une copie SQLite horodatée et vérifiée dans /var/backups/vercinggtorix/.\n"
    "Conservation : les plus anciennes copies sont supprimées au-delà du nombre conservé (3 par défaut).\n"
    "Modification : aucune ; le service reste actif.",
    "repair": "Effet : reconstruit les index SQLite et l'index de recherche plein texte (FTS) à partir des données existantes.\n"
    "Conserve : tous les torrents.\n"
    "Limite : ne répare pas une base physiquement corrompue.",
    "facets": "Effet : efface les index des filtres (catégorie, année, langue, format…) et programme leur reconstruction depuis le catalogue local.\n"
    "Conserve : torrents, dates NIP-35, métadonnées.",
    "history": "Effet : redémarre le service pour relire l'historique accessible des relais Nostr actifs.\n"
    "Résultat : le catalogue existant est enrichi des événements retrouvés ; la base n'est pas vidée.",
    "compact": "Effet : réorganise le fichier SQLite (VACUUM) pour récupérer l'espace inutilisé.\n"
    "Conserve : tous les torrents.\n"
    "Limite : demande temporairement beaucoup d'espace disque.",
    "sanitize": "Effet : supprime du catalogue les torrents dont aucune date NIP-35 n'est enregistrée.\n"
    "Conserve : les torrents datés.\n"
    "Exclusion : les identifiants Nostr connus sont exclus durablement ; une nouvelle publication distincte reste autorisée. "
    "Sans identifiant connu, la réindexation reste possible.\n"
    "Usage : de préférence après le parcours des relais.\n"
    "Risque : des événements non retrouvés peuvent être perdus.",
    "clear-exclusions": "Effet : efface le registre des événements exclus.\n"
    "Résultat : ils peuvent être indexés à nouveau si les relais les fournissent.\n"
    "Conserve : tous les torrents.",
    "reset": "Effet : supprime tous les torrents du catalogue local et leurs index associés.\n"
    "Conserve : paramètres, relais, registre des exclusions.\n"
    "Résultat : le service reconstitue le catalogue à partir des événements accessibles ; les anciennes entrées ne sont pas garanties d'être retrouvées.",
}


def maintenance_help(operation: str) -> str:
    """Help text of a maintenance operation, with its effect and its risk."""
    description = MAINTENANCE_HELP.get(operation, "Sélectionner une opération.")
    if operation == "backup":
        description += "\nPrérequis : root."
    elif operation in MAINTENANCE_HELP and operation != "check":
        description += "\nPrérequis : root. Déroulement : arrêt temporaire du service, sauvegarde vérifiée avant modification, redémarrage."
    return description


def maintenance_relay_labels(status: str, state: str) -> tuple:
    """Connection and history labels with their colours for a relay."""
    connection = {
        "connected": ("Connecté", "green"),
        "disconnected": ("Déconnecté", "yellow"),
        "error": ("Erreur connexion", "red"),
        "connecting": ("Connexion…", "cyan"),
    }
    history = {
        "termine": ("Terminé", "green"),
        "parcours": ("En cours", "cyan"),
        "attente": ("En attente", "yellow"),
        "interrompu": ("Interrompu", "yellow"),
    }
    return connection.get(status, (clean(status), "yellow")), history.get(state, (clean(state), "yellow"))


def load_ui_prefs(path: Path | None = None) -> dict:
    """Reads the interface preferences (theme, page size...); an unreadable file gives the defaults."""
    try:
        data = json.loads(Path(path or config.UI_PREFS).read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_ui_prefs(prefs: dict, path: Path | None = None) -> None:
    """The preferences of the interface (no secret): written whole, readable by the owner only."""
    target = Path(path or config.UI_PREFS)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".new")
    tmp.write_text(json.dumps(prefs))
    tmp.chmod(0o600)
    tmp.replace(target)


def health_report(path: str | Path | None = None) -> Any:
    """The last health check written by `vercinggtorix.sh health` (None: never run)."""
    try:
        return json.loads(Path(path or (Path(config.FACET_DB).parent / "health.json")).read_text())
    except (OSError, ValueError):
        return None


def health_lines(report: dict | None = None, now: int | None = None) -> list:
    """Lines of the health report of the system, with the age of each measure."""
    import time

    report = report if report is not None else health_report()
    if not report:
        return [
            "Aucun contrôle de santé encore.",
            "",
            "En root :  ./vercinggtorix.sh health            (mesure maintenant, lecture seule)",
            "           ./vercinggtorix.sh health schedule   (planifier : chaque heure par défaut)",
        ]
    words: dict[str | None, str] = {"ok": "EN BON ÉTAT", "warn": "À SURVEILLER", "fail": "DÉFAILLANT"}
    age = int((now or time.time()) - int(report.get("at", 0)))
    lines = [
        f"Verdict : {words.get(report.get('verdict'), '?')} — contrôle du {time.strftime('%d/%m/%Y %H:%M', time.localtime(report.get('at', 0)))} (il y a {age // 3600} h {age % 3600 // 60} min)",
        "",
    ]
    mark = {"ok": "ok ", "warn": "!! ", "fail": "XX ", "info": "   "}
    for check in report.get("checks", []):
        lines.append(mark.get(check.get("level"), "   ") + clean(str(check.get("text", ""))))
    return lines


def health_summary(report: dict | None = None) -> tuple:
    """One short line for the main screen: (text, style)."""
    report = report if report is not None else health_report()
    if not report:
        return "Santé : aucun contrôle (Outils > Santé du système)", "dim"
    verdict: Any = report.get("verdict")
    problems = [c for c in report.get("checks", []) if c.get("level") in ("warn", "fail")]
    text = {"ok": "Santé : en bon état", "warn": "Santé : à surveiller", "fail": "Santé : DÉFAILLANT"}.get(
        verdict, "Santé : ?"
    )
    if problems:
        text += f" ({len(problems)} point(s) : Outils > Santé du système)"
    return text, {"ok": "green", "warn": "yellow", "fail": "bold red"}.get(verdict, "")


def about_lines() -> list:
    """Lines of the About screen."""
    return [
        f"VercinGGtoriX {config.VERSION}",
        "Catalogue local d'annonces Nostr NIP-35, interface terminal.",
        "Licence : GPL-3.0-or-later.",
        "Service dérivé de Lighthouse (MIT, commit 4440a68). Voir CREDITS.md, LICENSE.",
        "Documentation et licences : menu Aide, fichiers dans /usr/local/share/doc/vercinggtorix.",
    ]


def conf_value(path: str, key: str) -> str | None:
    """A `KEY=value` line of a configuration file readable by the interface user; None when absent or unreadable."""
    try:
        for line in Path(path).read_text().splitlines():
            if line.startswith(key + "="):
                return line[len(key) + 1 :].strip()
    except OSError:
        pass
    return None


def settings_rows() -> list:
    """The nine headings of `config`, with their present state read from the files the interface may read, the screen
    of the interface that handles them when there is one, and the exact command of the others. Nothing is hidden:
    a heading whose state cannot be read says so. Secrets (keys, identities) are never read here."""

    def safe(function: Any) -> Any:
        try:
            return function()
        except Exception as exc:
            return "illisible : " + clean(str(exc))[:60]

    def identities() -> str:
        mode = SESSION_IDENTITY.get("mode")
        return ("connecté" + (" (distant)" if mode == "3" else "")) if mode else "non connecté"

    def relays() -> str:
        cfg = publication_settings().get("relays") or {}
        names = {
            "prives": "privés",
            "indexation": "indexation",
            "diffusion": "diffusion",
            "nip46": "NIP-46",
            "recherche": "recherche",
        }
        parts = [f"{names[k]} {len(cfg[k])}" for k in names if isinstance(cfg.get(k), list) and cfg.get(k)]
        return ", ".join(parts) or "listes par défaut"

    def folders() -> str:
        return "sauvegardes : " + (
            conf_value("/etc/vercinggtorix/maintenance.conf", "BACKUP_DIR") or "inconnu (fichier non lisible)"
        )

    def connection() -> str:
        try:
            endpoint = tor_endpoint()
            tor = "Tor désactivé (off)" if endpoint is None else f"Tor {endpoint[0]}:{endpoint[1]}"
        except ValueError:
            tor = "Tor non réglé"
        port = None
        try:
            for line in Path(config.CONFIG).read_text().splitlines():
                if line.strip().startswith("port:"):
                    port = line.split(":", 1)[1].strip()
        except OSError:
            pass
        return f"{tor} ; API locale, port {port or 'illisible'}"

    def database() -> str:
        freq = conf_value("/etc/vercinggtorix/maintenance.conf", "FREQUENCY")
        return f"entretien {freq or 'non planifié'} ; sauvegardes gardées : {backups_kept()}"

    def metadata() -> str:
        try:
            text = Path(config.CONFIG).read_text()
            return "TMDB/OMDB " + (
                "actif" if re.search(r"enrichment:\s*\n\s*(?:#.*\n\s*)*enabled: true", text) else "inactif"
            )
        except OSError:
            return "illisible (config.yaml)"

    def user() -> str:
        try:
            return "compte de l'interface : " + Path("/etc/vercinggtorix/ui-user").read_text().strip()
        except OSError:
            return "non défini"

    return [
        {"n": 1, "name": "Identités", "value": safe(identities), "open": "identities", "command": "config → 1"},
        {"n": 2, "name": "Relais", "value": safe(relays), "open": "system", "command": "relays"},
        {"n": 3, "name": "Dossiers", "value": safe(folders), "open": "", "command": "config → 3"},
        {"n": 4, "name": "Connexion", "value": safe(connection), "open": "", "command": "config → 4"},
        {"n": 5, "name": "Base de données", "value": safe(database), "open": "maintenance", "command": "config → 5"},
        {"n": 6, "name": "Sources de métadonnées", "value": safe(metadata), "open": "", "command": "config → 6"},
        {
            "n": 7,
            "name": "Liaison qBittorrent",
            "value": "activée" if qbit_enabled() else "désactivée",
            "open": "",
            "command": "config → 7",
        },
        {
            "n": 8,
            "name": "Catalogue et agrégateur",
            "value": "voir Publication > Agrégateur",
            "open": "bulletin",
            "command": "config → 8",
        },
        {"n": 9, "name": "Compte de l'interface", "value": safe(user), "open": "", "command": "config → 9 (root)"},
    ]


BULLETIN_DEFAULTS = {
    "title": "Les torrents du $date",
    "intro": "$count torrents annoncés dans le catalogue VercinGGtoriX, le $day (UTC).",
    "item": "- [$title]($nostr) — $size — [Magnet]($magnet)",
    "footer": "",
}


BULLETIN_LABELS = {
    "title": "Titre du bulletin",
    "intro": "Introduction",
    "item": "Présentation de chaque torrent",
    "footer": "Pied de page",
}


SCHEDULE_CHOICES = (
    ("Aucun (désactivé)", "no"),
    ("Chaque jour", "daily"),
    ("Chaque semaine", "weekly"),
    ("Chaque mois", "monthly"),
    ("Expression systemd (OnCalendar)", "custom"),
)


def settings_root(payload: dict) -> Any:
    """One system setting through the fixed root operation (directly when already root)."""
    return settings_admin(payload) if os.geteuid() == 0 else admin_call("settings", payload, timeout=600)


def retention_text(seconds: int) -> str:
    """Retention period in seconds as text (``90d``, ``1y``...), ``0`` for none."""
    if not seconds:
        return "0"
    for unit, size in (("y", 365 * 86400), ("m", 30 * 86400), ("d", 86400)):
        if seconds % size == 0:
            return f"{seconds // size}{unit}"
    return f"{seconds // 86400}d"


def retention_seconds(raw: str) -> int:
    """Retention period typed as text (``90d``, ``1y``...) in seconds; ValueError when invalid."""
    raw = raw.strip().lower()
    if raw == "0":
        return 0
    match = re.fullmatch(r"([1-9][0-9]{0,3})([dmy])", raw)
    if not match:
        raise ValueError("Durée invalide : 0 (illimitée), 7d, 6m ou 1y (mois = 30 jours, an = 365 jours).")
    return int(match[1]) * {"d": 1, "m": 30, "y": 365}[match[2]] * 86400


def settings_snapshot() -> dict:
    """The present values of every setting, each read where it lives; a value that cannot be read says why."""

    def safe(function: Any, default: Any = "") -> Any:
        try:
            return function()
        except Exception:
            return default

    cfg = safe(publication_settings, {})
    snap = {"cfg": cfg}

    def tor() -> str:
        endpoint = tor_endpoint()
        return (
            "" if endpoint is None else (f"[{endpoint[0]}]" if ":" in endpoint[0] else endpoint[0]) + f":{endpoint[1]}"
        )

    snap["tor"] = safe(tor)
    snap["tor_state"] = safe(lambda: "désactivé (off)" if tor_endpoint() is None else "réglé", "non réglé ou illisible")

    def api_port() -> str:
        for line in Path(config.CONFIG).read_text().splitlines():
            if line.strip().startswith("port:"):
                return line.split(":", 1)[1].strip()
        return ""

    snap["api_port"] = safe(api_port)
    frequency = conf_value(config.MAINT_CONF, "FREQUENCY") or ""
    snap["schedule_on"] = conf_value(config.MAINT_CONF, "SCHEDULE") == "yes"
    snap["frequency"] = frequency if snap["schedule_on"] else "no"
    snap["backup_dir"] = conf_value(config.MAINT_CONF, "BACKUP_DIR") or "/var/backups/vercinggtorix"
    snap["compact"] = conf_value(config.MAINT_CONF, "COMPACT") == "yes"
    snap["keep"] = str(backups_kept())

    def database_values() -> tuple:
        with closing(ro(config.FACET_DB)) as db:
            db.execute("BEGIN")
            seconds = db.execute("SELECT seconds FROM vcggtx_retention WHERE id=1").fetchone()
            try:
                policy = db.execute(
                    "SELECT relay_daily,unverified_days FROM vcggtx_reject_policy WHERE id=1"
                ).fetchone()
            except sqlite3.Error:
                policy = None
        return (retention_text(seconds[0]) if seconds else "0"), (tuple(policy) if policy else (1000, 30))

    retention, policy = safe(database_values, ("0", (1000, 30)))
    snap["retention"], snap["relay_daily"], snap["unverified_days"] = retention, str(policy[0]), str(policy[1])
    snap["ui_user"] = safe(lambda: Path("/etc/vercinggtorix/ui-user").read_text().strip(), "non défini")
    snap["publication_enabled"] = Path("/etc/vercinggtorix/publication-enabled").exists()
    snap["provider"] = safe(lambda: Path("/etc/vercinggtorix/publication-provider").read_text().strip(), "aucun")
    return snap


def apply_identities(values: dict, snap: dict) -> str:
    """Applies the identities rubric of the settings."""
    cfg = snap["cfg"]
    cfg["remote_persistent_default"] = bool(values["persist"])
    save_publication_settings(cfg)
    return (
        "Conservation par défaut des nouvelles connexions distantes : " + ("oui" if values["persist"] else "non") + "."
    )


def apply_trackers(values: dict, snap: dict) -> str:
    """Applies the trackers rubric of the settings (http, https and udp addresses)."""
    cfg = snap["cfg"]
    cfg["trackers"] = publication_urls(values["trackers"], ("http", "https", "udp"))
    save_publication_settings(cfg)
    return f"{len(cfg['trackers'])} tracker(s) public(s) par défaut enregistré(s)."


def apply_folders(values: dict, snap: dict, defaults: bool = False) -> str:
    """Applies the folders rubric of the settings (media and torrent folders), or their defaults."""
    cfg = snap["cfg"]
    for key, field, must_exist in (("media_directory", "media", True), ("torrent_directory", "torrents", False)):
        raw = "" if defaults else values[field].strip()
        if not raw:
            cfg.pop(key, None)
            continue
        path = Path(raw).expanduser()
        if not path.is_absolute() or (path.exists() and not path.is_dir()) or (must_exist and not path.is_dir()):
            raise ValueError(f"Dossier invalide : {raw}")
        cfg[key] = raw
    save_publication_settings(cfg)
    return "Dossiers par défaut rétablis." if defaults else "Dossiers enregistrés."


def apply_qbit(values: dict, snap: dict) -> str:
    """Applies the qBittorrent rubric of the settings."""
    cfg = snap["cfg"]
    url = values["qbit_url"].strip()
    if url:
        found = publication_urls(url, ("http", "https"))
        if len(found) != 1:
            raise ValueError("Une seule URL attendue.")
        cfg["qbit_url"] = found[0].rstrip("/")
    cfg["qbit_user"] = values["qbit_user"].strip()
    cfg["qbit_enabled"] = bool(values["qbit_enabled"])
    save_publication_settings(cfg)
    return "Liaison qBittorrent " + ("activée" if cfg["qbit_enabled"] else "désactivée") + ", enregistrée."


def apply_alphabets(values: dict, snap: dict) -> str:
    """Applies the alphabets rubric of the settings."""
    cfg = snap["cfg"]
    names = [k for k in SCRIPT_CHOICES if k in set(values["alphabets"])]
    cfg["alphabets"] = names
    cfg["latin_only"] = set(names) == {"Latin"}
    save_publication_settings(cfg)
    try:
        added = send_alphabets(names)
    except RuntimeError as exc:
        return "Sélection enregistrée, mais non transmise au service : " + clean(str(exc))
    text = "Alphabets enregistrés ; le service ne garde que ceux-là (effet sous 15 secondes)."
    if added:
        text += (
            " Ajoutés : "
            + ", ".join(sorted(added))
            + ". Leurs annonces passées ne reviennent qu'en relançant le parcours des relais (menu Connexion)."
        )
    return text


def apply_bulletin(values: dict, snap: dict, defaults: bool = False) -> str:
    """Applies the bulletin rubric of the settings (template and relays), or its defaults."""
    cfg = snap["cfg"]
    template = {}
    if not defaults:
        for field in BULLETIN_DEFAULTS:
            text = values["bulletin_" + field]
            if text and text != BULLETIN_DEFAULTS[field]:
                template[field] = text
    try:
        bulletin_event(
            "2026-12-10", [dict(title="Exemple", category=0, hash="a" * 40, size=1, event_id="a" * 64)], template
        )
    except (ValueError, KeyError):
        raise ValueError("Modèle invalide : rien enregistré.") from None
    cfg["bulletin_template"] = template
    save_publication_settings(cfg)
    return "Modèle du bulletin par défaut rétabli." if defaults else "Modèle du bulletin enregistré."


def apply_metadata(values: dict, snap: dict) -> str:
    """Applies the metadata rubric of the settings (providers, keys, language)."""
    cfg = snap["cfg"]
    settings = cfg.setdefault("metadata", {})
    done = []
    if values["language"] in ("fr", "en"):
        cfg["metadata_language"] = values["language"]
    for name, (label, _url, _help, required) in METADATA_PROVIDERS.items():
        p = settings.setdefault(name, {})
        wanted = bool(values["meta_" + name])
        key = values.get("key_" + name, "").strip()
        if not wanted:
            if p.get("enabled", True) and (p.get("key") or not required):
                done.append(f"{label} désactivée")
            p["enabled"] = False
            continue
        if required and not key and not p.get("key"):
            raise ValueError(f"{label} : saisir l'identifiant (clé API) pour l'activer.")
        candidate = dict(p)
        candidate["enabled"] = True
        if key:
            candidate["key"] = key
        if key or not p.get("enabled", True) or not p.get("test_state"):
            trial = dict(cfg)
            trial["metadata"] = {**settings, name: candidate}
            try:
                metadata_validate(name, trial)
            except Exception as exc:
                raise ValueError(
                    f"{label} : échec du test ({str(exc) if isinstance(exc, ValueError) else type(exc).__name__}) ; réglage précédent conservé."
                ) from None
            candidate["test_state"] = "accessible"
            done.append(f"{label} testée et active")
        settings[name] = candidate
    save_publication_settings(cfg)
    return "Enregistré : " + ("; ".join(done) if done else "aucun changement") + "."


def apply_tor(values: dict, snap: dict) -> Any:
    """Applies the Tor rubric of the settings (SOCKS5 address)."""
    endpoint = values["tor"].strip()
    if not endpoint:
        raise ValueError("Adresse du proxy SOCKS5 attendue (adresse IP et port, ex. 192.0.2.10:9050).")
    return settings_root({"name": "tor", "endpoint": endpoint})


def apply_api(values: dict, snap: dict) -> Any:
    """Applies the API rubric of the settings (port)."""
    port = values["api_port"].strip()
    if not port.isdecimal():
        raise ValueError("Port invalide (1024 à 65535).")
    return settings_root({"name": "api", "port": int(port), "regenerate": bool(values["api_newkey"])})


def apply_schedule(values: dict, snap: dict) -> Any:
    """Applies the maintenance schedule through the root operation."""
    choice = values["frequency"]
    if choice == "no":
        return settings_root({"name": "schedule", "frequency": "no"})
    frequency = values["expression"].strip() if choice == "custom" else choice
    if not frequency:
        raise ValueError("Expression systemd attendue, par exemple « *-*-* 03:30:00 ».")
    return settings_root(
        {
            "name": "schedule",
            "frequency": frequency,
            "dir": values["backup_dir"].strip(),
            "compact": "yes" if values["compact"] else "no",
        }
    )


def apply_keep(values: dict, snap: dict) -> Any:
    """Applies the number of backups to keep through the root operation."""
    count = values["keep"].strip()
    if not count.isdecimal():
        raise ValueError("Nombre entier de 0 à 999 attendu (0 = tout garder).")
    return settings_root({"name": "keep", "count": int(count)})


def apply_retention(values: dict, snap: dict) -> Any:
    """Applies the retention period through the root operation."""
    return settings_root({"name": "retention", "seconds": retention_seconds(values["retention"])})


def apply_rejects(values: dict, snap: dict) -> Any:
    """Applies the rejects rubric of the settings (daily relay count, days before an unverified title is dropped)."""
    relay, days = values["relay_daily"].strip(), values["unverified_days"].strip()
    if not (relay.isdecimal() and days.isdecimal()):
        raise ValueError("Deux nombres entiers attendus.")
    return settings_root({"name": "rejects", "relay_daily": int(relay), "unverified_days": int(days)})


def settings_rubrics(snap: dict) -> list:
    """The nine headings. A field is (id, label, kind, value, options) ; kinds: text, secret, check, select, multi, info.
    An action is (id, label, role, handler) ; a handler name starting with `open:` opens a screen of the interface."""
    cfg = snap["cfg"]
    allowed = cfg.get("alphabets", ["Latin"] if cfg.get("latin_only", True) else list(SCRIPT_CHOICES))
    template = {**BULLETIN_DEFAULTS, **cfg.get("bulletin_template", {})}
    meta = cfg.get("metadata", {})
    metadata_fields: list[tuple] = [
        (
            "language",
            "Langue préférée",
            "select",
            cfg.get("metadata_language", "fr"),
            (("Français", "fr"), ("English", "en")),
        )
    ]
    for name, (label, _url, _help_text, required) in METADATA_PROVIDERS.items():
        p = meta.get(name, {})
        metadata_fields.append(
            (
                "meta_" + name,
                f"{label} — {metadata_status(name, p)}",
                "check",
                p.get("enabled", True) and (not required or bool(p.get("key"))),
                (),
            )
        )
        if required:
            metadata_fields.append(
                ("key_" + name, f"{label} : identifiant (clé API, masqué ; vide = inchangé)", "secret", "", ())
            )
    return [
        {
            "n": 1,
            "name": "Identités",
            "fields": [
                (
                    "persist",
                    "Conserver par défaut les nouvelles connexions à un signataire distant (Amber, bunker)",
                    "check",
                    cfg.get("remote_persistent_default", True),
                    (),
                ),
                (
                    "pub",
                    "Publication NIP-35 : "
                    + ("activée" if snap["publication_enabled"] else "désactivée")
                    + " ; fournisseur de signature : "
                    + snap["provider"]
                    + ". Son installation (nak, ffmpeg) est faite par root : ./vercinggtorix.sh config publish.",
                    "info",
                    "",
                    (),
                ),
            ],
            "actions": [
                ("save-identities", "Enregistrer", "primary", apply_identities),
                ("open-identities", "Gérer les identités…", "", "open:identities"),
            ],
        },
        {
            "n": 2,
            "name": "Relais",
            "fields": [
                (
                    "trackers",
                    "Trackers publics par défaut des nouveaux torrents (URL séparées par des espaces)",
                    "text",
                    " ".join(cfg.get("trackers", [])),
                    (),
                )
            ],
            "actions": [
                ("save-trackers", "Enregistrer les trackers", "primary", apply_trackers),
                ("open-relays", "Listes de relais et découverte…", "", "open:system"),
            ],
        },
        {
            "n": 3,
            "name": "Dossiers",
            "fields": [
                (
                    "media",
                    "Dossier des médias (vide = dossier de lancement)",
                    "text",
                    cfg.get("media_directory", ""),
                    (),
                ),
                (
                    "torrents",
                    "Dossier des fichiers .torrent (vide = défaut)",
                    "text",
                    cfg.get("torrent_directory", ""),
                    (),
                ),
                (
                    "data",
                    f"Base : /var/lib/vercinggtorix (emplacement fixe). Sauvegardes : {snap['backup_dir']} (rubrique Base de données).",
                    "info",
                    "",
                    (),
                ),
            ],
            "actions": [
                ("save-folders", "Enregistrer", "primary", apply_folders),
                ("default-folders", "Valeurs par défaut", "", lambda v, s: apply_folders(v, s, True)),
            ],
        },
        {
            "n": 4,
            "name": "Connexion",
            "fields": [
                (
                    "tor",
                    "Proxy Tor SOCKS5 : adresse:port (état : "
                    + snap["tor_state"]
                    + "). Vérifié (TCP, authentification, sortie Tor) puis le service redémarre.",
                    "text",
                    snap["tor"],
                    (),
                ),
                ("api_port", "Port de l'API locale (1024 à 65535, adresse 127.0.0.1)", "text", snap["api_port"], ()),
                ("api_newkey", "Générer une nouvelle clé de lecture de l'API", "check", False, ()),
                (
                    "why",
                    "Se règlent en root seulement : « off » pour Tor, une adresse d'API hors de la boucle locale (./vercinggtorix.sh config).",
                    "info",
                    "",
                    (),
                ),
            ],
            "actions": [
                ("apply-tor", "Appliquer Tor", "primary", apply_tor),
                ("apply-api", "Appliquer l'API", "", apply_api),
            ],
        },
        {
            "n": 5,
            "name": "Base de données",
            "fields": [
                (
                    "frequency",
                    "Sauvegarde et entretien automatiques",
                    "select",
                    snap["frequency"] if snap["frequency"] in ("no", "daily", "weekly", "monthly") else "custom",
                    SCHEDULE_CHOICES,
                ),
                (
                    "expression",
                    "Expression systemd si choisie (ex. *-*-* 03:30:00)",
                    "text",
                    snap["frequency"] if snap["frequency"] not in ("no", "daily", "weekly", "monthly") else "",
                    (),
                ),
                ("backup_dir", "Dossier de sauvegarde (chemin absolu, réservé à root)", "text", snap["backup_dir"], ()),
                ("compact", "Compacter aussi la base à chaque passage", "check", snap["compact"], ()),
                ("keep", "Sauvegardes horodatées conservées (0 = toutes)", "text", snap["keep"], ()),
                ("retention", "Rétention des annonces : 0 (illimitée), 7d, 6m, 1y", "text", snap["retention"], ()),
                (
                    "relay_daily",
                    "Refus comptés au plus par relais et par jour (0 = sans limite)",
                    "text",
                    snap["relay_daily"],
                    (),
                ),
                ("unverified_days", "Jours de conservation d'une ligne de refus", "text", snap["unverified_days"], ()),
            ],
            "actions": [
                ("apply-schedule", "Appliquer la planification", "primary", apply_schedule),
                ("apply-keep", "Appliquer les sauvegardes", "", apply_keep),
                ("apply-retention", "Appliquer la rétention", "", apply_retention),
                ("apply-rejects", "Appliquer les limites de refus", "", apply_rejects),
                ("open-maintenance", "Entretien de la base…", "", "open:maintenance"),
            ],
        },
        {
            "n": 6,
            "name": "Sources de métadonnées",
            "fields": metadata_fields,
            "actions": [("save-metadata", "Tester et enregistrer", "primary", apply_metadata)],
        },
        {
            "n": 7,
            "name": "Liaison qBittorrent",
            "fields": [
                (
                    "qbit_url",
                    "URL de la WebUI (http ou https)",
                    "text",
                    cfg.get("qbit_url", "http://127.0.0.1:8080"),
                    (),
                ),
                ("qbit_user", "Utilisateur (vide = aucun)", "text", cfg.get("qbit_user", ""), ()),
                (
                    "qbit_enabled",
                    "Liaison depuis l'interface (téléchargement, mise en partage)",
                    "check",
                    cfg.get("qbit_enabled") is True,
                    (),
                ),
                (
                    "module",
                    "Le module de recherche de qBittorrent s'installe et se retire par root : ./vercinggtorix.sh config (rubrique 7).",
                    "info",
                    "",
                    (),
                ),
            ],
            "actions": [("save-qbit", "Enregistrer", "primary", apply_qbit)],
        },
        {
            "n": 8,
            "name": "Catalogue et agrégateur",
            "fields": [
                (
                    "alphabets",
                    "Alphabets autorisés dans le catalogue",
                    "multi",
                    [k for k in SCRIPT_CHOICES if k in set(allowed)],
                    SCRIPT_CHOICES,
                )
            ]
            + [
                (
                    "bulletin_" + f,
                    BULLETIN_LABELS[f] + (" ($title $size $nostr $magnet)" if f == "item" else " ($date $day $count)"),
                    "text",
                    template[f],
                    (),
                )
                for f in BULLETIN_DEFAULTS
            ],
            "actions": [
                ("save-alphabets", "Enregistrer les alphabets", "primary", apply_alphabets),
                ("save-bulletin", "Enregistrer le modèle du bulletin", "", apply_bulletin),
                ("default-bulletin", "Modèle par défaut", "", lambda v, s: apply_bulletin(v, s, True)),
            ],
        },
        {
            "n": 9,
            "name": "Compte de l'interface",
            "fields": [
                ("user", "Compte de l'interface : " + snap["ui_user"], "info", "", ()),
                (
                    "why",
                    "Ce compte et sa règle sudo fixent les droits de l'interface : elle ne les modifie pas elle-même (une interface compromise "
                    "pourrait s'octroyer des droits). Création ou changement du compte : ./vercinggtorix.sh config (rubrique 9), en root.",
                    "info",
                    "",
                    (),
                ),
            ],
            "actions": [],
        },
    ]


def doc_roots() -> list:
    """Where the documents are looked for: the installed folder, then the folder of this program (sources)."""
    return [config.DOC_INSTALLED, config.SOURCE_DIR]


def doc_find(name: str) -> Path | None:
    """Path of an installed document by file name, or None; symbolic links are refused."""
    for root in doc_roots():
        candidate = root / name
        if candidate.is_file() and not candidate.is_symlink():
            return candidate
    return None


def doc_entries(kind: str) -> list:
    """The documents of one Aide entry: [(label, path or None)]; None = file not installed."""
    if kind == "docs":
        names = [
            ("README : index de la documentation", "README.md"),
            ("Tutoriel : installation et première recherche", "docs/TUTORIEL.md"),
            ("Guides : tâches", "docs/GUIDES.md"),
            ("Référence : commandes, menus, API, valeurs", "docs/REFERENCE.md"),
            ("Explication : conception et choix", "docs/EXPLICATION.md"),
            ("Événements de sortie : codes (EVENTS)", "docs/EVENTS.md"),
            ("BUILD : construire depuis les sources", "BUILD.md"),
            ("Compatibilité et limites", "LIMITES.md"),
            ("CREDITS", "CREDITS.md"),
        ]
        return [(label, doc_find(name)) for label, name in names]
    if kind == "changelog":
        return [("Notes de version (CHANGELOG)", doc_find("CHANGELOG.md"))]
    entries = [
        ("Licence du projet : GPL-3.0-or-later", doc_find("LICENSE")),
        ("Lighthouse (service) : MIT", doc_find("LICENSES/Lighthouse-MIT.txt")),
        ("Composants tiers : vue d'ensemble", doc_find("THIRD_PARTY_NOTICES.md")),
    ]
    for root in doc_roots():
        generated = root / "LICENSES" / "generated"
        if generated.is_dir():
            entries += [
                ("Go : " + str(f.relative_to(generated)), f)
                for f in sorted(generated.rglob("*"))
                if f.is_file() and not f.is_symlink()
            ]
            break
    seen = set()
    for site in sorted(Path("/usr/local/lib/vercinggtorix/venv/lib").glob("python3*/site-packages")):
        for info in sorted(site.glob("*.dist-info")):
            for f in sorted(
                list(info.glob("LICEN[CS]E*"))
                + list(info.glob("COPYING*"))
                + list((info / "licenses").rglob("*") if (info / "licenses").is_dir() else [])
            ):
                if f.is_file() and not f.is_symlink() and f not in seen:
                    seen.add(f)
                    entries.append(("Python : " + info.name[: -len(".dist-info")] + " (" + f.name + ")", f))
    return entries


SETTING_FREQUENCIES = ("daily", "weekly", "monthly")


def settings_admin(data: dict) -> str:
    """Root operation `settings`: one fixed system setting, checked here and again by `settings-do` of the script.
    Not settable from the interface (they would widen its own privileges): the interface account and its sudo
    rule, a Tor setting « off », an API address outside the loopback."""
    name = data.get("name")

    def whole(key: str, low: int, high: int) -> str:
        value = data.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError("Paramètres invalides.")
        return str(value)

    if name == "tor":
        keys = {"name", "endpoint"}
        endpoint = data.get("endpoint")
        if not isinstance(endpoint, str) or re.fullmatch(r"(\[[0-9a-fA-F:.]+\]|[0-9.]+):[0-9]{1,5}", endpoint) is None:
            raise ValueError("Adresse du proxy SOCKS5 invalide (adresse IP et port).")
        try:
            import ipaddress

            host, _, port = endpoint.rpartition(":")
            ipaddress.ip_address(host.strip("[]"))
            if not 1 <= int(port) <= 65535:
                raise ValueError
        except ValueError:
            raise ValueError("Adresse du proxy SOCKS5 invalide (adresse IP et port).") from None
        args = ["tor", endpoint]
    elif name == "schedule":
        if data.get("frequency") == "no":
            keys, args = {"name", "frequency"}, ["schedule", "no"]
        else:
            keys = {"name", "frequency", "dir", "compact"}
            frequency, directory = data.get("frequency"), data.get("dir")
            if (
                not isinstance(frequency, str)
                or len(frequency) > 100
                or re.fullmatch(r"[A-Za-z0-9 ,.*:/~+-]+", frequency) is None
            ):
                raise ValueError("Fréquence invalide.")
            if (
                not isinstance(directory, str)
                or len(directory) > 200
                or re.fullmatch(r"/[A-Za-z0-9._/-]+", directory) is None
            ):
                raise ValueError("Dossier de sauvegarde invalide (chemin absolu, lettres, chiffres, . _ - /).")
            if data.get("compact") not in ("yes", "no"):
                raise ValueError("Compactage : yes ou no.")
            args = ["schedule", frequency, directory, data["compact"]]
    elif name == "keep":
        keys, args = {"name", "count"}, ["keep", whole("count", 0, 999)]
    elif name == "rejects":
        keys, args = (
            {"name", "relay_daily", "unverified_days"},
            ["rejects", whole("relay_daily", 0, 9999999), whole("unverified_days", 0, 99999)],
        )
    elif name == "retention":
        keys, args = {"name", "seconds"}, ["retention", whole("seconds", 0, 999999999)]
    elif name == "api":
        keys = {"name", "port", "regenerate"}
        if not isinstance(data.get("regenerate"), bool):
            raise ValueError("Paramètres invalides.")
        args = ["api", "127.0.0.1", whole("port", 1024, 65535), "yes" if data["regenerate"] else "no"]
    else:
        raise ValueError("Réglage inconnu.")
    if set(data) != keys:
        raise ValueError("Paramètres invalides.")
    script = "/usr/local/lib/vercinggtorix/vercinggtorix.sh"
    try:
        done = subprocess.run(
            [script, "settings-do", *args],
            input="",
            text=True,
            capture_output=True,
            timeout=600,
            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"},
        )
    except FileNotFoundError:
        raise RuntimeError(
            f"Script d'installation absent : {script}. Relancer « ./vercinggtorix.sh install » depuis le paquet complet."
        ) from None
    text = clean((done.stdout or "") + (done.stderr or ""))[:800]
    if done.returncode != 0:
        raise RuntimeError(text or "Réglage refusé.")
    return text


def publication_enabled() -> bool:
    """True when the installation enabled the publication module."""
    return config.PUBLICATION_ENABLED.exists()


def signing_ready() -> bool:
    """True when the installation validated the signature of announcements."""
    return config.SIGNING_READY.exists()


__all__ = [
    "BULLETIN_DEFAULTS",
    "BULLETIN_LABELS",
    "MAINTENANCE_HELP",
    "SCHEDULE_CHOICES",
    "SETTING_FREQUENCIES",
    "about_lines",
    "apply_alphabets",
    "apply_api",
    "apply_bulletin",
    "apply_folders",
    "apply_identities",
    "apply_keep",
    "apply_metadata",
    "apply_qbit",
    "apply_rejects",
    "apply_retention",
    "apply_schedule",
    "apply_tor",
    "apply_trackers",
    "conf_value",
    "doc_entries",
    "doc_find",
    "doc_roots",
    "health_lines",
    "health_report",
    "health_summary",
    "load_ui_prefs",
    "maintenance_help",
    "maintenance_relay_labels",
    "publication_enabled",
    "retention_seconds",
    "retention_text",
    "save_ui_prefs",
    "settings_admin",
    "settings_root",
    "settings_rows",
    "settings_rubrics",
    "settings_snapshot",
    "signing_ready",
]
