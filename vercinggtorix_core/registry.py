# SPDX-License-Identifier: GPL-3.0-or-later
"""Registry of menus, keys and contextual actions: identifier, label, shortcut, and why an action is unavailable."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from .publication import qbit_enabled
from .settings import publication_enabled

MENUS: list[tuple] = [
    (
        "Fichier",
        "F",
        [
            ("file-new", "Nouveau…", "Ctrl+N", "n"),
            ("file-import", "Ouvrir…", "Ctrl+O", "o"),
            ("download", "Télécharger…", "", "t"),
            None,
            (
                "sub-identities",
                "Identités",
                "▸",
                "i",
                [
                    ("identities", "Gérer", "F8", "g"),
                    ("identity-new", "Nouvelle éphémère…", "", "n"),
                    ("identity-remote", "Signataire distant…", "", "s"),
                    ("identity-logout", "Déconnecter…", "", "d"),
                ],
            ),
            (
                "sub-connection",
                "Connexion",
                "▸",
                "c",
                [
                    ("system", "Relais", "", "r"),
                    ("relays-history", "Relancer le parcours…", "", "l"),
                    ("tor", "Tor", "", "t"),
                    ("i2p", "I2P (bientôt)", "", "i"),
                ],
            ),
            None,
            ("quit", "Quitter", "Ctrl+Q", "q"),
        ],
    ),
    (
        "Édition",
        "n",
        [
            ("details", "Fiche torrent", "Entrée", "f"),
            ("film", "Fiche média", "F3", "m"),
            ("copy", "Copier le magnet", "F2", "c"),
            None,
            ("search", "Rechercher", "Ctrl+F", "r"),
            ("reset-filters", "Réinitialiser", "", "i"),
        ],
    ),
    (
        "Affichage",
        "A",
        [
            ("refresh", "Actualiser", "F5", "a"),
            ("sort", "Trier", "F4", "t"),
            ("page-size", "Taille de page", "", "p"),
            ("theme", "Thème…", "", "h"),
        ],
    ),
    (
        "Publication",
        "P",
        [
            (
                "sub-mine",
                "Mes torrents",
                "▸",
                "m",
                [
                    ("file-drafts", "Brouillons", "", "b"),
                    ("mine", "Uploads", "", "u"),
                    ("manage", "Gérer une annonce", "", "g"),
                    ("pending", "À republier", "", "r"),
                    ("trash", "Corbeille", "", "c"),
                ],
            ),
            (
                "sub-aggregator",
                "Agrégateur",
                "▸",
                "a",
                [
                    ("bulletin", "Bulletin du jour", "F9", "b"),
                    ("bulletin-editor", "Identité éditrice", "", "i"),
                    ("bulletin-send", "Publier le bulletin…", "", "p"),
                ],
            ),
        ],
    ),
    (
        "Modération",
        "M",
        [
            ("exclude", "Exclure ce torrent…", "", "x"),
            None,
            ("quarantine", "Quarantaine", "", "q"),
            ("registry", "Registre", "", "r"),
            ("refusals", "Attaques refusées", "", "a"),
            ("oversize", "Messages trop gros", "", "m"),
        ],
    ),
    (
        "Outils",
        "O",
        [
            ("maintenance", "Base de données", "F7", "b"),
            ("health", "Santé", "", "s"),
            ("export", "Exporter…", "", "e"),
            ("settings", "Paramètres", "", "p"),
        ],
    ),
    (
        "Aide",
        "e",
        [
            ("help", "Aide", "F1", "a"),
            ("docs", "Documentation", "", "d"),
            ("shortcuts", "Raccourcis clavier", "", "r"),
            ("changelog", "Notes de version", "", "n"),
            ("licenses", "Licences", "", "l"),
            ("about", "À propos", "", "p"),
        ],
    ),
]


MENU_KEYS = {"f6": next(i for i, (t, _l, _e) in enumerate(MENUS) if t == "Publication")}


GLOBAL_KEYS = (
    ("f1", "help", "Aide"),
    ("f2", "copy", "Copier le magnet"),
    ("f3", "film", "Fiche média"),
    ("f4", "sort", "Trier"),
    ("f5", "refresh", "Actualiser"),
    ("f7", "maintenance", "Entretien"),
    ("f8", "identities", "Identités"),
    ("f9", "bulletin", "Agrégateur"),
    ("ctrl+n", "file-new", "Créer"),
    ("ctrl+o", "file-import", "Importer"),
    ("ctrl+f", "search", "Rechercher"),
)


def menu_leaves(entries: list) -> Iterator:
    """The actions of a list of entries, the ones of the submenus included (an entry with five items is a submenu)."""
    for entry in entries:
        if entry:
            if len(entry) == 5:
                yield from menu_leaves(entry[4])
            else:
                yield entry


def menu_problems(menus: list = MENUS) -> list:
    """Violations of the menu conventions kept in the interaction specification."""
    problems = []
    if len(menus) > 10:
        problems.append("plus de 10 menus")
    ids: set = set()
    title_letters: set = set()
    for title, letter, entries in menus:
        if " " in title:
            problems.append(f"{title} : le nom d'un menu tient en un mot")
        if letter.lower() not in title.lower():
            problems.append(f"{title} : la lettre {letter} n'est pas dans le titre")
        if letter.lower() in title_letters:
            problems.append(f"{title} : lettre {letter} déjà prise par un autre menu")
        title_letters.add(letter.lower())

        def check(label_of: Any, entries: list, ids: set, where: str) -> None:
            real = [e for e in entries if e]
            if len(real) < 2:
                problems.append(f"{where} : un menu de moins de 2 entrées")
            if len(real) > 25:
                problems.append(f"{where} : plus de 25 entrées")
            letters = set()
            for entry in real:
                action, label, access = entry[0], entry[1], entry[3]
                if action in ids:
                    problems.append(f"{action} : action en double")
                ids.add(action)
                if access.lower() not in label.lower():
                    problems.append(f"{action} : la lettre {access} n'est pas dans « {label} »")
                if access.lower() in letters:
                    problems.append(f"{where} : lettre {access} en double")
                letters.add(access.lower())
                if len(entry) == 5:
                    check(label_of, entry[4], ids, f"{where} > {label}")

        check(title, entries, ids, title)
    return problems


def menu_help_lines() -> list:
    """The help screen: every menu with its entries and keys, from the registry."""
    lines = [
        "NOM",
        "    vercinggtorix : catalogue local d'annonces Nostr NIP-35",
        "",
        "TOUCHES",
        "    F10        ouvre la barre de menus",
        "    F6         ouvre le menu Publication",
        "    ← →        change de menu",
        "    ↑ ↓        parcourt les entrées",
        "    Entrée     exécute l'entrée",
        "    Lettre     exécute l'entrée dont la lettre est soulignée",
        "    Échap      ferme le menu",
        "",
        "MENUS",
    ]
    for title, _letter, entries in MENUS:
        lines.append(title)
        for entry in entries:
            if entry:
                lines.append(f"    {entry[1]:<46} {entry[2]}")
                if len(entry) == 5:
                    for child in entry[4]:
                        lines.append(f"        {child[1]:<42} {child[2]}")
    return lines


CONTEXT_MENUS = {
    "result": [
        ("details", "Fiche torrent", "f"),
        ("film", "Fiche média", "m"),
        ("copy", "Copier le magnet", "c"),
        ("download", "Télécharger…", "t"),
        ("manage", "Gérer une annonce", "g"),
        ("exclude", "Exclure ce torrent…", "x"),
    ],
}


def context_problems(menus: dict = CONTEXT_MENUS, registry: list = MENUS) -> list:
    """Every action of a context menu exists in the menu bar, with the same label; letters are unique."""
    known = {e[0]: e for _t, _l, entries in registry for e in menu_leaves(entries)}
    problems = []
    for name, entries in menus.items():
        letters = set()
        for action, label, access in entries:
            if action not in known:
                problems.append(f"{name} : {action} absent des menus")
            elif known[action][1].rstrip("…") != label.rstrip("…"):
                problems.append(f"{name} : {action} porte un autre libellé que dans les menus")
            if access.lower() not in label.lower():
                problems.append(f"{name} : la lettre {access} n'est pas dans « {label} »")
            if access.lower() in letters:
                problems.append(f"{name} : lettre {access} en double")
            letters.add(access.lower())
    return problems


@dataclass(frozen=True)
class Action:
    """One action of the registry: what every interface (terminal, desktop) shows and runs for it."""

    ident: str  # stable identifier, the one the dispatcher and the tests use
    label: str  # text of the menu entry
    key: str  # shortcut shown next to the label ("" when none)
    menu: str  # title of the menu that holds it


def registry_actions(menus: list = MENUS) -> dict:
    """Every action of the menus by identifier."""
    return {
        entry[0]: Action(entry[0], entry[1], entry[2], title)
        for title, _letter, entries in menus
        for entry in menu_leaves(entries)
        if entry[2] != "▸"
    }


ACTIONS = registry_actions()

#: Actions that need the publication module (enabled by the installation).
PUBLICATION_ACTIONS = frozenset(
    {
        "file-new",
        "file-import",
        "file-drafts",
        "mine",
        "pending",
        "identities",
        "identity-new",
        "identity-remote",
        "identity-logout",
    }
)


def action_unavailable(ident: str) -> str:
    """Why an action cannot run now, as a sentence to show; empty when it can. Nothing is greyed out: the caller shows it."""
    if ident in PUBLICATION_ACTIONS and not publication_enabled():
        return "Module de publication non activé : ./vercinggtorix.sh config publish."
    if ident == "download" and not qbit_enabled():
        return "Module qBittorrent désactivé : ./vercinggtorix.sh config (rubrique Liaison qBittorrent)."
    return ""


__all__ = [
    "ACTIONS",
    "CONTEXT_MENUS",
    "GLOBAL_KEYS",
    "MENUS",
    "MENU_KEYS",
    "PUBLICATION_ACTIONS",
    "Action",
    "action_unavailable",
    "context_problems",
    "menu_help_lines",
    "menu_leaves",
    "menu_problems",
    "registry_actions",
]
