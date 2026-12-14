# Architecture

Les [principes de fonctionnement](EXPLICATION.md) et la [référence technique](REFERENCE.md) complètent cette description des composants.

## Principe fondamental : neutralité éditoriale

Le système sépare la conservation des données signées de leur présentation. Après les contrôles de sécurité, de modération et de préférences, il garde chaque événement admis sous sa forme originale, y compris les champs sans usage immédiat.

Le catalogue extrait les métadonnées et rapproche les annonces d’une même ressource. L’interface et les bulletins utilisent ces données dérivées pour normaliser les titres, enrichir les fiches et limiter les requêtes externes. Ces opérations laissent la signature et le contenu initial intacts.

## Composants

| Composant | Langage | Rôle |
|---|---|---|
| `vcggtx` | Go | Moteur : lecture des relais, filtrage, base SQLite, API HTTP locale. Dérivé de Lighthouse (commit 4440a68) plus `vercinggtorix.patch`. |
| `vercinggtorix` | Python, Textual | Affichage seul : écrans, touches, menus. |
| `vercinggtorix_core/` | Python | Cœur sans Textual : requêtes SQL, opérations root, réglages, identités, publication, quarantaine, registre d'actions, catalogue des événements de sortie. |
| `vercinggtorix_platform/` | Python | Presse-papiers, fichiers, liens du terminal. |
| `vercinggtorix_cli/` | Python | Menus de la ligne de commande (`config`, identités). |
| `vercinggtorix.sh` | Bash | Construction sous compte ordinaire. Installation et administration du service avec les privilèges requis. |
| `triage-quarantaine.py` | Python | Désactivé depuis la 0.33.7 (écrit pour l'ancien schéma). |
| `verifier-decouverte.py` | Python | Contrôle en lecture seule de la découverte NIP-66, via Tor. |

Frontière : le cœur n'importe jamais Textual ; l'affichage ne contient ni SQL, ni `sudo`, ni sous-processus (`test_core_isolation.py`).

## Flux de données

1. Le moteur lit les relais (parcours de l'historique, abonnement continu, reconnexion).
2. Chaque événement reçoit son verdict à l'entrée, avant tout stockage (`indexer.go`, `verdict.go`) : N0 (lecture bornée), N1 (sanctions : auteur, événement, infohash), N2 (identifiant, signature, structure, UTF-8, iframe, tracker visant une destination locale, balisage actif, URI data:, SQL), N3 (règles de sécurité par champ, motifs de doute, mesures, observations), puis préférences (alphabets, rétention). Les préférences forment une étape distincte, après N3 et avant stockage, pour les deux destinations : elles jugent toute la prose (titre, nom, résumé, fichiers, mots-clés, description ; `dn` d'un lien magnet sans titre), sans modifier l'événement signé ; `proseFields` (Go) et `prose_fields` (Python) en donnent la même liste. Issues : rejet, quarantaine ou catalogue.
3. Chaque passage est tracé dans la base de sécurité (`vcggtx_passages`, `vcggtx_motifs`) : niveau, règle et révision, champ, mesure et seuil, effet, score du modèle. D'un événement rejeté, aucun contenu complet n'est conservé : la trace du passage (identifiant, auteur à signature vérifiée, relais, dates, règles, mesures, score) et un extrait court échappé (80 caractères, `vcggtx_refusals`).
4. Un événement admis entre au catalogue tel quel (compressé, stocké une fois). Il n'est jamais modifié ni rejugé.
5. Un événement en quarantaine est conservé dans la base de sécurité (`vcggtx_quarantine`), invisible des requêtes du catalogue. Seule une décision de l'utilisateur le libère ; la libération repasse par les sanctions et les préférences du moment.
6. Un worker calcule les facettes des torrents marqués (`vcggtx_facet_dirty`). Il ne juge ni ne supprime rien. Un changement de règles, de seuils ou de modèle ne remet pas le stock en file.
7. L'interface interroge les deux bases (lecture) et l'API ; les décisions de l'utilisateur passent par une opération root à liste fixe, qui écrit dans la base de sécurité.
8. Une sanction N1 enregistre une purge à faire (`sec.vcggtx_operations`, état `attente`). Tant qu'elle n'est pas terminée, la condition commune `SanctionFreeCondition` (Go) / `SANCTION_FREE` (Python), identique des deux côtés, masque dans toutes les lectures les torrents qui portent une annonce de la cible. La purge évince les événements des deux bases puis recalcule, pour un infohash encore porté par d'autres annonces, les métadonnées dérivées depuis les seules annonces restantes (`restore_torrents`). Une purge interrompue est reprise par le service au démarrage (`ExecStartPre`, `vercinggtorix --resume-purges`, compte de service, verrou `moderation.lock`) et avant toute nouvelle sanction ou levée.

## Bases de données

SQLite, deux fichiers, chemins dans `config.yaml` (`database: path`, `security_path`) ; par défaut `/var/lib/vercinggtorix/vercinggtorix.db` et `security.sqlite3` à côté. Le pilote `sqlite3_vcggtx` attache la base de sécurité sous le schéma `sec` à chaque connexion. Le moteur refuse un catalogue qui contient encore une table de sécurité (`ErrLegacyCatalogue`) : migration par `./vercinggtorix.sh db fresh`.

Catalogue :

| Table | Contenu |
|---|---|
| `vcggtx_announcements`, `vcggtx_details` | Annonces admises et événements complets compressés |
| `torrents`, `torrent_uploads` | Torrents et leurs événements |
| `vcggtx_fences` | Seuils mesurés (boxplot ajusté) |
| `vcggtx_facets`, `vcggtx_facet_dirty`, `vcggtx_facet_state` | Filtres dynamiques, file d'indexation, marques de migration |
| `vcggtx_disc_*`, `vcggtx_relay_health` | Découverte NIP-66, santé des relais |

Sécurité (`sec`) :

| Table | Contenu |
|---|---|
| `vcggtx_banned_authors`, `vcggtx_banned_hashes`, `vcggtx_excluded_events` | Sanctions N1 actives |
| `vcggtx_decisions` | Journal des décisions de l'utilisateur (sanction, levée, réintégration, laissez-passer, annulation d'apprentissage) |
| `vcggtx_moderation`, `vcggtx_moderation_members` | Registre de modération et membres évincés |
| `vcggtx_operations` | Purges à rejouer après interruption (validation non atomique entre deux fichiers en WAL) |
| `vcggtx_passages`, `vcggtx_motifs`, `vcggtx_policies` | Traces de filtrage, motifs, versions de politique |
| `vcggtx_quarantine` | Événements en quarantaine (contenu signé, référence au passage, état) |
| `vcggtx_derogations` | Laissez-passer : un événement, une règle N3 |
| `vcggtx_bayes`, `vcggtx_bayes_check`, `vcggtx_learning` | Modèle, mesure d'accord, historique des contributions |
| `vcggtx_refusals`, `vcggtx_counters`, `vcggtx_oversize` | Compteurs de refus, compteurs globaux, journal des messages de plus de 1 Mio |
| `vcggtx_security_meta` | Version du schéma, état initial du modèle |

