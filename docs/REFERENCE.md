# Référence

Faits vérifiables, sans tutoriel ni justification. Pages associées : [TUTORIEL](TUTORIEL.md), [GUIDES](GUIDES.md), [EXPLICATION](EXPLICATION.md), [EVENTS](EVENTS.md), `vercinggtorix(1)`, `vercinggtorix.sh(8)`.

## Plateforme

| Élément | Valeur |
|---|---|
| Cible | Debian GNU/Linux 13 (trixie), systemd, amd64 |
| Autres architectures | Compilation et validation sur la cible requises |
| Licence | GPL-3.0-or-later ; Lighthouse : MIT |

## Dépendances

### Paquet précompilé

| Dépendance | Usage |
|---|---|
| Bash, GNU coreutils, tar, gzip | Extraction, installateur |
| systemd, util-linux, passwd | Service, compte dédié, `runuser` |
| `python3`, `python3-venv` | Interface, configuration, scripts |
| Accès à pypi.org (installation) | Bibliothèques de l'interface |
| `ca-certificates` | Validation TLS (WSS, HTTPS) |
| Connexion aux relais Nostr | Directe ou par proxy SOCKS5 Tor |

Bibliothèques Python : Textual, nh3, html2text, qrcode, websocket-client et leurs dépendances. Environnement : `/usr/local/lib/vercinggtorix/venv`. Installation : `pip --require-hashes --only-binary :all:` depuis `requirements.txt` (empreintes couvertes par `SHA256SUMS`). `requirements.in` : bibliothèques demandées ; `requirements.txt` : résolution complète produite par `pip-compile --generate-hashes`.

Vérification : `/usr/local/lib/vercinggtorix/venv/bin/python3 -I -c "import textual; print(textual.__version__)"`.

### Facultatives

| Dépendance | Fonction |
|---|---|
| `nak` v0.22.3 ou fournisseur compatible | Clés et signatures Nostr |
| `libsodium23` | Chiffrement NIP-49 |
| `curl` | Téléchargement de nak, diagnostic API |
| Tor ou proxy SOCKS5 Tor | Routage Nostr |
| qBittorrent, qBittorrent-nox | Recherche intégrée, ajout, mise en partage |
| `ffmpeg` (`ffprobe`) | Métadonnées techniques |

Installation automatique de nak : Linux amd64 seulement (binaire `nak-nodb` v0.22.3, empreinte attendue).

### Compilation

```bash
apt install git golang-go gcc libc6-dev python3 ca-certificates
```

Lighthouse déclare Go 1.23 et une toolchain 1.24.1. CGO et SQLite/FTS5 : GCC et en-têtes libc requis. Compilation : utilisateur normal.

## Commandes du script

`./vercinggtorix.sh [--sortie MODE] [-y] COMMANDE [SOUS-COMMANDE]`. Sans argument : aide courte (commandes du premier niveau). `--help` : aide complète. `COMMANDE --help` : détail d'une commande. `--version` : version. `-y`, `--yes` : chaque question reçoit sa valeur par défaut (les actions destructives ont « non » par défaut et restent refusées). Commande inconnue : code 2, suggestion de la commande la plus proche sur stderr. Couleurs : terminal seulement ; `NO_COLOR` non vide ou `TERM=dumb` les désactive ; aucune couleur en `kv` ni en `json`.

| Groupe | Commandes | Droits |
|---|---|---|
| Installation | `build` | utilisateur |
| Installation | `install`, `uninstall` | root |
| Réglages | `config` (menu), `config publish`, `config packages` | root ; `config publish` : utilisateur |
| Relais | `relays` (menu), `relays check [N]` | root |
| Base | `db backup`, `db maintain`, `db fences`, `db audit`, `db rejects [--csv]`, `db fresh` | root |
| Sécurité | `security status`, `security maintain`, `security selftest` | root ; `selftest` : sans droit particulier |
| Suivi | `status`, `health`, `health schedule`, `schedule` | root |
| Complétion | `completion` (script bash : `source <(./vercinggtorix.sh completion)`) | utilisateur |

Anciens noms acceptés sans figurer dans l'aide : `configure`, `publish`, `backup`, `maintain`, `fences`, `audit`, `rejects`, `selftest`, `security-status`, `security-maintain`, `health-schedule`, `discover-check`, `packages`. Noms internes inchangés : `auto`, `health-auto` (minuteries), `relays-do`, `settings-do` (interface).

### Codes de retour

| Code | Sens | Événement |
|---|---|---|
| 0 | Terminé | |
| 1 | Échec du contrôle ou de l'opération | `ERR.ECHEC` |
| 2 | Commande ou argument invalide | `ERR.USAGE` |
| 3 | Droit, installation ou service manquant | `ERR.PREREQUIS` |
| 4 | Refusé par une règle de sécurité | `ERR.REFUS` |

