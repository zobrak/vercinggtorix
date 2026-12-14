# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared constants and settings of the interface (paths, limits, labels). Read as config.NAME at call time, so that a test or an installer can replace a value."""

from pathlib import Path

VERSION = "dev"  # replaced at installation by the content of VERSION.md


CONFIG = "/etc/vercinggtorix/config.yaml"


PAGE_SIZE = 100  # maximum accepted by the service


MAX_DISPLAY = 1000  # bounded rendering even when Tous is selected


TIMEOUT = 15  # seconds


LATIN_ONLY = {"latin": "1"}


FAMILIES = {
    1000: (
        "Consoles",
        {
            1010: "NDS",
            1020: "PSP",
            1030: "Wii",
            1040: "Xbox",
            1050: "Xbox360",
            1060: "Wiiware",
            1070: "Xbox360-DLC",
            1080: "PS3",
            1090: "Autre",
            1110: "3DS",
            1120: "PSVita",
            1130: "WiiU",
            1140: "XboxOne",
            1180: "PS4",
        },
    ),
    2000: (
        "Films",
        {
            2010: "Étranger",
            2020: "Autre",
            2030: "SD",
            2040: "HD",
            2045: "UHD",
            2050: "3D",
            2060: "BluRay",
            2070: "DVD",
            2080: "WEB-DL",
        },
    ),
    3000: (
        "Audio",
        {3010: "MP3", 3020: "Vidéo", 3030: "Livre audio", 3040: "Lossless", 3050: "Autre", 3060: "Étranger"},
    ),
    4000: (
        "Logiciels",
        {
            4010: "Applications hors ISO",
            4020: "ISO",
            4030: "Mac",
            4040: "Mobile",
            4050: "Jeux",
            4060: "iOS",
            4070: "Android",
        },
    ),
    5000: (
        "Séries",
        {
            5010: "WEB-DL",
            5020: "Étranger",
            5030: "SD",
            5040: "HD",
            5045: "UHD",
            5050: "Autre",
            5060: "Sport",
            5070: "Anime",
            5080: "Documentaire",
        },
    ),
    6000: (
        "Adulte",
        {
            6010: "DVD",
            6020: "WMV",
            6030: "XviD",
            6040: "x264",
            6045: "UHD",
            6050: "Pack",
            6060: "Images",
            6070: "Autre",
        },
    ),
    7000: (
        "Livres",
        {7010: "Magazines", 7020: "Ebook", 7030: "BD", 7040: "Technique", 7050: "Autre", 7060: "Étranger"},
    ),
    8000: ("Autre", {8010: "Divers", 8020: "Hashed"}),
}


SORTS = [
    ("Date publication", "last_publication", True),
    ("Date indexation", "first_seen_at", True),
    ("Taille", "size", True),
    ("Nom", "name", False),
    ("Première publication", "first_publication", True),
    ("Date mise à jour", "updated_at", True),
    ("Pertinence", None, False),
]


FIELDS = ("family", "subcategory", "year", "language", "source", "video", "audio", "format")


LABELS = ("Catégorie", "Sous-catégorie", "Année", "Langue", "Source", "Codage vidéo", "Codage audio", "Format")


UNKNOWN = "---"


def configured_database(key: str, default: str) -> str:
    """Path given under ``database:`` in config.yaml (``path`` for the catalogue, ``security_path`` for the security
    database), as vcggtx reads it; ``default`` when the file or the key is absent or unreadable."""
    try:
        lines = Path(CONFIG).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return default
    inside = False
    for line in lines:
        if line and not line[0].isspace():
            inside = line.split("#", 1)[0].strip() == "database:"
            continue
        name, _, value = line.split("#", 1)[0].strip().partition(":")
        if inside and name == key and value.strip():
            return value.strip().strip("\"'")
    return default


DATA_DIR = "/var/lib/vercinggtorix"


FACET_DB = configured_database("path", DATA_DIR + "/vercinggtorix.db")


SECURITY_DB = configured_database("security_path", "")  # empty: security.sqlite3 beside the catalogue


DESCRIPTION_LIMIT = 262144


DESCRIPTION_TAGS = frozenset(
    (
        "a",
        "b",
        "blockquote",
        "br",
        "center",
        "code",
        "del",
        "div",
        "em",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "hr",
        "i",
        "img",
        "li",
        "ol",
        "p",
        "pre",
        "s",
        "span",
        "strike",
        "strong",
        "sub",
        "sup",
        "table",
        "tbody",
        "td",
        "th",
        "thead",
        "tr",
        "u",
        "ul",
    )
)


EVENT_LIMIT = 16 << 20


ADMIN_PATH = "/usr/local/bin/vercinggtorix"


UI_USER_FILE = "/etc/vercinggtorix/ui-user"


ADMIN_MAINTENANCE = ("backup", "compact", "repair", "facets", "sanitize", "clear-exclusions", "reset", "history")


ADMIN_OPERATIONS = ADMIN_MAINTENANCE + (
    "moderate",
    "lift",
    "reintegrate",
    "unlearn",
    "derogation",
    "alphabets",
    "relays",
    "settings",
)


ADMIN_DENIED = (
    "Opération root non autorisée ou autorisation sudo expirée. Quitter, lancer « sudo -v », "
    "puis relancer l'interface ; ou autoriser ces opérations sans mot de passe avec "
    "« ./vercinggtorix.sh config » (rubrique 9)."
)


UI_PREFS = Path.home() / ".config" / "vercinggtorix" / "interface.json"


DEFAULT_THEME = "catppuccin-mocha"


SETTINGS_ROOT = ("tor", "api", "schedule", "keep", "retention", "rejects")


MAINT_CONF = "/etc/vercinggtorix/maintenance.conf"


DOC_INSTALLED = Path("/usr/local/share/doc/vercinggtorix")


DOC_LIMIT = 2 << 20


INFOHASH_RE = r"[a-f0-9]{40}"


RELAY_STATE_DIR = Path(DATA_DIR)

# Flags written by the installation: publication enabled, signature validated.
PUBLICATION_ENABLED = Path("/etc/vercinggtorix/publication-enabled")
SIGNING_READY = Path("/etc/vercinggtorix/publication-signing-ready")

# Folder of the program (sources); the display layer replaces it with its own folder.
SOURCE_DIR = Path(__file__).resolve().parent.parent


__all__ = [
    "ADMIN_DENIED",
    "ADMIN_MAINTENANCE",
    "ADMIN_OPERATIONS",
    "ADMIN_PATH",
    "CONFIG",
    "DEFAULT_THEME",
    "DESCRIPTION_LIMIT",
    "DESCRIPTION_TAGS",
    "DOC_INSTALLED",
    "DOC_LIMIT",
    "EVENT_LIMIT",
    "DATA_DIR",
    "FACET_DB",
    "SECURITY_DB",
    "configured_database",
    "FAMILIES",
    "FIELDS",
    "INFOHASH_RE",
    "LABELS",
    "LATIN_ONLY",
    "MAINT_CONF",
    "MAX_DISPLAY",
    "PAGE_SIZE",
    "RELAY_STATE_DIR",
    "SETTINGS_ROOT",
    "SORTS",
    "TIMEOUT",
    "UI_PREFS",
    "UI_USER_FILE",
    "UNKNOWN",
    "VERSION",
]
