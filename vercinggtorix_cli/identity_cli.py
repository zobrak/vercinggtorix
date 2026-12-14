# SPDX-License-Identifier: GPL-3.0-or-later
"""Interactive menus of the command line (config identities). Prints and reads the keyboard; not part of the display layer."""

import os
import subprocess
import sys
from pathlib import Path

from vercinggtorix_core import identity as identity_core
from vercinggtorix_core.admin import maintenance
from vercinggtorix_core.catalogue import SCRIPT_CHOICES, send_alphabets
from vercinggtorix_core.identity import (
    SESSION_IDENTITY,
    QRSigner,
    activate_qr,
    clear_session,
    connect_remote,
    generate_session,
    identity_error,
    identity_registry,
    nip49_crypt,
    public_identity,
    qr_dependencies,
    qr_matrix,
    remember_identity,
    restore_remote_session,
    revoke_remote_session,
    save_remote_session,
)
from vercinggtorix_core.pubconfig import (
    DEFAULT_PUB_RELAYS,
    QR_DEFAULT_RELAYS,
    publication_settings,
    publication_urls,
    relay_list_default,
    relay_list_urls,
    save_publication_settings,
)
from vercinggtorix_core.publication import (
    METADATA_PROVIDERS,
    metadata_status,
    metadata_test_all,
    metadata_validate,
    torrent_directory,
)
from vercinggtorix_core.quarantine import bulletin_event
from vercinggtorix_core.text import clean


def configure_metadata(cfg: dict) -> bool:
    """Command line setting of the metadata sources."""
    import getpass

    settings = cfg.setdefault("metadata", {})
    metadata_test_all(cfg)
    while True:
        names = list(METADATA_PROVIDERS)
        print("\nSOURCES DE MÉTADONNÉES")
        for i, n in enumerate(names, 1):
            print(f"{i} {METADATA_PROVIDERS[n][0]:15} {metadata_status(n, settings.get(n, {}))}")
        print("9  Langue préférée\n10 Retester toutes les sources\n\n0  Retour")
        choice = input("Choix : ").strip()
        if choice == "0":
            return False
        if choice == "10":
            metadata_test_all(cfg)
            continue
        if choice == "9":
            lang = input("Langue (fr/en) : ").strip()
            if lang in ("fr", "en"):
                cfg["metadata_language"] = lang
                save_publication_settings(cfg)
            continue
        if not choice.isdecimal() or not 1 <= int(choice) <= len(names):
            continue
        n = names[int(choice) - 1]
        label, url, helptext, required = METADATA_PROVIDERS[n]
        p = settings.setdefault(n, {})
        print(label, metadata_status(n, p), url, helptext, sep="\n")
        print("1 Activer" if not p.get("enabled", True) or required and not p.get("key") else "1 Désactiver")
        if required:
            print("2 Saisir/remplacer identifiant et activer\n3 Supprimer identifiant")
        print("4 Tester la connexion\n\n0 Retour")
        choice = input("Choix : ").strip()
        if choice == "3" and required:
            p.pop("key", None)
            p.pop("verified", None)
            p.pop("test_state", None)
            p["enabled"] = False
        elif choice in ("1", "2", "4"):
            if choice == "1" and p.get("enabled", True) and (not required or p.get("key")):
                p["enabled"] = False
            else:
                candidate = dict(p)
                if required and (choice == "2" or not candidate.get("key")):
                    key = getpass.getpass(
                        "Clé v3 ou jeton API Read Access (masqué) : " if n == "tmdb" else "Clé API (masquée) : "
                    ).strip()
                    if not key:
                        print("Annulé.")
                        continue
                    candidate["key"] = key
                candidate["enabled"] = True
                trial = dict(cfg)
                trial["metadata"] = {**settings, n: candidate}
                print("Validation auprès du fournisseur…", flush=True)
                try:
                    metadata_validate(n, trial)
                except Exception as exc:
                    print(
                        "Échec du test :",
                        str(exc) if isinstance(exc, ValueError) else type(exc).__name__,
                        "— configuration précédente conservée.",
                    )
                    continue
                candidate["test_state"] = "accessible"
                if choice == "4" and not p.get("enabled", True) and p.get("key") == candidate.get("key"):
                    candidate["enabled"] = False
                settings[n] = candidate
                print("Test réussi — " + metadata_status(n, candidate))
        else:
            continue
        save_publication_settings(cfg)
        print("Configuration enregistrée — " + metadata_status(n, settings[n]))