`security selftest` : code non nul au moindre échec. Lancé depuis les sources ou depuis le paquet Linux extrait : le moteur (`vcggtx selftest`), puis l'interface (`test_description.py --strict`) copiée avec `vcgtest.py` et les paquets `vercinggtorix_*` dans un dossier temporaire, exécutée en Python isolé (`-I -B`). Règle du banc : les préférences forment une étape distincte, après N3 ; un témoin de sécurité vérifie N0 à N3 et est jugé avec les alphabets de sa propre prose sélectionnés, pour atteindre le mécanisme qu'il éprouve (`ownAlphabets`, `TextAlphabets`). Les témoins d'alphabet (attendu « écarté (alphabet) », y compris A02 et A03, sélection prévue comme le cyrillique) gardent leur sélection. Ni les attendus, ni la chaîne, ni les autres contrôles ne changent.

### Sorties

Chaque rapport (`health`, `status`, `relays`, `relays check`, `rejects`, `security status`, `db fences`) est une suite d'événements à code stable. Catalogue complet : [EVENTS](EVENTS.md), généré par `python3 vercinggtorix_core/events.py doc`.

| Rendu | Option | Forme |
|---|---|---|
| Tableaux alignés | `--sortie table` (défaut) | colonnes |
| Clé-valeur | `--sortie kv` | `CODE champ=valeur` par ligne |
| JSON | `--sortie json` | un objet par ligne |

Les événements `ERR.*` et l'avancement vont sur le flux d'erreur. Dialogues interactifs (`install`, `config`, `schedule`, `uninstall`) : questions-réponses. `rejects --csv` : CSV.

## Interface

Lancement : `vercinggtorix` (jamais en root : lancée par root, bascule vers l'utilisateur de l'interface). Options : voir `vercinggtorix(1)`.

### Menus

<!-- menus:begin -->
| Menu | Entrée | Raccourci |
|---|---|---|
| Fichier | Nouveau… | Ctrl+N |
| Fichier | Ouvrir… | Ctrl+O |
| Fichier | Télécharger… |  |
| Fichier | Identités > Gérer | F8 |
| Fichier | Identités > Nouvelle éphémère… |  |
| Fichier | Identités > Signataire distant… |  |
| Fichier | Identités > Déconnecter… |  |
| Fichier | Connexion > Relais |  |
| Fichier | Connexion > Relancer le parcours… |  |
| Fichier | Connexion > Tor |  |
| Fichier | Connexion > I2P (bientôt) |  |
| Fichier | Quitter | Ctrl+Q |
| Édition | Fiche torrent | Entrée |
| Édition | Fiche média | F3 |
| Édition | Copier le magnet | F2 |
| Édition | Rechercher | Ctrl+F |
| Édition | Réinitialiser |  |
| Affichage | Actualiser | F5 |
| Affichage | Trier | F4 |
| Affichage | Taille de page |  |
| Affichage | Thème… |  |
| Publication | Mes torrents > Brouillons |  |
| Publication | Mes torrents > Uploads |  |
| Publication | Mes torrents > Gérer une annonce |  |
| Publication | Mes torrents > À republier |  |
| Publication | Mes torrents > Corbeille |  |
| Publication | Agrégateur > Bulletin du jour | F9 |
| Publication | Agrégateur > Identité éditrice |  |
| Publication | Agrégateur > Publier le bulletin… |  |
| Modération | Exclure ce torrent… |  |
| Modération | Quarantaine |  |
| Modération | Registre |  |
| Modération | Attaques refusées |  |
| Modération | Messages trop gros |  |
| Outils | Base de données | F7 |
| Outils | Santé |  |
| Outils | Exporter… |  |
| Outils | Paramètres |  |
| Aide | Aide | F1 |
| Aide | Documentation |  |
| Aide | Raccourcis clavier |  |
| Aide | Notes de version |  |
| Aide | Licences |  |
| Aide | À propos |  |
<!-- menus:end -->

### Touches

| Touche | Fonction |
|---|---|
| F1 | Aide : menus et touches |
| F2 | Copier le magnet (les magnets cochés, un par ligne) |
| F3 | Copier le lien de la fiche média |
| F4 | Changer le critère de tri |
| F5 | Actualiser |
| F6 | Menu Publication |
| F7 | Base de données (menu Outils) |
| F8 | Gérer les identités |
| F9 | Bulletin du jour |
| F10 | Barre de menus |
| Ctrl+F | Rechercher |
| Ctrl+N | Nouveau (créer un torrent) |
| Ctrl+O | Ouvrir (importer un .torrent) |
| Ctrl+Q | Quitter |
| Entrée, clic | Ouvrir la fiche du torrent |
| Tab, flèches | Navigation |
| Espace | Cocher la ligne |
| Ctrl+A | Tout cocher |
| Ctrl+U | Décocher (catalogue) |
| Échap | Retour au champ de recherche, ou fermeture de l'écran |
| Clic droit, Maj+F10, touche Menu | Menu contextuel |

