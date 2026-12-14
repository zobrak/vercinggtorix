"""Standard output events of VercinGGtoriX: one stable documented code per event, readable by a machine.

Every program output (script, ``vcggtx`` commands, journals) is a list of events ``(code, fields)``. The catalogue
below is the single source: ``docs/EVENTS.md`` is generated from it (``python3 vercinggtorix_core/events.py doc``)
and a test fails when a source emits a code that is not in it, or when the document differs from it.

Three renderings of the same events:

* ``table`` (default, human): consecutive events of one code form an aligned table, header = field names;
* ``kv``   (machine): one line per event, ``CODE champ=valeur ...`` (a value holding a space, a quote or ``=``
  is written as a JSON string);
* ``json`` (machine): one JSON object per line, ``{"code": ..., "champ": ...}``.

Events of level ``err`` go to the error stream, everything else to the standard output. No free sentence.

This module uses only the standard library and no sibling module: the install script runs it with ``python3 -I``
(``events.py render [--mode table|kv|json]`` reads events from the standard input, one per line, tab separated:
``CODE<TAB>champ=valeur<TAB>...``).
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterable, Mapping
from typing import IO

# Process exit statuses, documented in docs/EVENTS.md.
EXIT_OK = 0  # command done, nothing to report
EXIT_FAILED = 1  # a check, a test or an operation failed (verdict ÉCHEC, relay unreachable, ...)
EXIT_USAGE = 2  # unknown command, missing or invalid argument
EXIT_PREREQUISITE = 3  # missing right (root), software not installed, service absent
EXIT_REFUSED = 4  # operation refused by a safety rule (Tor unavailable, identity refused, ...)
EXIT_CODES: dict[int, str] = {
    EXIT_OK: "terminé",
    EXIT_FAILED: "échec du contrôle ou de l'opération",
    EXIT_USAGE: "commande ou argument invalide",
    EXIT_PREREQUISITE: "droit ou installation manquant",
    EXIT_REFUSED: "refusé par une règle de sécurité",
}

# CSV exports (data files, not events): command -> header row, written first and documented in docs/EVENTS.md.
CSV_EXPORTS: dict[str, tuple[str, ...]] = {
    "rejects --csv": ("date", "evenement", "auteur", "indices"),
}

# States shared by the checks. One or two words, never a sentence.
STATES = ("OK", "ALERTE", "ECHEC", "INFO")

# code -> (level, meaning, fields). level: info (stdout), err or prog (error stream: errors, progress).
CATALOGUE: dict[str, tuple[str, str, tuple[str, ...]]] = {
    # --- santé (health) ---
    "SANTE.CTRL": ("info", "un contrôle de santé", ("etat", "controle", "valeur", "limite")),
    "SANTE.VERDICT": (
        "info",
        "verdict de santé : OK, ALERTE ou ECHEC, date du relevé",
        ("etat", "echecs", "alertes", "releve"),
    ),
    "SANTE.AUCUN": ("info", "aucun contrôle de santé enregistré", ()),
    # --- opérations du script (build, install, config, schedule, uninstall, db backup/maintain, selftest) ---
    "OP.ETAPE": (
        "info",
        "une étape d'opération (état : OK, ECHEC, IGNORE, ABANDON)",
        ("operation", "etape", "etat", "detail"),
    ),
    "OP.PLAN": ("info", "une action prévue, montrée avant la confirmation", ("operation", "action", "cible")),
    "OP.BILAN": ("info", "fin d'une opération (état : OK, ECHEC, ABANDON)", ("operation", "etat", "detail")),
    # --- sondes et tests du service (vcggtx probe, selftest, audit) ---
    "SONDE.RELAIS": (
        "info",
        "mesure d'un relais : NIP-11, connexion, volume de torrents, échantillon",
        (
            "relais",
            "nip11",
            "cause_nip11",
            "nom",
            "logiciel",
            "version",
            "nips",
            "max_limit",
            "auth",
            "paiement",
            "ecritures_restreintes",
            "conditions",
            "connexion",
            "ms",
            "cause",
            "annonces",
            "echantillon",
            "demandes",
            "cause_echantillon",
            "plus_recent",
            "plus_ancien",
            "editeurs",
        ),
    ),
    "SELFTEST.CAS": (
        "info",
        "un cas de l'autotest (verdict : CONFORME ou ÉCART)",
        ("n", "cas", "attendu", "obtenu", "verdict", "motif_attendu", "nom_attendu", "nom_obtenu"),
    ),
    "SELFTEST.ISSUE": ("info", "nombre de cas par issue obtenue", ("issue", "cas", "conformes")),
    "SELFTEST.BILAN": ("info", "bilan de l'autotest", ("executes", "sautes", "conformes", "ecarts")),
    "AUDIT.RESUME": ("info", "audit en lecture seule : annonces et noms relus", ("base", "annonces", "noms")),
    "AUDIT.MOTIF": ("info", "entrées que les règles actuelles refusent, par motif", ("nombre", "motif", "exemples")),
    "AUDIT.BILAN": ("info", "bilan de l'audit", ("refuses", "melanges")),
    # --- état général (status) ---
    "ETAT.SERVICE": ("info", "état du service et adresse d'écoute", ("etat", "ecoute")),
    "ETAT.CATALOGUE": ("info", "nombre de torrents indexés", ("torrents",)),
    "ETAT.ENTRETIEN": (
        "info",
        "entretien automatique : état, fréquence, prochain passage, dernière sauvegarde",
        ("etat", "frequence", "prochain", "sauvegarde"),
    ),
    # --- filtre de sécurité ---
    "FILTRE.SEUIL": (
        "info",
        "un seuil statistique mesuré sur le catalogue",
        ("metrique", "seuil", "au_dessus", "echantillon", "requis", "medcouple", "mesure_le"),
    ),
    "FILTRE.QUARANTAINE": (
        "info",
        "annonces en quarantaine sur le total (pour mille ; visée 1)",
        ("retenus", "total", "pour_mille", "visee"),
    ),
    "FILTRE.BAYES": (
        "info",
        "état du filtre bayésien et décisions apprises",
        ("etat", "reintegres", "rejets", "compares", "necessaires", "accord", "manque"),
    ),
    "FILTRE.INSUFFISANT": ("info", "mesure impossible : pas assez d'annonces", ("mesure", "annonces", "requis")),
    "FILTRE.RECALCUL": ("info", "seuils recalculés sur le catalogue", ("seuils", "annonces")),
    "SECURITE.BILAN": (
        "info",
        "bilan du contrôle de sécurité du catalogue",
        ("catalogue", "controles", "conformes", "suspects", "non_controles", "file", "complet"),
    ),
    "SECURITE.MOTIF": ("info", "annonces suspectes par motif", ("motif", "nombre")),
    "SECURITE.SERVICE": ("info", "service et API lors du bilan", ("service", "api")),
    "FILTRE.REJET": (
        "info",
        "un rejet automatique (événement, auteur, règles de rejet du passage)",
        ("date", "evenement", "auteur", "indices"),
    ),
    "FILTRE.REJETS": (
        "info",
        "nombre de rejets automatiques et de lignes affichées (le reste : rejects --csv)",
        ("total", "affiches"),
    ),
    "FILTRE.GROS": ("info", "lignes du journal des messages de plus de 1 Mio", ("lignes",)),
    "MESSAGES.TROPGROS": ("info", "messages de plus de 1 Mio abandonnés, par relais", ("relais", "nombre")),
    # --- relais configurés ---
    "RELAIS.VIA": ("info", "chemin de connexion des relais : Tor ou connexion directe", ("via",)),
    "RELAIS.ETAT": (
        "info",
        "un relais du catalogue : état, volume, dernière réussite, panne",
        ("relais", "etat", "annonces", "reussie", "panne", "essais", "cause"),
    ),
    "RELAIS.ERREUR": ("info", "texte brut de la dernière erreur d'un relais", ("relais", "texte")),
    "RELAIS.LISTE": (
        "info",
        "un relais d'une liste de l'interface (origine : réglée ou défaut)",
        ("liste", "origine", "relais"),
    ),
    # --- découverte de relais (discover) ---
    "DECOUV.RESUME": (
        "info",
        "état de la découverte NIP-66",
        ("etat", "derniere_passe", "prochaine_passe", "moniteurs", "candidats", "testes", "nouveaux"),
    ),
    "DECOUV.ERREUR": ("info", "dernière erreur de la découverte", ("cause",)),
    "DECOUV.MONITEUR": (
        "info",
        "un moniteur NIP-66 lu",
        ("moniteur", "rapports", "frais", "inconnus", "relais_10002", "frequence_s"),
    ),
    "DECOUV.SOURCE": ("info", "un relais source de rapports", ("source", "rapports")),
    "DECOUV.BASE": (
        "info",
        "décompte de la base de découverte (type : relais, moniteurs, reprises)",
        ("type", "etat", "nombre"),
    ),
    "DECOUV.SUIVI": ("info", "un relais suivi par l'indexeur", ("relais", "torrents", "connexion", "parcours")),
    "DECOUV.PROPOSITION": ("info", "un relais proposé pour une liste", ("relais", "liste", "motif", "annonces")),
    "DECOUV.PASSE": ("info", "une passe de découverte passée", ("date", "mesures")),
    "DECOUV.RELAIS": (
        "info",
        "un relais testé (état : OK, sans NIP-35, auth, paiement, délai, HTTP, TLS, injoignable, refusé, échec)",
        ("relais", "etat", "logiciel", "annonces"),
    ),
    "DECOUV.TOTAL": ("info", "nombre de relais testés dans un état", ("etat", "nombre")),
    "DECOUV.PROGRES": ("prog", "avancement du test d'un relais (flux d'erreur)", ("etape", "total", "relais")),
    "DECOUV.REPLI": ("info", "aucun rapport des clés réglées : repli sur le moniteur par défaut", ("moniteur",)),
    "DECOUV.ESPACEMENT": ("info", "espacement médian des passes annoncé par les moniteurs", ("mediane_s",)),
    "DECOUV.RAPPORTS": (
        "info",
        "rapports lus (n_<réseau> : requêtes filtrées par réseau)",
        ("total", "sans_filtre", "n_tor", "n_i2p", "ecartes_age", "sources_muettes"),
    ),
    "DECOUV.ADRESSES": (
        "info",
        "adresses de relais trouvées, connues, retenues, testées",
        ("trouvees", "connues", "retenues", "testees"),
    ),
    "DECOUV.NOTICE": ("info", "messages NOTICE reçus d'un relais pendant le test", ("relais", "nombre", "dernier")),
    "DECOUV.VERDICT": (
        "info",
        "verdict du contrôle de découverte : OK ou ECHEC",
        ("etat", "rapports", "testes", "nip35"),
    ),
    # --- erreurs (flux d'erreur) ---
    "ERR.USAGE": ("err", "commande ou argument invalide", ("commande", "attendu")),
    "ERR.PREREQUIS": ("err", "droit, installation ou service manquant", ("manque",)),
    "ERR.REFUS": ("err", "opération refusée par une règle de sécurité", ("regle",)),
    "ERR.ALERTE": ("err", "avertissement non bloquant", ("operation", "detail")),
    "ERR.ECHEC": ("err", "opération échouée", ("operation", "cause")),
}


def is_documented(code: str) -> bool:
    """True when ``code`` is in the catalogue."""
    return code in CATALOGUE


def check_event(code: str, fields: Mapping[str, object]) -> None:
    """Raise ValueError when the code is unknown or a field is not declared for it."""
    if code not in CATALOGUE:
        raise ValueError(f"code d'événement non documenté : {code}")
    unknown = [k for k in fields if k not in CATALOGUE[code][2]]
    if unknown:
        raise ValueError(f"{code} : champs non documentés {unknown}")


GREEN, YELLOW, RED = "32", "33", "31"
# state word -> colour (table rendering only, on a terminal; NO_COLOR disables it)
STATE_COLOURS = {
    "OK": GREEN,
    "ACTIF": GREEN,
    "active": GREEN,
    "connecté": GREEN,
    "IGNORE": YELLOW,
    "ABANDON": YELLOW,
    "INACTIF": YELLOW,
    "JAMAIS": YELLOW,
    "CONSERVE": YELLOW,
    "connexion": YELLOW,
    "sans NIP-35": YELLOW,
    "auth": YELLOW,
    "paiement": YELLOW,
    "ECHEC": RED,
    "ERREUR": RED,
    "ALERTE": RED,
    "déconnecté": RED,
    "failed": RED,
    "inactive": RED,
    "injoignable": RED,
    "échec": RED,
    "délai": RED,
    "TLS": RED,
    "HTTP": RED,
    "refusé": RED,
}


def colour_enabled(stream: IO[str]) -> bool:
    """Colours only on a terminal, never when NO_COLOR is set to a non-empty value (no-color.org) or TERM is dumb."""
    return (
        bool(getattr(stream, "isatty", lambda: False)())
        and not os.environ.get("NO_COLOR")
        and os.environ.get("TERM") != "dumb"
    )


def paint(text: str, state: str | None = None) -> str:
    """``text`` coloured by the state word ``state`` (the text itself when the word has no colour)."""
    code = STATE_COLOURS.get(state if state is not None else text.strip())
    return f"\033[{code}m{text}\033[0m" if code else text


def _cell(value: object) -> str:
    return "" if value is None else str(value)


def _kv_value(value: object) -> str:
    text = _cell(value)
    if text == "" or any(c in text for c in ' \t"=\\\n'):
        return json.dumps(text, ensure_ascii=False)
    return text


def render_kv(code: str, fields: Mapping[str, object]) -> str:
    """One ``CODE champ=valeur`` line."""
    return " ".join([code, *(f"{k}={_kv_value(v)}" for k, v in fields.items())])


def render_json(code: str, fields: Mapping[str, object]) -> str:
    """One JSON object line."""
    return json.dumps({"code": code, **{k: v for k, v in fields.items()}}, ensure_ascii=False)


NO_VALUE_WORDS = ("non mesurable", "inconnu", "jamais")  # placeholders allowed in a numeric column


def _is_numeric_column(values: list[str]) -> bool:
    """True when the column holds numbers (placeholders and empty cells allowed, at least one number)."""
    filled = [v for v in values if v != ""]
    numbers = [v for v in filled if v.replace(".", "", 1).isdigit()]
    return bool(numbers) and all(v in numbers or v in NO_VALUE_WORDS for v in filled)


def render_table(events: list[tuple[str, Mapping[str, object]]], indent: str = "", color: bool = False) -> list[str]:
    """Aligned tables: consecutive events of one code share a header (the code, then the field names).

    Values are never cut; numbers are right-aligned (header included); with ``color`` the cells of the
    ``etat`` column are coloured after padding.
    """
    lines: list[str] = []
    index = 0
    while index < len(events):
        code = events[index][0]
        group = [events[index]]
        while index + len(group) < len(events) and events[index + len(group)][0] == code:
            group.append(events[index + len(group)])
        index += len(group)
        headers = list(CATALOGUE[code][2]) or ["-"]
        shown = [h for h in headers if any(_cell(f.get(h)) != "" for _, f in group)] or headers[:1]
        rows = [[code, *(_cell(f.get(h)) for h in shown)] for _, f in group]
        table = [["CODE", *(h.upper() for h in shown)], *rows]
        widths = [max(len(r[i]) for r in table) for i in range(len(table[0]))]
        numeric = [_is_numeric_column([r[i] for r in rows]) for i in range(len(table[0]))]
        state_column = shown.index("etat") + 1 if "etat" in shown else -1
        for number, row in enumerate(table):
            cells = []
            for i, text in enumerate(row):
                cell = text.rjust(widths[i]) if numeric[i] else text.ljust(widths[i])
                if color and number and i == state_column:
                    cell = paint(text) + " " * (widths[i] - len(text))
                cells.append(cell)
            lines.append((indent + "  ".join(cells)).rstrip())
    return lines


def emit(
    events: Iterable[tuple[str, Mapping[str, object]]],
    mode: str = "table",
    out: IO[str] | None = None,
    err: IO[str] | None = None,
) -> None:
    """Write the events: ``err`` level to the error stream, the rest to ``out`` in the chosen mode."""
    out = out or sys.stdout
    err = err or sys.stderr
    shown: list[tuple[str, Mapping[str, object]]] = []
    for code, fields in events:
        check_event(code, fields)
        if CATALOGUE[code][0] in ("err", "prog"):
            err.write((render_json if mode == "json" else render_kv)(code, fields) + "\n")
        elif mode == "table":
            shown.append((code, fields))
        else:
            out.write((render_json if mode == "json" else render_kv)(code, fields) + "\n")
    if shown:
        out.write("\n".join(render_table(shown, color=colour_enabled(out))) + "\n")


def parse_line(line: str) -> tuple[str, dict[str, str]]:
    """Parse ``CODE<TAB>champ=valeur<TAB>...`` (values on one line; tab and newline cannot occur in them)."""
    parts = line.rstrip("\n").split("\t")
    fields: dict[str, str] = {}
    for part in parts[1:]:
        key, _, value = part.partition("=")
        fields[key] = value
    return parts[0], fields


def documentation() -> str:
    """The catalogue as the Markdown of ``docs/EVENTS.md`` (generated, never edited by hand)."""
    lines = [
        "# Événements de sortie",
        "",
        "Fichier généré par `python3 vercinggtorix_core/events.py doc` : ne pas modifier à la main.",
        "",
        "Chaque sortie du programme est une suite d'événements portant un code stable. Rendus :",
        "`--sortie table` (défaut, tableaux alignés), `--sortie kv` (une ligne `CODE champ=valeur` par événement),",
        "`--sortie json` (un objet JSON par ligne). Les événements `ERR.*` et ceux d'avancement vont sur le flux d'erreur.",
        "",
        "## Codes",
        "",
        "| Code | Flux | Sens | Champs |",
        "|---|---|---|---|",
    ]
    for code, (level, meaning, fields) in CATALOGUE.items():
        lines.append(
            f"| `{code}` | {'erreur' if level in ('err', 'prog') else 'sortie'} | {meaning} | {', '.join(fields) or '-'} |"
        )
    lines += [
        "",
        "## Invites et menus",
        "",
        "Les questions du script (`install`, `config`, `schedule`, `uninstall`, menu `relays`) sont des invites, pas des événements : `Libellé [défaut] : `, Entrée garde le défaut.",
        "Les entrées de menu s'écrivent `N - Libellé : état`. Tout ce que le script annonce avant une confirmation (`OP.PLAN`), pendant (`OP.ETAPE`) et après (`OP.BILAN`) est un événement.",
        "Le champ `detail` des événements `ERR.*` et `OP.*` porte une courte description humaine ; les autres champs sont des valeurs.",
        "",
        "## Exports CSV",
        "",
        "Fichiers de données (pas des événements) : première ligne = en-têtes, séparateur virgule, guillemets si besoin.",
        "",
        "| Commande | En-têtes |",
        "|---|---|",
    ]
    lines += [f"| `{command}` | {', '.join(header)} |" for command, header in CSV_EXPORTS.items()]
    lines += [
        "",
        "## États",
        "",
        "États des contrôles : " + ", ".join(f"`{s}`" for s in STATES) + ".",
        "",
        "## Codes de retour",
        "",
        "| Code | Sens |",
        "|---|---|",
    ]
    lines += [f"| {n} | {t} |" for n, t in EXIT_CODES.items()]
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    """``doc`` prints the documentation; ``render [--mode M]`` renders tab-separated events from stdin."""
    if argv[:1] == ["doc"]:
        sys.stdout.write(documentation())
        return EXIT_OK
    if argv[:1] == ["render"]:
        mode = argv[argv.index("--mode") + 1] if "--mode" in argv else "table"
        if mode not in ("table", "kv", "json"):
            sys.stderr.write(render_kv("ERR.USAGE", {"commande": "--sortie", "attendu": "table|kv|json"}) + "\n")
            return EXIT_USAGE
        try:
            emit((parse_line(line) for line in sys.stdin if line.strip()), mode)
        except ValueError as problem:
            sys.stderr.write(render_kv("ERR.ECHEC", {"operation": "rendu", "cause": str(problem)}) + "\n")
            return EXIT_FAILED
        return EXIT_OK
    sys.stderr.write(render_kv("ERR.USAGE", {"commande": "events.py", "attendu": "doc|render"}) + "\n")
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