def configure_identity_retention(cfg: dict) -> None:
    """Command line setting of the retention of identities."""
    import time

    days = input("Conservation en jours (0 = jusqu’à suppression) [0] : ").strip() or "0"
    if not days.isdecimal():
        raise ValueError("Durée invalide")
    cfg["identity_expires"] = time.time() + int(days) * 86400 if int(days) else None


def remote_config_menu() -> bool:
    """Command line menu of the remote signer."""
    while True:
        cfg = publication_settings()
        print("Session distante enregistrée : " + str((cfg.get("remote_session") or {}).get("pubkey", "aucune")))
        print(
            "Conservation par défaut des nouvelles connexions distantes : "
            + ("oui" if cfg.get("remote_persistent_default", True) else "non")
        )
        print(
            "1 Conserver la session active\n2 Restaurer et ouvrir l’interface\n3 Révoquer la session\n4 Effacer localement\n5 Changer la conservation par défaut\n0 Retour"
        )
        choice = input("Choix : ").strip()
        try:
            if choice == "0":
                return False
            if choice == "5":
                cfg["remote_persistent_default"] = not cfg.get("remote_persistent_default", True)
                save_publication_settings(cfg)
                print("Conservation par défaut : " + ("oui" if cfg["remote_persistent_default"] else "non"))
            elif choice == "1":
                save_remote_session()
                print("Session distante enregistrée.")
            elif choice == "2":
                restore_remote_session()
                print("Session restaurée.")
                return True
            elif choice == "3":
                print("Révocation : " + revoke_remote_session())
            elif (
                choice == "4"
                and input("Effacer la session locale sans garantie de révocation ? 1 Oui / 0 Non : ") == "1"
            ):
                cfg.pop("remote_session", None)
                save_publication_settings(cfg)
                clear_session()
                print("Session locale effacée ; vérifier Amber.")
        except Exception as exc:
            print("Échec :", identity_error(exc))


def qr_cli() -> bool:
    """Command line QR connection."""
    if not qr_dependencies():
        raise RuntimeError("Appairage QR : installer python3-qrcode et python3-websocket.")
    defaults = " ".join(publication_settings().get("relays", {}).get("nip46") or QR_DEFAULT_RELAYS)
    relay = input(f"Relais NIP-46 [{defaults}] : ").strip() or defaults
    remote = QRSigner(relay)

    def show(uri: str) -> None:
        matrix = qr_matrix(uri)
        if len(matrix) % 2:
            matrix.append([False] * len(matrix[0]))
        for message in remote.diagnostics:
            print(message)
        print("Relais disponibles : " + ", ".join(remote.connections))
        print("Scanner dans Amber ; Ctrl+C pour annuler.")
        for i in range(0, len(matrix), 2):
            print(
                "".join(
                    ("\x1b[30m" if a else "\x1b[97m") + ("\x1b[40m" if b else "\x1b[107m") + "▀"
                    for a, b in zip(matrix[i], matrix[i + 1])
                )
                + "\x1b[0m"
            )
        print("Autoriser ensuite la signature de vérification non publiée.")

    remote.pair(show)
    activate_qr(remote, lambda notice: print(notice, file=sys.stderr))
    print("Signataire connecté :", remote.pubkey)
    return True


def configure_remote_login(choice: str) -> bool:
    """Command line login choice."""
    import getpass

    mode = input("1 Session éphémère\n2 Session persistante\n0 Annuler\n\nChoix : ").strip()
    if mode == "0":
        return False
    if mode not in ("1", "2"):
        raise ValueError("Choix invalide.")
    if mode == "2":
        if publication_settings().get("remote_session"):
            raise ValueError(
                "Une session distante est déjà enregistrée. Révoquer ou effacer celle-ci dans le menu 7 avant un nouvel appairage."
            )
        print("Session persistante : retour au menu après connexion, sans ouvrir l’interface.")
    else:
        print("Session éphémère : l’interface va s’ouvrir après connexion.")
    identity_core.REMOTE_EPHEMERAL_CHOICE = mode == "1"
    try:
        if choice == "5":
            bunker = getpass.getpass("bunker:// : ")
            print("Autoriser la signature de vérification dans Amber (aucune publication).")
            connect_remote(bunker, notify=lambda notice: print(notice, file=sys.stderr))
        else:
            if not qr_cli():
                return False
        print("Signataire connecté :", SESSION_IDENTITY["npub"])
        if mode == "1":
            return True
        save_remote_session()
        clear_session()
        print("Session persistante enregistrée. Restaurer via le menu 7 ou depuis Identités dans l’interface.")
        return False
    except BaseException:
        clear_session()
        raise
    finally:
        identity_core.REMOTE_EPHEMERAL_CHOICE = False