Presse-papiers : OSC 52 (selon le terminal, y compris par SSH). Liens : OSC 8.

### Cases à cocher

Colonnes de cases : catalogue (page affichée), registre de modération, Mes uploads et corbeille, publications à republier, relais (listes et propositions), quarantaine, brouillons. Boutons : « Cocher la ligne », « Tout cocher », « Rien ». Une action porte sur les lignes cochées, sinon sur la ligne du curseur. Un lot : une seule confirmation. Actions sur une seule annonce (fiche, gestion, mise en partage, téléchargement) : refusées avec explication quand plusieurs lignes sont cochées.

### Catalogue

| Élément | Valeur |
|---|---|
| Filtres | Catégorie, sous-catégorie, année, langue, source, codecs, format ; listes issues du catalogue |
| Tri | Date de publication NIP-35 (défaut), première publication, date d'indexation, mise à jour, taille, nom, pertinence |
| Date de publication | `created_at` signé de la dernière annonce NIP-35 connue (≠ date d'indexation) |
| Compteurs | Actualisés toutes les 30 s ; la liste des résultats est un instantané distinct |
| Alphabets | Toute la prose d'une annonce (titre, nom, résumé, noms de fichiers, mots-clés, description) est jugée sur les alphabets sélectionnés avant stockage ; la liste, la recherche, la fiche, la quarantaine et le bulletin ne restituent que ce qui y satisfait (0.33.8) |
| Barre supérieure | Nombre d'entrées, entrées non datées (comptées sur la base entière), répartition du total physique en consultables, filtrés par alphabet, en quarantaine, contrôles en attente (catégories exclusives, hors filtres de recherche temporaires) |
| Volet relais | Connexions et parcours historique depuis le dernier démarrage (états indépendants), séparés de la collecte directe |
| Catégories | Le code Newznab explicite le plus récent par infohash prime sur les déductions ; un code de famille (4000) reste sans sous-catégorie ; 4010 : Applications hors ISO |

## Configuration

`./vercinggtorix.sh config` : menu centralisé. Les paramètres système exigent root ; les préférences sont propres au compte courant. L'écran Paramètres de l'interface reprend les rubriques modifiables.

| Rubrique | Paramètres |
|---|---|
| 1 Identités | Mode éphémère, génération et import chiffrés, export, suppression, bunker, QR, fournisseur Nostr |
| 2 Relais | Catalogue NIP-35, publication, profils, messagerie privée, NIP-46, recherche, trackers publics |
| 3 Dossiers | Dossier initial des médias, destination des .torrent, sauvegardes |
| 4 Connexion | Tor/SOCKS5, port et clé API, URL et utilisateur WebUI qBittorrent |
| 5 Base de données | Fréquence, dossier et compactage automatique, rétention, limites des refus et de la quarantaine |
| 6 Sources de métadonnées | Activation, clés API, aide et tests des huit fournisseurs |
| 7 Liaison qBittorrent | Facultative, désactivée par défaut |
| 8 Catalogue et agrégateur | Alphabets, modèle du bulletin |
| 9 Utilisateur de l'interface | Compte ordinaire de l'interface, règle sudo des opérations root |

Fournisseurs de métadonnées : TMDB, OMDb, TVmaze, MusicBrainz, Open Library, Google Books, GitHub, Wikidata. Conditions de réutilisation : [THIRD_PARTY_NOTICES](../THIRD_PARTY_NOTICES.md).

### Limites de refus et rétention

| Réglage | Défaut | Sens |
|---|---|---|
| Refus comptés par relais et par jour | mesuré (1000 tant que non mesurable) | Borne des lignes de refus |
| Durée de conservation d'une ligne de refus | mesurée (30 jours tant que non mesurable) | |
| Rétention | 0 (illimitée) | `d` : jours, `m` : 30 jours, `y` : 365 jours ; référence : dernière publication connue ; entrées sans date : non purgées |
| Sauvegardes F7 conservées | 3 | `KEEP_BACKUPS` dans `maintenance.conf` |

Ces réglages ne sont jamais redemandés à une mise à jour.

### Valeurs provisoires

| Fichier | Clé | Défaut | Sens |
|---|---|---|---|
| `/etc/vercinggtorix/filter-params` | `min_sample` | 2000 | Annonces nécessaires pour mesurer un seuil |
| | `batch_size` | 100 | Indexation des facettes : taille de lot |
| | `batch_pause_ms` | 20 | Indexation des facettes : pause entre lots |
| | `full_walk_hours` | 168 | Parcours complet périodique des relais |
| `/etc/vercinggtorix/discovery-params` | `fresh_window_s` | 86400 | Fenêtre de fraîcheur des rapports (≥ 2 périodes annoncées) |
| | `fallback_interval_s` | 3600 | Espacement des passes sans fréquence annoncée |
| | `max_followed` | 3 | Candidats lus en même temps |
| | `max_monitors` | 20 | Moniteurs trouvés par passe |
| | `min_recoveries` | 20 | Reprises nécessaires pour mesurer n |

Format des fichiers facultatifs de paramètres — une paire `clé=valeur` par ligne.

## Emplacements

| Élément | Emplacement |
|---|---|
| Moteur | `/usr/local/bin/vcggtx` |
| Interface | `/usr/local/bin/vercinggtorix` |
| Cœur, plateforme, menus en ligne de commande | `/usr/local/lib/vercinggtorix/vercinggtorix_core/`, `_platform/`, `_cli/` (root, lecture seule pour les autres) |
| Environnement Python | `/usr/local/lib/vercinggtorix/venv` |
| Configuration du service, clé de lecture | `/etc/vercinggtorix/config.yaml` |
| Clé d'administration (root seul, 0600) | `/etc/vercinggtorix/admin-key` |
| Proxy Tor | `/etc/vercinggtorix/tor-proxy` |
| Moniteurs de découverte | `/etc/vercinggtorix/monitors` |
| Règle sudo | `/etc/sudoers.d/vercinggtorix` |
| Catalogue | `database: path` de `config.yaml` ; défaut `/var/lib/vercinggtorix/vercinggtorix.db` |
| Base de sécurité | `database: security_path` ; défaut `security.sqlite3` à côté du catalogue ; mêmes propriétaire et droits |
| Bases de test (`db fresh`) | `/var/lib/vercinggtorix/test-AAAAMMJJ-HHMMSS/` ; anciennes bases conservées, plus lues |
| État de la découverte (0640) | `/var/lib/vercinggtorix/relay-status.json`, `relay-monitors.json`, `relay-passes.jsonl`, `relay-observations.jsonl`, `relay-proposals.json`, `relay-refused.tsv`, `relay-known.tsv` |
| Service | `vercinggtorix.service` (compte système `vercinggtorix`) ; avant le moteur, `ExecStartPre=-…/vercinggtorix --resume-purges` reprend les purges de modération interrompues (échec journalisé, démarrage maintenu) |
| Minuterie d'entretien | `vercinggtorix-maintenance.timer` |
| Préférences et identités chiffrées | `~/.config/vercinggtorix/publication.json` |
| Préférences d'affichage | `~/.config/vercinggtorix/interface.json` |
| Journal des annonces propres | `~/.config/vercinggtorix/uploads.json` |
| Brouillons | `~/.config/vercinggtorix/drafts/` |
| Sauvegardes | `/var/backups/vercinggtorix/` |
| Documentation installée | `/usr/local/share/doc/vercinggtorix/` |
| Module qBittorrent | `vercinggtorix.py`, `vercinggtorix.json` dans `nova3/engines` du compte qBittorrent |
| Compte de l'interface sans compte ordinaire | `vcgui` (sans mot de passe, sans shell) |

Le compte de service est fixe ; les chemins des bases se lisent dans `config.yaml` (moteur, interface, script). Installation dans le home et UID/GID de service configurable : non disponibles.

## Opérations root

Liste fixe, une commande par opération : `vercinggtorix --admin OPÉRATION`, autorisée une à une dans `/etc/sudoers.d/vercinggtorix`, sans argument libre. Paramètres : JSON sur l'entrée standard, contrôlés à nouveau par root. Opérations : maintenance (voir Maintenance), `moderate`, `lift`, `reintegrate` (choix d'apprentissage `learn` obligatoire, booléen), `unlearn` (annule la contribution d'une décision), `derogation` (laissez-passer : événement, règle N3, justification de 512 caractères au plus), `alphabets`, `relays`, `settings`.

## Relais et découverte

| Liste | Usage |
|---|---|
| Catalogue | Relais lus par l'indexeur (NIP-35) |
| Messagerie privée | NIP-17, NIP-42 |
| Indexation des profils | Recherche des profils (kind 0) |
| Diffusion publique | Publication |
| Recherche | NIP-50 |
| Signataire NIP-46 | Transport du signataire distant |

Liste par défaut du catalogue : `nostr.data.haus`, `relay.ditto.pub`, `relay.dreamith.to`. Moniteur par défaut : nostr.watch (clé `9bbbb845e5b6c831c29789900769843ab43bb5047abe697870cb50b6fc9bf923`).

| Délai | Valeur |
|---|---|
| Connexion à un relais (Tor compris) | 60 s |
| Espacement des premières connexions | 2 s |
| Requête | 30 s |
| Première passe de découverte | 10 min après le démarrage |
| Passes suivantes | Plus courte `frequency` annoncée (10166) ± 10 % |

Messages du journal : « SOCKS5 CONNECT timed out » : proxy sans réponse ; « refused by the proxy (code N) » : refus de Tor.

Kinds Nostr lus par la découverte : 10166 (annonce de moniteur), 30166 (rapport de relais), 10002 (liste de relais, NIP-65). Spécification : NIP-66.

## Tor

| Élément | Valeur |
|---|---|
| Fichier | `/etc/vercinggtorix/tor-proxy` : adresse du proxy SOCKS5, ou `off` |
| Absent ou illisible | Toute connexion refusée (jamais de repli direct) |
| Proxy configuré mais injoignable | Échec, sans repli |
| Isolation | Identifiant aléatoire de 256 bits par connexion (`<torS0X>0`), proxy avec `IsolateSOCKSAuth` |
| Résolution du nom | Par le proxy ; aucun DNS local |
| Contrôle | TCP, négociation SOCKS5 authentifiée, sortie Tor par `check.torproject.org/api/ip` ; l'échec conserve la configuration précédente |
| Périmètre | Moteur, publication Nostr, signataire distant, requêtes de description média prises en charge |
| Hors périmètre | Installateur, API locale, trafic BitTorrent de qBittorrent |

Redémarrage de l'interface requis après modification.

## API locale

Base : `http://127.0.0.1:9999` (port réglable). JSON, sauf Torznab (XML). Pas de CORS. Pas de spécification OpenAPI. Hors boucle locale : HTTP non chiffré.

| Clé | Fichier | Accès |
|---|---|---|
| Lecture | `api_key` de `/etc/vercinggtorix/config.yaml` (groupe `vercinggtorix`) | Routes de consultation |
| Administration | `/etc/vercinggtorix/admin-key` (root) ; le service ne connaît que `admin_key_sha256` | Consultation et routes d'administration |

En-tête `X-API-Key`. Paramètre `apikey` : reconnu pour Torznab et les routes de lecture ; la clé d'administration n'est acceptée que dans l'en-tête. Renouvellement : supprimer le fichier et la ligne `admin_key_sha256`, relancer `./vercinggtorix.sh install`.

| Méthode | Route | Clé | Rôle |
|---|---|---|---|
| GET | `/health` | aucune | Santé HTTP |
| GET | `/api/search` | lecture | Recherche et pagination |
| GET | `/api/stats` | lecture | Statistiques et catégories (`latin=1`) |
| GET | `/api/setup/status` | lecture | État de l'installation |
| GET | `/api/torznab` | lecture | Torznab |
| POST | `/api/setup/complete` | administration | Fin d'installation |
| GET, POST | `/api/relays/` | administration | Lister, ajouter un relais |
| DELETE | `/api/relays/{id}` | administration | Retirer un relais |

Toute autre route : 404.

### Recherche

Paramètres : `q` (expression FTS SQLite), `category` (code numérique ; un code de famille comme 2000 inclut ses sous-catégories), `limit` (1 à 100, défaut 50), `offset` (défaut 0), `latin=1`.

Réponse : `results`, `total`, `limit`, `offset`. Champs d'un résultat : notamment `id`, `name`, `info_hash`, `size` (octets), `category`, `magnet_uri`, `title`, `year`, `seeders`, `leechers`, `trust_score`, `first_seen_at`. Les compteurs de pairs ne mesurent pas la disponibilité. `first_seen_at` n'est pas la date de publication NIP-35.

### Torznab

Valeurs de `t` : `caps`, `search`, `tvsearch`, `movie`, `music`, `book`. Paramètres : `q`, `cat`, `limit`, `offset` ; `season`, `ep`, `imdbid`, `tmdbid` ; `artist`, `album` ; `author`, `title`. Une erreur Torznab peut être renvoyée dans le XML avec le statut HTTP 200.

### Exemples

```bash
BASE=http://127.0.0.1:9999
read -rsp 'Clé API : ' API_KEY; printf '\n'
# La clé passe à curl par l'entrée standard, pas en argument de processus.
api_get() {
    printf 'header = "X-API-Key: %s"\n' "$API_KEY" |
        curl --noproxy '*' --fail --silent --show-error --config - "$@"
}
api_get "$BASE/api/stats"
api_get --get "$BASE/api/search" --data-urlencode 'q=debian' --data 'limit=10&offset=0'
api_get "$BASE/api/torznab?t=caps"
unset API_KEY
```

## Stockage

| Élément | Valeur |
|---|---|
| Moteur de base | SQLite |
| Annonce acceptée | Événement d'origine complet, signature comprise, compressé (zlib), table `vcggtx_details` |
| `vcggtx_announcements` | Une ligne d'index : identifiant, auteur, date, catégorie |
| Colonnes `magnet_uri`, `files` de `torrents` | Vides ; valeurs relues dans l'événement |
| Alphabets | Sélection transmise au service par l'opération root `alphabets`, appliquée sous 15 s |
| Tables de découverte | `vcggtx_disc_relays`, `vcggtx_disc_monitors`, `vcggtx_disc_runs` (conservées à la réinitialisation du catalogue) |
| Base de sécurité | Sanctions, décisions, traces de passage, quarantaine, laissez-passer, apprentissage, refus, compteurs (attachée sous `sec`) |
| Compteurs | `sec.vcggtx_counters` : `n2`, `alphabet`, `n0`, `pref:*`, `tracker-local:<destination>:<chemin>` |
| Sauvegarde du script | Écrite par root, 0600 ; dossier existant propriétaire root, droits jamais modifiés |
| Sauvegardes F7 | Horodatées, purgées au-delà de `KEEP_BACKUPS` |
| Entretien automatique | Une seule copie vérifiée dans le dossier configuré |

## Filtre : chaîne et traitements

Ordre réel (`indexer.go`, `filter.go`, `verdict.go`), verdict calculé avant tout stockage :

| Étape | Contrôle | Issue |
|---|---|---|
| N0 | Message de plus de 1 Mio | Abandonné sans chargement ; journal d'étude ; compteur `n0` |
| N1 | Auteur, événement ou infohash sanctionné (avant la signature, puis après la structure) ; base de sécurité illisible | Arrêt ; passage tracé |
| N2 | Identifiant, signature, structure (infohash de 40 chiffres hexadécimaux, tailles numériques, tracker non malveillant, titre non vide), UTF-8 (`N2.utf8`), iframe (`N2.iframe`), tracker visant une destination locale (`N2.tracker-local`) | Rejet ; compteur `n2` ; passage tracé |
| N2, règles par champ | Élément actif (`N2.balisage-actif`), URI `data:` portant des données (`N2.uri-data`), motif SQL dans un nom (`N2.sql`) | Rejet ; compteur `n2` ; passage tracé ; pas de laissez-passer |
| N3, règles par champ | Séquence de contrôle du terminal, caractère de contrôle, inversion forcée du sens, remplissage | Rejet ; ligne par auteur et motif |
| N3, motifs et mesures | Écritures mélangées dans un mot (quarantaine) ; date antérieure à 2001, grandeurs hors norme, paramètre de redirection `N3.redirection` (observations) | Quarantaine si une règle d'effet quarantaine s'applique, sinon catalogue |
| Préférences | Alphabets (toute la prose : titre, nom, résumé, fichiers, mots-clés, description ; pour un lien magnet sans titre, son `dn`), rétention ; après N3, avant stockage, pour le catalogue comme pour la quarantaine ; l'événement signé n'est pas modifié | Hors préférences : rejet sans conservation ; compteur `pref:<cause>` ; ajouter un alphabet puis relire l'historique fait revenir l'annonce vers sa destination |

`N2.iframe` rejette toute annonce contenant une iframe, quel que soit le champ concerné.

`N2.tracker-local` : tag `tracker`, et `tr=` de tout lien magnet écrit dans le contenu ou un tag ; bouclage, privée (RFC 1918, fc00::/7), lien local, non spécifiée, en IPv4, IPv6 et IPv4 transposée ; nom sans domaine, `localhost`, `.local`, `home.arpa`, `.internal`. Chemin et port sans effet.

`N2.balisage-actif` (`internal/database/active.go`), dans tout champ hors code Markdown et entités : éléments `script`, `object`, `embed`, `applet`, `math`, `form`, `input`, `button`, `link`, `meta`, `base`, `style`, `frame`, `frameset` (le document `svg` incorporé garde, à titre provisoire, l'effet de la 0.33.6 hors noms et chemins, en attendant sa qualification) ; attribut `on…` ; balise nue citée en prose (sans attribut, sans autre balise après elle dans le champ) admise comme mention documentaire, sauf `style` et hors noms et chemins (sorties non neutralisées par l'API et Torznab) ; `style` avec `expression(`, `behavior:`, `-moz-binding` ; schéma `javascript`, `vbscript`, `file`, `ms-msdt`, `ms-officecmd`, `search-ms`, `search` dans un attribut, une destination Markdown, un lien automatique ou une valeur de tag. Schéma lu après décodage des entités, retrait des échappements Markdown, retrait des tabulations et retours ligne et des contrôles C0 de bord (WHATWG URL). Noms et chemins : en plus, `script`, `iframe`, `object`, `embed`, `svg`, `javascript:`, `vbscript:` même cités. Admis : image `http(s)` (HTML ou Markdown), liens `http`, `https`, `nostr`, `magnet`, `mailto`, protocoles non pris en charge.

`N2.uri-data` : `data:` suivi d'un type de média ou de `;base64`, puis d'une virgule, dans tout champ ; ou, en position de lien (attribut, destination Markdown, valeur de tag), la forme `data:[type][;base64],` de la RFC 2397, données vides comprises. « data: 2 Go » n'est pas une URI `data:`.

`N3.redirection` : URL `http(s)` dont un paramètre vaut une URL absolue (`http://`, `https://`, `//`), encodée ou non. Observation seule. Raccourcisseurs non reconnus.

Contrôles C1 (U+0080 à U+009F) : ESC et les introducteurs ECMA-48 sont refusés (DCS 0x90, SOS 0x98, CSI 0x9B, ST 0x9C, OSC 0x9D, PM 0x9E, APC 0x9F) ; les autres sont tolérés et affichés échappés par l'interface ; l'API, Torznab et les rendus `table` et `kv` du script ne les échappent pas. CR, LF et TAB ne sont jamais refusés.

Rien n'est ajouté, retiré ni corrigé dans une annonce servie.

### Mesures

| Grandeur | Méthode |
|---|---|
| Seuil d'une grandeur | Barrière extérieure du boxplot ajusté (Hubert et Vandervieren) |
| Medcouple | Calcul direct, sur 2000 valeurs au plus, prises à intervalles réguliers de la série triée |
| Écart interquartile nul | « Non mesurable » : ni seuil ni indice |
| Bloc sans espace | Mesure seule, jamais un critère de sécurité ; observation « hors norme : bloc sans espace » au-delà du seuil mesuré, aucune avant |
| Taux de quarantaine | Indicateur d'efficacité (visée : 1 pour 1000), jamais un critère |
| Filtre bayésien | Apprend des sanctions et des réintégrations choisies ; avis enregistré (score), sans effet sur le verdict ; mesure d'accord : borne basse de Wilson (95 %) comparée à la part de la décision majoritaire ; affiché, sans effet |

Un changement de seuils, de règles ou de modèle ne rejuge pas le stock. `db fences` recalcule ; `status` affiche seuils, part du catalogue au-dessus de chacun et taux de quarantaine.

Gravité en quarantaine : cyan, éditorial ; jaune, à vérifier ; rouge, sécurité ou retrait.

### Conservation

| Cas | Conservé |
|---|---|
| Sanction N1 | Identifiant ou clé publique, motif, date ; décision au journal |
| Rejet N2 ou N3 | Passage : niveau, règle, champ, effet ; extrait court échappé par auteur et motif (N3) ; jamais le contenu |
| Quarantaine | Événement entier, dans la base de sécurité, jusqu'à la décision |
| Hors préférences | Compteur seul |

### Modération

| Cible | Effet |
|---|---|
| Auteur | Tous ses événements évincés des deux bases |
| Événement | Lui seul |
| Infohash | Tous les événements qui le portent (tags `x`, `btih`, `infohash`, magnet en contenu) |

Une sanction écrit dans une même transaction la sanction, la décision, l'apprentissage (une contribution, depuis l'événement de référence ; aucune pour un infohash sans événement connu), le registre et la purge à faire ; la purge des deux bases est rejouée sans doublon après une interruption, et les sorties concernées (liste, recherche, fiche, bulletin, API, Torznab, quarantaine) restent bloquées tant qu'elle n'est pas terminée. Reprise : au démarrage du service (`ExecStartPre=-/usr/local/bin/vercinggtorix --resume-purges`, compte de service, même verrou `moderation.lock` et même purge que la modération), et avant toute nouvelle sanction ou levée ; idempotente ; un échec est journalisé (`OP.BILAN operation=reprise-purges etat=ECHEC`) sans empêcher le démarrage, et les lectures des cibles restent bloquées. Infohash partagé : après l'éviction d'un auteur ou d'un événement, le nom, la taille, la catégorie, les dates, les mots-clés, les identifiants de média et les compteurs de la fiche sont recalculés depuis les seules annonces restantes ; l'enrichissement est effacé si le nom change. Les rejets éditoriaux locaux du bulletin portant un événement sanctionné sont évincés. Envoi et reprise d'une publication : refusés pour un objet sanctionné, et suspendus si la base de sécurité est illisible (files conservées). Levée : décision de levée liée à la sanction ; les annonces reviennent par le parcours des relais. L'annulation de l'apprentissage est une décision distincte (`unlearn`).