Verrous : l'indexeur prend `<base>.moderation.lock` pour chaque événement ; les opérations root de modération prennent le même verrou.

## Seuils et filtre

- Seuils mesurés sur la répartition du catalogue (`fences_update`, `db fences`) ; aucun seuil sur une base vierge.
- Chaque règle porte son effet (table `rules`, `verdict.go`) : rejet, quarantaine ou indice. Aucun cumul d'indices.
- Les [règles de filtrage](EXPLICATION.md#filtrage) décrivent les effets de chaque contrôle.
- Contenu actif (`internal/database/active.go`) : balayage des balises et attributs sans analyseur HTML, exclusion du code Markdown, décodage des entités, normalisation des URI selon le WHATWG (tabulations et retours ligne retirés), destinations des liens Markdown.
- Le classificateur bayésien apprend des sanctions et des réintégrations sélectionnées. Son score reste informatif.

## Sorties

Chaque sortie du script et de `vcggtx` est un événement à code stable (`vercinggtorix_core/events.py`, `docs/EVENTS.md`). Rendus : `table`, `kv`, `json` (`--sortie`). Codes de retour : 0 terminé, 1 échec, 2 usage, 3 prérequis, 4 refusé. Progression sur stderr, une ligne par phase.

## Construction et déploiement

`./vercinggtorix.sh build` : vérifie `SHA256SUMS`, clone Lighthouse au commit fixé, applique le patch, teste (`go test`), compile (CGO, FTS5), produit le paquet de déploiement. `install` : compte système, venv Python (`requirements.txt`, hachages exigés), unité systemd, minuteries (entretien, santé), seuils initiaux. Détail : [BUILD](../BUILD.md).

## Arborescence installée

`/usr/local/lib/vercinggtorix` (cœur, venv), `/var/lib/vercinggtorix` (catalogue et base de sécurité ; après `db fresh`, sous-dossier `test-AAAAMMJJ-HHMMSS/`), `/etc/vercinggtorix` (réglages root), `~/.config/vercinggtorix` (réglages de l'interface, `publication.json` en 0600 : ne jamais l'afficher).