def configure_publication(section: str = "all") -> bool:
    """Command line setting of the publication."""
    import getpass

    cfg = publication_settings()
    registry = identity_registry(cfg)
    cfg.setdefault("relays", {k: list(v) for k, v in DEFAULT_PUB_RELAYS.items()})
    save_publication_settings(cfg)
    while True:
        print(
            "\nIdentité par défaut :",
            "signataire distant persistant"
            if cfg.get("remote_session") and cfg.get("remote_autostart", True)
            else (cfg.get("active_identity") if cfg.get("default_identity") == "2" else "éphémère"),
        )
        print(
            "1 Utiliser une identité éphémère par défaut (à chaque ouverture)\n2 Générer et conserver une identité chiffrée\n3 Importer ncryptsec pour cette session et ouvrir l'interface\n4 Importer et conserver ncryptsec\n5 Connexion bunker\n6 Appairage QR Amber\n7 Gérer les identités enregistrées"
        )
        if section == "all":
            print("8 Configurer les relais\n9 Dossier des fichiers .torrent")
        print("0 Retour")
        choice = input("Choix : ").strip()
        try:
            if choice == "0":
                return False
            if choice == "1":
                cfg.pop("active_identity", None)
                cfg["default_identity"] = "1"
                cfg["remote_autostart"] = False
                save_publication_settings(cfg)
                clear_session()
                print("Préférence enregistrée : une identité éphémère sera créée à chaque ouverture.")
                continue
            if choice in ("2", "3", "4"):
                encrypted = getpass.getpass("ncryptsec1 : ") if choice != "2" else ""
                password = getpass.getpass("Phrase secrète : ")
                if choice == "2":
                    if not password or password != getpass.getpass("Confirmer : "):
                        raise ValueError("Phrases secrètes différentes ou vides")
                    identity = generate_session()
                    secret = identity["secret"]
                    encrypted = nip49_crypt(secret, password, True)
                    npub = identity["npub"]
                else:
                    secret = nip49_crypt(encrypted, password, False)
                    npub = public_identity(secret)
                if choice == "3":
                    clear_session()
                    SESSION_IDENTITY.update(secret=secret, npub=npub, mode="1", label="Identité importée")
                    print("Identité importée pour la session :", npub)
                    return True
                name = input("Nom de l'identité : ").strip()
                days = input("Conservation en jours (0 = sans expiration) [0] : ").strip() or "0"
                remember_identity(cfg, name, encrypted, npub, days)
                print("Identité enregistrée et sélectionnée :", name, npub)
            elif choice in ("5", "6"):
                if configure_remote_login(choice):
                    return True
                cfg = publication_settings()
                registry = identity_registry(cfg)
            elif choice == "7":
                names = list(registry)
                remote = cfg.get("remote_session")
                if not names and not remote:
                    print("Aucune identité enregistrée.")
                    continue
                for i, name in enumerate(names, 1):
                    print(i, name, "— locale —", registry[name].get("npub") or "npub non vérifiée")
                if remote:
                    print(len(names) + 1, "— distante persistante —", remote.get("pubkey", "")[:16])
                idx = input("Numéro (Entrée = retour) : ").strip()
                if not idx:
                    print("Annulé.")
                    continue
                if not idx.isdecimal() or not 1 <= int(idx) <= len(names) + bool(remote):
                    raise ValueError("Choix invalide")
                if remote and int(idx) == len(names) + 1:
                    action = input(
                        "1 Définir par défaut\n2 Restaurer et ouvrir l’interface\n3 Révoquer\n4 Effacer localement\n0 Retour\n\nChoix : "
                    ).strip()
                    if action == "1":
                        cfg["remote_autostart"] = True
                        save_publication_settings(cfg)
                        print("Signataire distant sélectionné par défaut.")
                    elif action == "2":
                        restore_remote_session()
                        print("Session restaurée.")
                        return True
                    elif action == "3" and input("Révoquer la session distante ? 1 Oui / 0 Non : ") == "1":
                        print("Révocation : " + revoke_remote_session())
                    elif action == "4" and input("Effacer sans garantie de révocation ? 1 Oui / 0 Non : ") == "1":
                        cfg.pop("remote_session", None)
                        cfg["remote_autostart"] = False
                        save_publication_settings(cfg)
                        print("Session locale effacée ; vérifier Amber.")
                    cfg = publication_settings()
                    registry = identity_registry(cfg)
                    continue
                name = names[int(idx) - 1]
                action = input("1 Sélectionner\n2 Exporter chiffrée\n3 Supprimer\n0 Retour\n\nChoix : ").strip()
                if action == "1":
                    cfg["active_identity"] = name
                    cfg["default_identity"] = "2"
                    cfg["remote_autostart"] = False
                    save_publication_settings(cfg)
                    print("Identité sélectionnée :", name)
                elif action == "2":
                    path = Path(input("Fichier de destination : ")).expanduser()
                    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    with os.fdopen(fd, "w") as f:
                        f.write(registry[name]["encrypted"] + "\n")
                    print("Export chiffré créé.")
                elif action == "3" and input("Supprimer cette identité locale ? 1 Oui / 0 Non : ") == "1":
                    del registry[name]
                    identity_registry(cfg)
                    save_publication_settings(cfg)
                    print("Identité supprimée :", name)
                else:
                    print("Annulé.")
            elif choice == "8" and section == "all":
                configure_relay_menu(cfg)
            elif choice == "9" and section == "all":
                current = torrent_directory(cfg)
                raw = input(f"Dossier des fichiers .torrent [{current}] : ").strip()
                if raw:
                    dest = Path(raw).expanduser()
                    if not dest.is_absolute():
                        raise ValueError("Indiquer un chemin absolu ou ~/...")
                    if dest.exists() and not dest.is_dir():
                        raise ValueError("La destination doit être un dossier.")
                    cfg["torrent_directory"] = raw
                    save_publication_settings(cfg)
                print("Dossier par défaut :", torrent_directory(cfg))
            else:
                print("Choix invalide.")
        except KeyboardInterrupt:
            print("Annulé.")
        except Exception as exc:
            print("Échec :", identity_error(exc))