Réintégration depuis la quarantaine : choix d'apprentissage obligatoire ; sanctions et préférences vérifiées avant la remise au catalogue. Laissez-passer : un événement rejeté, une règle N3 tracée, sans apprentissage ; il ne gagne aucun autre événement ni aucune autre règle et peut être retiré. Les règles N1 et N2 n'admettent pas de laissez-passer.

## Maintenance

| Opération | Effet | Prérequis |
|---|---|---|
| `check` | Contrôle SQLite ; aucune modification ; service actif | |
| `backup` | Copie vérifiée horodatée ; service actif | root |
| `repair` | Reconstruction des index et de l'index FTS | root, arrêt temporaire |
| `facets` | Reconstruction des index de filtres | root, arrêt temporaire |
| `history` | Relecture de l'historique des relais | root, redémarrage du service |
| `compact` | VACUUM | root, arrêt temporaire, espace disque temporaire |
| `sanitize` | Suppression des entrées sans date NIP-35 | root, arrêt temporaire |
| `clear-exclusions` | Levée de toutes les exclusions d'événements (décision de levée au journal) | root, arrêt temporaire |
| `reset` | Suppression de tous les torrents ; conserve réglages, relais, exclusions | root, arrêt temporaire |

Texte détaillé : `maintenance_help`, écran Outils > Base de données. Les opérations qui modifient la base : confirmation, sauvegarde vérifiée, arrêt puis redémarrage du service.