def configure_user_section(section: str) -> bool:
    """Command line setting of one section of the user settings."""
    cfg = publication_settings()
    cfg.setdefault("relays", {k: list(v) for k, v in DEFAULT_PUB_RELAYS.items()})
    if section == "identities":
        return configure_publication("identities")
    if section == "metadata":
        return configure_metadata(cfg)
    if section == "catalogue":
        while True:
            print("\nCATALOGUE ET AGRÉGATEUR\n1 Alphabets autorisés\n2 Modèle de publication\n0 Retour")
            choice = input("Choix : ").strip()
            if choice == "0":
                return False
            if choice == "1":
                current = set(cfg.get("alphabets", ["Latin"] if cfg.get("latin_only", True) else SCRIPT_CHOICES))
                while True:
                    for i, k in enumerate(SCRIPT_CHOICES, 1):
                        print(f"[{'X' if k in current else ' '}] {i} {k}")
                    raw = input("Numéro = basculer, T = tous, D = aucun, V = valider, 0 = annuler : ").strip().lower()
                    if raw == "0":
                        break
                    if raw == "t":
                        current = set(SCRIPT_CHOICES)
                    elif raw == "d":
                        current = set()
                    elif raw == "v":
                        cfg["alphabets"] = [k for k in SCRIPT_CHOICES if k in current]
                        cfg["latin_only"] = current == {"Latin"}
                        save_publication_settings(cfg)
                        try:
                            added = send_alphabets(cfg["alphabets"])
                        except RuntimeError as exc:
                            print("Sélection enregistrée, mais non transmise au service : " + str(exc))
                            break
                        print(
                            "Le service n'enregistre plus que les annonces de ces alphabets (effet sous 15 secondes)."
                        )
                        if added:
                            print(
                                "Alphabets ajoutés : "
                                + ", ".join(sorted(added))
                                + ". Leurs annonces passées n'ont pas été mises en base :"
                            )
                            print(
                                "elles ne reviennent qu'en relisant l'historique des relais (redémarrage du service, sauvegarde préalable)."
                            )
                            if input("Relire l'historique maintenant ? [O/n] ").strip().lower() in (
                                "",
                                "o",
                                "oui",
                                "y",
                            ):
                                try:
                                    print(maintenance("history"))
                                except (RuntimeError, subprocess.CalledProcessError) as exc:
                                    print("Relecture non lancée : " + str(exc))
                            else:
                                print("Plus tard : F7 (entretien), opération « history ».")
                        break
                    elif raw.isdecimal() and 1 <= int(raw) <= len(SCRIPT_CHOICES):
                        k = SCRIPT_CHOICES[int(raw) - 1]
                        current.symmetric_difference_update({k})
            elif choice == "2":
                defaults = {
                    "title": "Les torrents du $date",
                    "intro": "$count torrents annoncés dans le catalogue VercinGGtoriX, le $day (UTC).",
                    "item": "- [$title]($nostr) — $size — [Magnet]($magnet)",
                    "footer": "",
                }
                labels = {
                    "title": "Titre du bulletin",
                    "intro": "Introduction",
                    "item": "Présentation de chaque torrent",
                    "footer": "Pied de page",
                }
                template = dict(cfg.get("bulletin_template", {}))
                for field in defaults:
                    print("\n" + labels[field] + " — texte publié dans les clients Nostr.")
                    print("Modèle actuel :", template.get(field, defaults[field]))
                    print(
                        "Variables : $title = titre, $size = taille, $nostr = lien annonce, $magnet = lien téléchargement"
                        if field == "item"
                        else "Variables : $date = 10/12/26, $day = 2026-12-10, $count = nombre de torrents"
                    )
                    raw = input("Nouveau texte (Entrée = conserver, - = défaut) : ")
                    if raw == "-":
                        template.pop(field, None)
                    elif raw:
                        template[field] = raw
                try:
                    example = bulletin_event(
                        "2026-12-10",
                        [dict(title="Exemple", category=0, hash="a" * 40, size=1, event_id="a" * 64)],
                        template,
                    )
                    print("Exemple :", clean(example["tags"][1][1]))
                except (ValueError, KeyError):
                    print("Modèle invalide : rien enregistré.")
                    continue
                cfg["bulletin_template"] = template
                save_publication_settings(cfg)
    if section == "relays":
        try:
            configure_relay_menu(cfg)
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            print("Échec :", identity_error(exc))
        return False
    while True:
        try:
            if section == "directories":
                print(f"\n1 Médias : {cfg.get('media_directory') or 'dossier de lancement'}")
                print(f"2 Fichiers .torrent (destination personnalisée prioritaire) : {torrent_directory(cfg)}")
                print("0 Retour")
                choice = input("Choix : ").strip()
                if choice == "0":
                    return False
                if choice not in ("1", "2"):
                    continue
                raw = input("Chemin absolu ou ~/... (Entrée = conserver, - = défaut) : ").strip()
                if not raw:
                    continue
                key = "media_directory" if choice == "1" else "torrent_directory"
                if raw == "-":
                    cfg.pop(key, None)
                else:
                    path = Path(raw).expanduser()
                    if (
                        not path.is_absolute()
                        or (path.exists() and not path.is_dir())
                        or (choice == "1" and not path.is_dir())
                    ):
                        raise ValueError("Dossier invalide.")
                    cfg[key] = raw
            elif section == "qbit":
                print(f"\n1 URL WebUI : {cfg.get('qbit_url', 'http://127.0.0.1:8080')}")
                print(f"2 Utilisateur : {cfg.get('qbit_user') or '(aucun)'}")
                print(
                    f"3 Liaison depuis l'interface (téléchargement, mise en partage) : {'activée' if cfg.get('qbit_enabled') is True else 'désactivée'}\n0 Retour"
                )
                choice = input("Choix : ").strip()
                if choice == "0":
                    return False
                if choice == "1":
                    raw = input("URL WebUI HTTP(S) : ").strip()
                    if not raw:
                        continue
                    values = publication_urls(raw, ("http", "https"))
                    if len(values) != 1:
                        raise ValueError("Une seule URL attendue.")
                    cfg["qbit_url"] = values[0].rstrip("/")
                elif choice == "2":
                    cfg["qbit_user"] = input("Utilisateur (vide = aucun) : ").strip()
                elif choice == "3":
                    answer = input("Activer la liaison qBittorrent ? (o/n) [n] : ").strip().lower()
                    cfg["qbit_enabled"] = answer in ("o", "oui")
                else:
                    continue
            elif section == "trackers":
                print("\nTrackers publics par défaut :")
                trackers = cfg.get("trackers", [])
                for i, t in enumerate(trackers, 1):
                    print(i, t)
                choice = input("1 Ajouter\n2 Supprimer\n0 Retour\n\nChoix : ").strip()
                if choice == "0":
                    return False
                if choice == "1":
                    cfg["trackers"] = list(
                        dict.fromkeys(trackers + publication_urls(input("URL(s) : "), ("http", "https", "udp")))
                    )
                elif choice == "2":
                    n = input("Numéro du tracker : ").strip()
                    if not n.isdecimal() or not 1 <= int(n) <= len(trackers):
                        raise ValueError("Choix invalide.")
                    del trackers[int(n) - 1]
                    cfg["trackers"] = trackers
                else:
                    continue
            else:
                return False
            save_publication_settings(cfg)
            print("Configuration enregistrée.")
        except (ValueError, OSError) as exc:
            print("Échec :", identity_error(exc))