## Bulletin

| Élément | Valeur |
|---|---|
| Format | NIP-23, kind 30023, Markdown |
| Sélection | Une entrée par infohash ; annonce la plus récente du jour UTC (veille par défaut) |
| Identifiant `d` | Stable par date |
| Taille maximale avant signature | 60 000 octets |
| Titre affiché | 90 caractères au plus |
| Variables des modèles | Titre, introduction, pied : `$date`, `$day`, `$count` ; entrée : `$title`, `$size`, `$nostr`, `$magnet` (`$nostr` et `$magnet` obligatoires) |
| Publication | Manuelle ; même date et même identité : remplace le bulletin précédent |

## Publication

| Élément | Valeur |
|---|---|
| Annonce | NIP-35, kind 2003 ; non modifiable en place |
| Torrents acceptés à l'import | Publics, BitTorrent v1 ; privés, v2 et hybrides refusés |
| Suppression | NIP-09 (tag `k` = 2003 reçu en direct ; sans tag, demandé par lots d'auteurs connus à chaque connexion) |
| Relais par défaut du QR | `wss://relay.nip46.com`, `wss://nrs.primal.net`, `wss://auth.nostr1.com` |
| Méthodes NIP-46 prises en charge | `switch_relays`, `auth_url` (URL HTTPS affichée pour ouverture manuelle) |
| Clé de transport persistante | `publication.json`, 0600, sans phrase secrète |
| Identités locales | `ncryptsec1…` (NIP-49) |
| Entrée directe `nsec1` | Non proposée |

Références : [NIP-09](https://github.com/nostr-protocol/nips/blob/master/09.md), [NIP-19](https://github.com/nostr-protocol/nips/blob/master/19.md), [NIP-23](https://github.com/nostr-protocol/nips/blob/master/23.md), [NIP-35](https://github.com/nostr-protocol/nips/blob/master/35.md), [NIP-46](https://github.com/nostr-protocol/nips/blob/master/46.md), [NIP-49](https://github.com/nostr-protocol/nips/blob/master/49.md), [Tor : extensions SOCKS](https://spec.torproject.org/socks-extensions.html), [nak v0.22.3](https://github.com/fiatjaf/nak/tree/v0.22.3), [Textual](https://textual.textualize.io/).

## Distribution

| Archive | Public | Contenu |
|---|---|---|
| `vercinggtorix-VERSION.tar.gz` | Développeurs, auditeurs | Script, interface, correctif, tests, documentation, manifeste |
| `vercinggtorix-VERSION-linux-ARCH.tar.gz` | Serveurs | Binaire `vcggtx`, attestation, installateur, interface, module qBittorrent, unité systemd, documentation, manifeste |

`build` affiche le SHA-256 de l'archive de déploiement et écrit `.tar.gz.sha256` à côté. L'attestation `vcggtx.build` n'est pas une signature de provenance. Les clés privées et les données locales restent hors du dépôt. Licences tierces : [CREDITS](../CREDITS.md), [THIRD_PARTY_NOTICES](../THIRD_PARTY_NOTICES.md), [LICENSES/Lighthouse-MIT.txt](../LICENSES/Lighthouse-MIT.txt). Construction : [BUILD](../BUILD.md).