def configure_relay_menu(cfg: dict) -> None:
    """Command line menu of the relay lists."""
    groups = [
        ("prives", "Messagerie privée"),
        ("indexation", "Indexation des profils"),
        ("diffusion", "Diffusion publique"),
        ("recherche", "Recherche (NIP-50)"),
        ("nip46", "Signataire distant NIP-46"),
    ]
    while True:
        print("\nCONFIGURATION DES RELAIS")
        for i, (_, label) in enumerate(groups, 1):
            print(i, label)
        choice = input("0 Retour — choix : ").strip()
        if choice == "0":
            return
        if not choice.isdecimal() or not 1 <= int(choice) <= len(groups):
            print("Choix invalide.")
            continue
        group, label = groups[int(choice) - 1]
        while True:
            relays = cfg["relays"].setdefault(group, list(QR_DEFAULT_RELAYS) if group == "nip46" else [])
            print("\n" + label)
            for i, relay in enumerate(relays, 1):
                print(i, relay)
            action = input(
                "1 Ajouter\n2 Supprimer\n3 Tester un relais\n4 Tester tous\n5 Restaurer les défauts\n0 Retour\n\nChoix : "
            ).strip()
            if action == "0":
                break
            if action == "1":
                cfg["relays"][group] = list(dict.fromkeys(relays + relay_list_urls(group, input("URL : "))))
            elif action in ("2", "3"):
                idx = input("Numéro du relais (0 Retour) : ").strip()
                if idx == "0":
                    continue
                if not idx.isdecimal() or not 1 <= int(idx) <= len(relays):
                    print("Choix invalide.")
                    continue
                relay = relays[int(idx) - 1]
                if action == "2":
                    if input("Supprimer ce relais ? 1 Oui / 0 Non : ") != "1":
                        continue
                    if group == "nip46" and len(relays) == 1:
                        print("Conserver au moins un relais NIP-46.")
                        continue
                    relays.remove(relay)
                else:
                    subprocess.run(["/usr/local/bin/vcggtx", "probe", relay], timeout=30, check=False)
                    continue
            elif action == "4":
                for relay in relays:
                    subprocess.run(["/usr/local/bin/vcggtx", "probe", relay], timeout=30, check=False)
                continue
            elif action == "5":
                if input("Restaurer les valeurs par défaut ? 1 Oui / 0 Non : ") != "1":
                    continue
                cfg["relays"][group] = relay_list_default(group)
            else:
                print("Choix invalide.")
                continue
            save_publication_settings(cfg)
            print("Configuration enregistrée.")


LOGOUT_NOTICE = (
    "Déconnexion d’une identité provisoire non sauvegardée. Sans sauvegarde, sa clé est perdue : "
    "il ne sera plus possible de modifier ni de retirer les publications signées avec elle. "
    "Sauvegarder (chiffrée, NIP-49) avant de se déconnecter ?"
)


SWITCH_NOTICE = LOGOUT_NOTICE.replace(
    "Déconnexion d’une identité provisoire non sauvegardée.",
    "Changement d’identité : l’identité provisoire en cours n’est pas sauvegardée.",
).replace("avant de se déconnecter", "avant de changer")


QUIT_NOTICE = LOGOUT_NOTICE.replace(
    "Déconnexion d’une identité provisoire non sauvegardée.",
    "Fermeture : l’identité provisoire en cours n’est pas sauvegardée.",
).replace("avant de se déconnecter", "avant de quitter")


__all__ = [
    "LOGOUT_NOTICE",
    "QUIT_NOTICE",
    "SWITCH_NOTICE",
    "configure_identity_retention",
    "configure_metadata",
    "configure_publication",
    "configure_relay_menu",
    "configure_remote_login",
    "configure_user_section",
    "qr_cli",
    "remote_config_menu",
]
