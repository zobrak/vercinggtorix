# Changelog

Format : [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/).
Versions : [Semantic Versioning](https://semver.org/lang/fr/).

## [0.33.8] - 2026-12-14

### Corrigé

- Après l’éviction d’une annonce, le catalogue recalcule les métadonnées à partir des annonces restantes qui partagent le même infohash.
- Les lectures masquent les entrées concernées pendant la purge. Au démarrage, le service tente de reprendre les purges interrompues.
- Le filtre alphabétique examine aussi les descriptions, les mots-clés et les noms de fichiers avant le stockage.
- Le paquet Linux inclut `vcgtest.py` pour permettre l’exécution de l’autotest après extraction.
- Les tests de sécurité sélectionnent les alphabets de leurs textes témoins. Les tests de préférence alphabétique gardent leurs sélections explicites.

### Compatibilité

La mise à jour depuis la 0.33.6 présente une incompatibilité connue. Voir [Compatibilité et limites](LIMITES.md) avant l’installation.

## [0.33.7] - 2026-12-13

Nouveau filtrage à la réception et migration sur bases vierges.

### Ajouté
- Verdict à l'entrée, calculé une fois avant tout stockage : N0 lecture bornée, N1 sanctions (auteur, événement, infohash ; refus par défaut si la base de sécurité est illisible), N2 conformité et admissibilité, N3 sécurité, puis préférences. Chaque passage est tracé (niveau, règle et révision, champ, mesure et seuil, effet, score) ; d'un événement rejeté, seuls la trace et un extrait court échappé sont conservés.
- Base de sécurité distincte `security.sqlite3` (sanctions, décisions, laissez-passer, passages, motifs, quarantaine, apprentissage, compteurs), attachée sous `sec` ; chemin réglable par `database.security_path`.
- `db fresh` : migration de test sur bases vierges. Réglages, identités, alphabets, rétention et politique des rejets repris ; catalogue, quarantaine, sanctions, laissez-passer, seuils et apprentissage non repris ; anciennes bases conservées, plus lues. Lancée aussi, par la mise à jour depuis un schéma antérieur.
- Règle `N2.tracker-local` : tracker visant une destination locale, privée, de bouclage, de lien local ou non spécifiée, en tag `tracker` ou en `tr=` d'un lien magnet, quel que soit le champ, y compris sans schéma (`127.0.0.1:6969`) et sous forme d'adresse maquillée (`127.1`, `0x7f.1`) ; compteurs `tracker-local:<destination>:<chemin>`.
- Règle `N2.utf8` (auparavant comptée sous `N2.structure`).
- Règle `N2.balisage-actif`, dans tout champ : éléments actifs, gestionnaires d'événement, styles exécutables, schémas dangereux en position de lien. Mentions documentaires (code Markdown, entités, schéma nommé en prose) et illustrations admises. Schéma lu après décodage des entités et retrait des tabulations et retours ligne (WHATWG URL).
- Règle `N2.uri-data` : URI `data:` portant des données, dans tout champ ; en position de lien, la forme de la RFC 2397 (`data:[type][;base64],`).
- Observation `N3.redirection` : lien dont un paramètre est une URL absolue ; sans effet sur la destination.
- Interface : dialogue « Utiliser cette décision pour l'apprentissage ? » à chaque réintégration, sans valeur par défaut ; éviction N1 locale au démarrage (file de publication, brouillons).
- Réintégration avec choix d'apprentissage obligatoire ; `--admin unlearn` (annulation d'une contribution) et `--admin derogation` (laissez-passer N3 d'un événement rejeté).
- Garde de publication : sanctions vérifiées avant l'envoi. Registre illisible : envoi refusé.
- Tests : `entry_test.go` (scénarios 01, 02, 03, 05, tracker local), `active_test.go`, `test_db_fresh.sh`.

### Modifié
- Aucun rejugement du stock : un changement de règles, de seuils ou de modèle ne remet rien en file ; `facetBatch` calcule sans juger.
- Chaque règle porte son effet (table `rules`, `verdict.go`) ; aucun cumul d'indices.
- Balisage actif : niveau N2 (était N3) ; l'image inerte n'est plus refusée dans un nom ou un chemin. Balise nue citée en prose admise comme mention documentaire, sauf `style` ; non appliquée dans les noms et chemins, que l'API et Torznab servent sans neutralisation. Le document SVG incorporé garde l'effet de la 0.33.6 hors noms et chemins.
- Un rejet qui enfreint une règle N2 et une règle N3 est classé en N2.
- `triage-quarantaine.py` est incompatible avec ce schéma et quitte avec le code 3.
- La longueur d'une suite sans espace n'est plus un critère de sécurité : seule la mesure « bloc sans espace » reste.
- Le remplissage entraîne un rejet et le mélange d’écritures une mise en quarantaine.
- Script : santé, bilan de sécurité, statistiques, purge des rejets, tailles et sauvegarde sur les deux bases ; `db rejects` lit les passages.
- Mise à jour des guides, de la référence et des pages de manuel.

### Supprimé
- Rejet par cumul, `cumul_update` et l'événement `FILTRE.CUMUL` (la sous-commande `vcggtx cumul` reste).
- Indice « bloc opaque » et motif « Données volumineuses à vérifier ».
- Indice « tracker du réseau local » (remplacé par la règle N2).
- `db rebuild` (reconstruction du catalogue en place) et `test_rebuild.sh` : remplacés par `db fresh`, la migration sur bases vierges ; `test_cumul.py` avec le cumul.

### Sécurité
- Un contrôle UTF-8 sur les valeurs reçues précède toute normalisation du texte (limite : un demi-substitut échappé `\uD800` est converti par le décodeur JSON avant ce contrôle et rejeté au titre de l'identifiant) ; un schéma coupé par une tabulation ou écrit en entités n'échappe plus au contrôle.

## [0.33.6] - 2026-12-13

### Ajouté
- `triage-quarantaine.py` : réintégration en lot des faux positifs de la quarantaine et apprentissage « bon » du filtre bayésien. Simulation par défaut, `--appliquer` arrête le service, sauvegarde la base (0600), applique par lots de 200, relance le service. Ctrl+C : fin du lot en cours (code 130), reprise sans doublon.
- Aide courte sans argument, `-h`, `--help`, `-V`, `--version`, suggestion de commande proche, `-y`/`--yes`, `completion bash`.
- Couleurs vert (OK), jaune (IGNORE) et rouge (échec) sur terminal ; désactivées par `NO_COLOR`, `TERM=dumb` ou hors terminal.
- Santé : champ `releve` (date du relevé) dans `SANTE.VERDICT` ; champ `manque` dans `FILTRE.BAYES`.
- Description des composants et des flux dans `docs/ARCHITECTURE.md`.
- Tests : `test_table_alignment.sh`, `TestRuleFingerprintFollowsTheRules`, `TestQuarantineHoldsAfterRejudgement`.

### Modifié
- Un verdict de quarantaine ne change que par décision de l'utilisateur : un rejugement ne libère plus une annonce retenue.
- Signature de rejugement : empreinte des règles de jugement et des seuils.
- Seuils recalculés lorsque le nombre d'annonces diffère de l'échantillon mesuré (installation, entretien quotidien, santé automatique).
- Santé : un seul calcul de quarantaine, daté.
- Tableaux alignés, valeurs jamais tronquées, nombres alignés à droite, dates `jj/mm/aaaa hh:mm`.
- Étapes du script sur colonnes fixes ; progression en une ligne par phase.
- Rejet par cumul : aucune valeur de repli. Tant que la barrière extérieure n'est pas mesurable, aucun rejet automatique ; les annonces vont en quarantaine.
- Révision des guides techniques.

### Corrigé
- Version installée affichée « inconnue ».
- Suppression du classement en quarantaine fondé sur la combinaison de deux seuls critères de taille.
- Détection de balise active du triage : un lien ou une image HTML ordinaire n'est plus retenu ; seuls `script`, `iframe`, `object`, `embed`, `form`, `meta http-equiv`, gestionnaires `on…=` dans une balise, schémas `javascript:`, `vbscript:` et `data:text/html` dans un attribut ou une valeur de tag.

### Supprimé
- Règle des deux familles d'indices (quarantaine et rejet) et critère initial de trois indices pour le rejet.
- Invite interactive du script sans argument.

## [0.33.5] - 2026-12-12

### Ajouté
- Sorties standardisées : événements à code stable, catalogue `vercinggtorix_core/events.py`, document `docs/EVENTS.md`.
- Rendus `--sortie table|kv|json` pour le script, l'interface et `vcggtx` (`VCGGTX_OUTPUT`).
- Codes de retour documentés : 0 terminé, 1 échec, 2 usage, 3 prérequis manquant, 4 refusé par une règle de sécurité.
- Paquets `vercinggtorix_core`, `vercinggtorix_platform` et `vercinggtorix_cli` ; le fichier `vercinggtorix` ne garde que l'affichage.
- Registre d'actions (`Action`, `ACTIONS`) pour les menus.
- Cases à cocher et actions groupées : registre de modération, uploads, corbeille, brouillons, relais, catalogue, quarantaine.
- Menu Outils > Exporter… : CSV ou JSON, fichier neuf en mode 0600.
- Menu Aide : documentation, raccourcis, notes de version, licences, à propos.
- Documentation selon le plan Diátaxis : `docs/TUTORIEL.md`, `GUIDES.md`, `REFERENCE.md`, `EXPLICATION.md`, `EVENTS.md`, pages de manuel `vercinggtorix.1` et `vercinggtorix.sh.8`.
- `check_docs.py` et `check_code.py` exécutés au build.
- Grandeurs mesurées : `titre`, `avance_date`, `description`, `bloc`, `nip09_attente`, `refus_jour`, `refus_duree`.
- Reprise des relais : parcours complet périodique (`full_walk_hours`).
- Tests : `test_events.py`, `test_install_regressions.sh`, `test_explore_uploads.py`, `test_explore_drafts.py`, `test_findings_f1_f5.py`, `test_findings_f6_f8.py`, `test_findings_silences.py`, `test_catalogue_states.py`, `test_enabled_fields.py`, `test_ticks_0335.py`, `test_dialogs_0335.py`, `test_ephemeral_choice.py`.

### Modifié
- Titre long et date aberrante deviennent des indices ; seul un titre vide reste refusé.
- Seuils « texte long » et « bloc opaque » mesurés ; valeurs provisoires affichées tant que l'échantillon est insuffisant.
- Quarantaine par cumul : deux familles d'indices au minimum ; seuils rejugés au premier démarrage.
- Contrôles C1 : seuls ESC et les introducteurs ECMA-48 sont refusés.
- Démarrage : l'API n'attend plus la fin du rejugement.
- Aide du script au format GNU ; commandes regroupées (`build|install|uninstall`, `config`, `relays`, `db`, `security`, `status`, `health`, `schedule`).
- Menus : libellés courts, Fichier > Connexion et Fichier > Identités en sous-menus, menu contextuel.
- Quarantaine : tri par gravité, auteur, date, titre.
- Écran des relais : une table et ses actions par zone ; bascule unique de la découverte.
- Paramètres : neuf rubriques modifiables.
- Textual 8.2.8 ; dépendances à jour, empreintes régénérées.
- `uninstall` : une étape émise par élément.

### Corrigé
- Interface installée : version « dev » affichée ; version installée « inconnue » dans l'en-tête du changelog.
- Installation neuve : marque de remise des relais absente ; la première mise à jour remettait les relais aux défauts.
- `relays` : alerte « listes illisibles » avant tout fichier de réglages.
- Sorties brutes de `sha256sum`, `curl` et `userdel`.
- `uninstall` : question posée pour un service absent.
- Session éphémère de la ligne de commande non appliquée.
- Quarantaine, registre et bulletin : message explicite quand la base est absente.
- Échap ne fermait pas l'écran Bulletin.
- Mes uploads : un enregistrement illisible du journal masquait toute la liste.
- Brouillons illisibles écartés sans mention.
- Bulletin : cause exacte à la génération et dans l'éditeur d'identité.
- Boutons muets : quarantaine, relais, liste vide, recherche de métadonnées.
- Champs `backup-export` et `identity-password` actifs d'emblée.
- Identifiants dupliqués au changement de rubrique des paramètres.
- Pagination du catalogue.

### Supprimé
- Refus fondé sur la longueur du titre ou sur la date.

### Sécurité
- Bornes d'épuisement de ressources conservées : remplissage par une même ligne, compression DEFLATE sous 2 %, lecture limitée à 1 Mio (CWE-770).
- Neutralisation des formules dans les exports CSV (CWE-1236).

## [0.33.4] - 2026-12-12

### Ajouté
- Rejet par cumul d'indices : trois indices d'au moins deux familles tant que la répartition n'est pas mesurable ; ensuite barrière extérieure (`cumul_rejet`).
- Quarantaine par cumul dès la barrière intérieure (`cumul`) quand la répartition est mesurable.
- Rejet : événement exclu, ligne d'historique sans contenu, apprentissage bayésien (classe abus), levée possible.
- Commande `rejects [--csv]` : extraction des rejets, lecture seule.
- `uninstall` : minuterie de santé, compte de l'interface et `~/.config/vercinggtorix` proposés.
- Tests : `test_core_isolation.py`, `test_missing_catalogue.py`, `test_cumul.py`, `test_reject_lift.py`, `test_rejects_extract.py`, `reject_test.go`.

### Modifié
- Mise à jour : relais remis une fois aux défauts, base de découverte vidée (marque `fresh_03304`).
- Remise à zéro complète : table des relais non conservée.
- Saisie des relais à l'installation : une saisie remplace la liste ; séparateur espace ou virgule.
- `uninstall` : membres du groupe du service retirés, puis groupe supprimé.

### Corrigé
- `install` échouait quand le groupe `vercinggtorix` existait.

## [0.33.3] - 2026-12-12

### Ajouté
- Menu Affichage > Thème… : thèmes de Textual avec contraste, choix retenu dans `interface.json` (0600).
- Détails de quarantaine : motifs courts, une ligne par indice (mesure, valeur, seuil), élément déclencheur surligné.
- Niveau de cumul affiché par l'écran principal, `status` et `health`.
- Réglages provisoires dans `filter-params` : `batch_size`, `batch_pause_ms`, `min_sample`.
- Tests : `test_quarantine_actions.py`, `test_report_e2e.py`.

### Modifié
- Aucun indice ne décide seul : bloc opaque et tracker local deviennent des indices.
- Niveau de cumul mesuré sur la répartition du nombre d'indices ; minimum 2.
- Barrière dégénérée (écart interquartile nul) : mesure « non mesurable ».
- Mise à jour : remise à zéro de la base (clé `filter_03303`) ; relais, réglages, identités et modération conservés.
- Rejugement du catalogue au premier démarrage.
- Filtre bayésien : vote quand son accord avec les décisions est démontré (intervalle de Wilson).
- Alphabet : texte en mojibake jugé sur le texte qu'il représente.
- Visée de 1 pour 1000 : affichée seulement.
- Corpus d'audit : K06 à K10, K15 à K17 et L08 attendus « catalogue ».

### Corrigé
- Quarantaine : « Réintégrer » répondait « Paramètres invalides ».
- Quarantaine : « Supprimer » et « Bannir » annonçaient un nombre d'identifiants, non d'événements.
- Suppression en quarantaine : l'événement pouvait rester dans la liste.

## [0.33.2] - 2026-12-12

### Ajouté
- `health` : contrôle de santé en lecture seule, un verdict et ses mesures.
- `health-schedule` : minuterie `vercinggtorix-health`, proposée à l'installation.
- Rotation des `relay-*.jsonl` : limite réglable, 20 Mio par défaut, trois générations compressées.
- `status` : ligne de santé. Interface : ligne « Santé » et Outils > Santé du système.

### Corrigé
- Installation : « Permission non accordée » à la mesure des seuils (`fs.protected_regular`).

## [0.33.1] - 2026-12-12

### Corrigé
- Build : tests `TestSearchServesOnlyVerifiedTitles` intermittents (verdict de test écrasé par le worker de facettes).

## [0.33.0] - 2026-12-12

### Ajouté
- Barre de menus : Fichier, Édition, Affichage, Catalogue, Publication, Modération, Identités, Outils, Aide ; F10, flèches, lettres soulignées, clic.
- Registre d'actions (`MENUS`, `GLOBAL_KEYS`) lu par la barre, les touches, l'aide et les tests ; `menu_problems` vérifie les conventions.
- Accès directs : modération, identités, outils, catalogue.
- Aide (F1), raccourcis clavier, À propos, écran Paramètres.
- Une entrée inapplicable reste active et donne la raison.
- `schedule` : choix 4, expression OnCalendar libre validée par `systemd-analyze`.

### Modifié
- Touches : F1 aide, F5 actualiser, F10 menus, Ctrl+N créer, Ctrl+O importer.
- Thème catppuccin-mocha ; boutons de modale à largeur propre.
- Maintenance réduite à l'entretien de la base.

## [0.32.6] - 2026-12-12

### Corrigé
- Seuils vides : couche statistique inactive, quarantaine à 0.
- Rejugement de toutes les annonces en base quand les seuils changent ; indices recalculés.
- `install` mesure les seuils s'il n'y en a aucun.
- Écran principal : compteurs d'alphabets séparés ; état du filtre statistique affiché.

## [0.32.5] - 2026-12-12

### Modifié
- `schedule` : « Continuer ? » répond oui par défaut.
- `status` : état de l'entretien automatique (actif, fréquence, prochain passage, dernière sauvegarde).
- `discover-check` : rapports non demandés (`since`) et rapports écartés par le filtre local en lignes distinctes.

## [0.32.4] - 2026-12-12

### Ajouté
- Base persistante de la découverte : relais et moniteurs, mesures, état, durées d'échec.
- Abandon d'un relais après n passes sans succès, n mesuré (barrière haute de Tukey).
- Clé de moniteur muette : avertissement et repli sur nostr.watch.

### Modifié
- Découverte de fond séquentielle : un moniteur et un relais à la fois, pause entre requêtes.
- `discover-check [N]` : contrôle rapide, 5 relais par défaut, progression, verdict chiffré.
- Menu `relays` : « Gérer les listes de relais ».
- `verifier-decouverte.py` lit `/etc/vercinggtorix/monitors`.

## [0.32.3] - 2026-12-12

### Ajouté
- Moniteurs annoncés (kind 10166) lus avec ceux de l'utilisateur et nostr.watch ; deux moniteurs requis par relais.
- Cause de l'échec de connexion dans l'historique, l'écran des relais et `discover-check`.

### Modifié
- Relais d'écriture du 10002 du moniteur interrogés en premier.
- Rapports 30166 lus par pages (`max_limit` NIP-11, 500 par défaut) avec `since` et fenêtre de fraîcheur de 24 h.
- Requête `#n = tor` quand Tor est réglé ; relais `.onion` candidats.
- Réglages provisoires dans `/etc/vercinggtorix/discovery-params`.
- Écran des relais renommé « État du système et relais ».

## [0.32.2] - 2026-12-12

### Ajouté
- Modération en trois cibles : auteur, événement, infohash ; résultat indépendant de l'ordre.
- Publication d'un événement sanctionné refusée.
- Gestion unifiée des six listes de relais (script et interface) ; opération root `relays`.
- Découverte NIP-66 en tâche de fond, activée par défaut, moniteur nostr.watch.
- `discover-check` : passe en lecture seule avec compte rendu.
- Découverte proposée à l'installation et à la mise à jour.

### Corrigé
- Correction du traitement des infohash hérités, du contrôle de structure et des sanctions en file.
- Relais injoignable : vocabulaire « non conforme à nos conditions de connexion ».

### Limites
- Découverte non testée sur des relais réels.
- « Mes uploads » liste encore une publication sanctionnée.
- Un candidat refusé laisse ce qu'il a déjà apporté.

## [0.32.1] - 2026-12-12

### Ajouté
- Modération par infohash au niveau 1, avant le contrôle de signature (`vcggtx_banned_hashes`).
- Interface : « Exclure ce torrent » (fiche) et « Exclure cet infohash » (registre).
- Liste de relais « Recherche (NIP-50) », vide par défaut.
- Relais : l'option 7 accepte une clé hexadécimale, un npub ou un nprofile.

### Modifié
- Relais par défaut du catalogue : nostr.data.haus, relay.ditto.pub, relay.dreamith.to.
- Découverte : seuil de volume NIP-35 dès un relais suivi.
- Menu `relays` : entrées « Libellé : état », aide en entrée h.

### Corrigé
- Torznab servait des torrents en quarantaine ou sans verdict.
- Exclusion d'un auteur : lecture d'une table supprimée.
- « Session éphémère » écrivait la clé de transport.
- Découverte : confirmations lues dans le mauvais fichier.
- Bulletin : date choisie non reportée dans le brouillon.
- Réinitialisation des exclusions : mesures « supprimer » conservées au registre.
- Droits du dossier de données modifiés par la découverte ; historique des relais en 0600.
- Build : tests de `./cmd/...` exécutés.

## [0.32.0] - 2026-12-12

### Ajouté
- `relays` : listes de relais de l'interface, valeurs par défaut marquées.
- Découverte NIP-66 facultative : entrées 6 et 7 de `relays`, commande `vcggtx discover`, moniteurs dans `/etc/vercinggtorix/monitors`.
- Spécialisation des relais annoncée (NIP-11) et observée, historique dans `relay-observations.jsonl`.
- Interface : option `--add-relay LISTE URL`.

### Modifié
- Signataire NIP-46 conservé par défaut ; réglage dans `config` > Identités, option 5.

### Corrigé
- Fermeture : « Déconnexion NIP-46 : ack ».

## [0.31.4] - 2026-12-12

### Ajouté
- Mes uploads : corbeille (consulter, restaurer, supprimer définitivement, vider) et colonne « État ».

### Modifié
- Clic sur un autre .torrent après un import : brouillon enregistré avant le changement de source.

### Corrigé
- Recherche : Entrée relance toujours la recherche.
- Import d'un .torrent : média retrouvé à côté du fichier ; désigner le média n'annule plus l'annonce.
- Boutons grisés sans explication : identités, quarantaine, agrégateur, fiche, Mes uploads, publication, pagination.

## [0.31.3] - 2026-12-12

### Ajouté
- Mes uploads : vue « Corbeille » en consultation, trace dans `corbeille.json`.

### Corrigé
- Publication : un clic dans l'arborescence annulait l'annonce et les champs.
- « Vérifier et publier » et « Republier les échecs » grisés sans explication.
- Import d'un .torrent : un message par cas d'erreur.
- Identité provisoire : avertissement avant déconnexion, changement ou fermeture.
- Mes uploads : annonce supprimée (NIP-09) toujours listée.

## [0.31.2] - 2026-12-12

### Modifié
- Menu `relays` : tableau aligné, états courts, causes en français.

### Corrigé
- Création d'un torrent : NFO devenu facultatif.
- Environnement Python illisible pour le compte de l'interface (droits de lecture).
- `build` dans un paquet de déploiement : message explicite.

## [0.31.1] - 2026-12-12

### Corrigé
- Build : `TestAnnouncementStoredOnce` « database is locked » (transaction lecture puis écriture).

## [0.31.0] - 2026-12-12

La mise à jour remet le catalogue à zéro.

### Ajouté
- Environnement Python de l'interface dans `/usr/local/lib/vercinggtorix/venv` (`requirements.txt` avec empreintes).
- Retrait proposé des paquets Python système des versions précédentes.
- Évaluation globale : `EventClues` relève tous les indices d'une annonce.
- Grandeurs mesurées : nombre de mots-clés, répétitions du tag le plus répété.
- `status` : part au-dessus de chaque seuil, taux de quarantaine, accord du filtre bayésien.
- Menu `relays` : annonces livrées, dernière connexion, durée d'indisponibilité, dernière erreur ; revue des relais morts.

### Modifié
- Seuils : barrière extérieure du boxplot ajusté seule.
- Medcouple calculé sans bibliothèque.
- Filtre bayésien : apprend des seules décisions de sécurité prises en quarantaine.

### Supprimé
- Règles fixes : mise à l'écart de 512 Kio, refus au-delà de 64 mots-clés, refus au-delà de 500 tags identiques.
- Dépendances `statsmodels`, numpy, scipy, pandas.

### Corrigé
- Quarantaine : « Réintégrer » refusé hors du motif « Motif SQL suspect ».
- `relays` : état « disconnected » après un changement.
- Suppression de la minuterie d'entretien effaçait `/usr/local/lib/vercinggtorix`.

### Limites
- Taux de quarantaine non borné par la visée de 1 pour 1000.
- Python 3.13 (Debian 13) seul vérifié.
- Non vérifié : systemd, apt réel, Textual, Tor, relais réels.

## [0.30.0] - 2026-12-12

### Ajouté
- Filtrage statistique en trois couches : structure, signaux par auteur et par contenu, filtre bayésien.
- Journal des messages de plus de 1 Mio abandonnés, consultable dans l'interface.
- Commande `fences` : recalcul immédiat des seuils.
- `vcggtx stats <base>` : valeurs sources des seuils, lecture seule.

### Modifié
- Mise à jour : catalogue remis à zéro, seuils mesurés sur l'ancien catalogue.
- Dépendance facultative `python3-statsmodels`.

### Limites
- Mise à l'écart au-delà de 512 Kio et refus au-delà de 64 mots-clés conservés provisoirement.
- Filtre bayésien sans apprentissage à l'installation.

## [0.29.14] - 2026-12-12

### Corrigé
- Affichage des émojis composés (UTS #51).

### Modifié
- Mise à jour : suppression proposée de l'ancienne copie des réglages de `/root/.config/vercinggtorix`.

## [0.29.13] - 2026-12-12

### Modifié
- Mise à jour : catalogue remis à zéro quelle que soit la version de départ (titres retouchés enregistrés jusqu'à la 0.29.11).

## [0.29.12] - 2026-12-12

### Modifié
- Titre enregistré tel que signé : plus de normalisation dans le nom du catalogue ni dans le lien.
- Plus de 64 mots-clés : annonce refusée comme spam et comptée (réglage `max_keywords`).
- Lien magnet : `xl` présent seulement si l'annonce porte un tag `size`.
- Écran de création : champ Description sous le titre.
- `selftest` : corpus v4 (121 cas).

### Corrigé
- Adresse IPv4 maquillée (forme courte, octal, hexadécimal) reconnue et refusée (C15).
- Cible locale avec point final ou nom sans domaine reconnue : quarantaine.
- Taille du lien magnet calculée à partir des fichiers (C18).

## [0.29.11] - 2026-12-12

### Supprimé
- Ajout de huit trackers publics aux annonces sans tracker.
- Tri des trackers par schéma, longueur ou forme.

### Modifié
- Trackers servis tels que publiés ; le filtre de sécurité les examine.

## [0.29.10] - 2026-12-12

La mise à jour remet le catalogue à zéro.

### Sécurité
- Lecture des messages de relais bornée (go-nostr : lecture illimitée en mémoire).
- Lien magnet reconstruit à partir de l'infohash, du titre, de la taille et des trackers valides.
- Suppressions NIP-09 d'annonces inconnues : auteur connu seulement, 1000 en attente par auteur (C3).
- Score de pertinence : 10 par auteur distinct (C4).
- Description : liens http et https seulement, `rel="noopener noreferrer nofollow"`, aucune image conservée.

### Modifié
- Taille : quarantaine de 512 Kio à 1 Mio ; refus au-delà.
- Remplissage (même ligne, DEFLATE sous 2 %, même tag plus de 500 fois) : refus motivé.
- Bloc de plus de 16 Kio sans espace : quarantaine.
- Trackers udp, http, https, ws, wss, `.onion` et `.i2p` acceptés ; refus pour motif malveillant seulement.
- Sens d'écriture : seuls U+202D et U+202E refusés.
- Motif SQL dans un titre : refus de niveau 2.
- Filtre d'alphabets avant les règles d'attaque (C8).
- Écran F7 « Refus par motif » : extrait de la valeur refusée.
- `selftest` : ATTENDU, OBTENU, VERDICT par cas ; récapitulatif par issue.

### Corrigé
- Recherche masquant les torrents en attente de contrôle (C5).
- Anciennes tables de rejets supprimées (C10) ; compteur d'alphabets borné (C7).
- « JavaScript: The Good Parts » pris pour un lien actif.

## [0.29.9] - 2026-12-12

### Ajouté
- Chaîne de filtrage ordonnée ; quarantaine unique.
- Description : Markdown converti (markdown-it), HTML nettoyé par liste d'autorisation (nh3).
- Vue d'ensemble : « Écartés (alphabets) » et « Refusés sans mise en base ».
- `selftest` : corpus de 39 cas.
- `audit` (root, lecture seule) : rapport par règle.
- `vcggtx --version`, `vcggtx selftest`, `vcggtx audit BASE`.

### Modifié
- Titre : normalisation NFC, caractères invisibles retirés.
- Mise à jour : catalogue remis à zéro ; relais, réglages, identités, alphabets et modération conservés.
- Réglages déjà définis non redemandés.
- Dépendances `python3-nh3` et `python3-html2text` vérifiées avant toute proposition.

## [0.29.8] - 2026-12-11

### Corrigé
- Quarantaine d'annonces ordinaires : limite de 64 Ko par valeur de tag supprimée.
- Caractères invisibles sans effet (U+FEFF, U+200E, U+200F, U+061C, U+200B, U+2060, U+00AD) ignorés.
- HTML de mise en forme et Markdown acceptés dans la description.
- Annonces en quarantaine pour ces motifs réexaminées au redémarrage.

## [0.29.7] - 2026-12-11

### Ajouté
- Adresse d'écoute au choix (installation et `configure`).

### Modifié
- Script, interface et module qBittorrent utilisent l'adresse configurée.
- Dépendances vérifiées avant toute question.

### Corrigé
- Adresse d'écoute IPv6 mal formée.

## [0.29.6] - 2026-12-11

### Modifié
- Premières connexions aux relais espacées de 2 s.
- Recherche des suppressions NIP-09 : une fois par heure et par relais.
- Journal : raison donnée par un relais qui ferme une souscription.
- Mise à jour depuis une version antérieure à la 0.29.5 : base remplacée, réglages, relais, identités et modération conservés.

### Corrigé
- Connexion aux relais : délai d'ouverture explicite (7 s insuffisantes avec Tor).
- Journal : proxy sans réponse distingué d'un refus du proxy.

## [0.29.5] - 2026-12-11

### Modifié
- Base : annonce conservée une fois, entière, signée et compressée (`vcggtx_details`).
- Annonces d'un alphabet non sélectionné : non mises en base, compteur seul.
- Événements de quarantaine compressés.
- Mise à jour : catalogue vidé puis reconstruit depuis les relais.
- Installation sans compte ordinaire : compte `vcgui` proposé.

### Ajouté
- Opération root fixe `alphabets`.
- Tests : `test_stored_event.py`, `test_rebuild.sh`.

### Corrigé
- Sauvegardes `moderation-*.db` antérieures à la 0.29.0 non reconnues.
- Entretien « reset » : annonces conservées non effacées.

## [0.29.4] - 2026-12-11

### Sécurité
- API locale réduite aux routes utilisées.
- Deux clés : lecture (`config.yaml`) et administration (`/etc/vercinggtorix/admin-key`, empreinte SHA-256 côté service).
- Tor sans repli : réglage absent ou illisible refuse toute connexion ; `off` explicite autorise le direct.
- Sauvegardes du script en 0600, dossier propriétaire root.
- Chaîne de paramètres absente du journal des requêtes.
- Vérifications de l'interface lancées sous le compte de l'interface ; fournisseur non root refusé.

### Corrigé
- Sauvegardes horodatées de l'entretien purgées.
- Suppressions NIP-09 sans tag `k` prises en compte.
- Facettes : mots courts ambigus comptés dans un tag, une extension ou la partie technique du nom.
- Version annoncée aux fournisseurs et noms d'archives alignés.
- Une seule vérification de signature par suppression NIP-09.

## [0.29.3] - 2026-12-11

### Sécurité
- Interface terminal jamais lancée en root.
- Tables de rejets bornées.
- Module qBittorrent écrit sous le compte qBittorrent.

### Modifié
- Liaison qBittorrent facultative, désactivée par défaut.
- Registre de modération lu en lecture seule.

## [0.29.2] - 2026-12-11

### Modifié
- Filtres alphabétiques appliqués à la quarantaine et aux bulletins.
- Rejets hors périmètre exclus du décompte.

## [0.29.1] - 2026-12-11

### Ajouté
- Copie JSON neutralisée depuis la fiche de quarantaine.

### Modifié
- Séparateurs ordinaires : plus de rejet à eux seuls.

## [0.29.0] - 2026-12-11

### Modifié
- Modération transactionnelle en direct : plus de redémarrage ni de sauvegarde complète par action.
- Fiche événement sécurisée ; source originale bornée.

## [0.28.9] - 2026-12-11

### Modifié
- F7 : panneau d'état, tableau des relais en français, actions regroupées.
- Actions inactives pendant l'opération seulement.

## [0.28.8] - 2026-12-11

- Modération : réactivation des boutons même en cas d’erreur d’actualisation, confirmation par boutons.
- Registre des exclusions et bannissements avec levée individuelle.
- Explications contextuelles des motifs de sécurité, pagination ajustée.

## [0.28.7] - 2026-12-11

- Quarantaine : sévérité contextualisée, extrait incriminé neutralisé et coloré, auteurs vérifiés.
- Modération locale avec sauvegarde, bannissement persistant, signalement NIP-56 explicite et exception SQL limitée.
- Recontrôle historique avec les règles mises à jour ; réévaluation des rejets à réception.

## [0.28.6] - 2026-12-11

- Quarantaine générale accessible depuis F7 uniquement ; F9 réservé aux rejets éditoriaux.
- Aucune dérogation éditoriale à un rejet du cache de sécurité moteur.
- Correction du suivi des relais dans le menu Maintenance.

## [0.28.5] - 2026-12-11

- Tableau de bord : total physique, torrents consultables, filtres alphabets, quarantaine et contrôles en attente, sans double comptage.
- Relais : collecte directe et étapes du parcours historique en nombres absolus, sans pourcentage trompeur.

## [0.28.4] - 2026-12-11

- Quarantaine générale indépendante du brouillon, alimentée par les résultats du moteur ; rejets éditoriaux séparés.
- Catalogue et agrégateur : exclusion des contrôles en attente, sélection des alphabets.
- Menu de configuration des modèles explicite ; rétention par défaut illimitée et purge quotidienne après sauvegarde.
- Intègre le correctif security-status et bilan de maintenance.

## [0.28.3] - 2026-12-11

- Le contrôle historique se termine avant l’ouverture de l’API ; maintenance avec arrêt/redémarrage.
- Masquage des entrées suspectes dans le catalogue et la recherche API.

## [0.28.2] - 2026-12-11

- Contrôle des métadonnées NIP-35 à réception, cache de sécurité des titres et rattrapage en arrière-plan.
- Neutralisation Unicode élargie, pagination des rejets, affichage des identifiants neutralisé.
- Commande security-maintain pour suivre et relancer le contrôle historique.

## [0.28.1] - 2026-12-11

- Quarantaine : couleurs de gravité, réintégration individuelle et révocation des exceptions par jour et motif.
- Contrôles de sécurité et exclusions maintenus ; identité éditrice inchangée.

## [0.28.0] - 2026-12-11

- Bilan exhaustif des candidats à l’agrégation : sélection et rejets par motif.
- Quarantaine locale persistante, examen individuel et exclusions éditoriales.
- Journal des ID et signatures invalides reçus par le moteur.

## [0.27.4] - 2026-12-11

- Identité éditrice indépendante de la session utilisateur, menu F9 dédié.
- Contrôles de conformité des entrées, exclusions et échappement Markdown renforcés.
- Vérification explicite de l’identifiant et de la signature à l’entrée du moteur.

## [0.27.3] - 2026-12-11

- Agrégateur : identité connectée par défaut, identité dédiée facultative,
  import ncryptsec et sauvegarde des identités provisoires.
- Filtre latin partagé avec le catalogue, configurable dans config,
  filtres de titre et exclusions supplémentaires.
- Aperçu Markdown distinct du brouillon, modèles personnalisables,
  titres courts et taille du brouillon indiquée.
- Libellé de connexion distante et largeur du nom dans le catalogue.

## [0.27.2] - 2026-12-11

- Agrégateur : corrige la collision entre la méthode lock et le verrou interne Textual.
- Catégories à cocher, sélection globale et refus de la sélection vide.
- Diagnostics d'erreurs internes sans variables locales ni messages bruts.
- Installation : changelog des versions concernées affiché avant confirmation de mise à jour.

## [0.27.1] - 2026-12-11

- Corrige le retour awaitable de dismiss dans les callbacks NIP-46 (QR, bunker, restauration et conservation).

## [0.27.0] - 2026-12-11

- Agrégateur expérimental F9 : bulletin NIP-23 quotidien UTC, catégories,
  dédoublonnage par infohash, magnet et références NIP-19.
- Identité dédiée NIP-49, édition et confirmation avant diffusion ;
  reprise des échecs sans journaliser les articles comme torrents.
- Mise à jour sans nouvelles questions de configuration ; accès explicite
  au module qBittorrent dans config.
- Collecte des notices Go Debian avec dédoublonnage et avertissements.

## Révision documentaire de 0.26.7

- Crédits, notice MIT originale, inventaire et provenance des dépendances, documentation de build et feuille de route.
- Intégration des notices dans les archives générées ; collecte des notices Go au build.
- Aucun changement fonctionnel de la TUI, du moteur ou de la configuration installée.

## [0.26.7] - 2026-12-11

- Import documentaire direct ; données techniques masquées par défaut et sorties isolées du formulaire.
- Trackers à cocher avec sélection globale.
- Choix et édition du NFO avant le calcul ; exclusion sans effacer le fichier original.
- Reprise persistante des publications partielles avec événement signé identique.
- Sauvegarde ncryptsec avec choix explicite de conservation locale ou en mémoire.

## [0.26.6] - 2026-12-10

- Proposition immédiate de sauvegarde NIP-49 de l’identité provisoire après publication, export ncryptsec et conservation locale optionnelle.
- Republication des relais non confirmés avec le même événement signé, depuis le formulaire de publication.

## [0.26.5] - 2026-12-10

- Installation : compteur d’attente API indépendant de la variable spéciale Bash `_`.

## [0.26.4] - 2026-12-10

- Brouillons explicites avant création, dialogues de conflit .torrent, aperçu NFO et conservation par défaut.

## [0.26.3] - 2026-12-10

- Tests automatiques des sources activées, accès public distingué de l’authentification, diagnostic HTTPS et résultat explicite.
- Menus de configuration : une option par ligne.

## [0.26.2] - 2026-12-10

- Validation des identifiants API avant activation ; TMDB clé v3 ou jeton.
- Catalogue consultable et progression historique en pourcentage.
- Aperçu des résultats documentaires avant import ; attente prolongée du moteur et aide des dépendances.

## [0.26.1] - 2026-12-10

- Correction du crash Textual à la sélection d’un média : mise à jour synchrone des catégories et notifications obsolètes ignorées.

## [0.26.0] - 2026-12-10

- Recherche documentaire interactive (8 fournisseurs), configuration des clés et analyse locale ffprobe/NFO.

## [0.25.3] - 2026-12-10

- Priorité aux catégories Newznab explicites, même générales, lors de la déduplication et migration des annonces enregistrées.
- Libellé 4010 harmonisé : Applications hors ISO.
- Protection contre une sous-catégorie résiduelle d’une autre famille.

## [0.25.2] - 2026-12-10

- Appairage QR : affichage plein terminal, adaptation aux dimensions, message si espace insuffisant, annulation Échap.

## [0.25.1] - 2026-12-10

- Destination .torrent personnalisée prioritaire pour fichiers et dossiers.
- Configuration : fusion des menus des identités locales et distantes persistantes.

## [0.25.0] - 2026-12-10

- Inventaire F8 des identités présentes, états réels et actions adaptées ; création éphémère séparée.

## [0.24.4] - 2026-12-10

- F8 affiche directement la session distante persistante dans la liste des identités, avec reconnexion sans phrase secrète.

## [0.24.3] - 2026-12-10

- Restauration automatique du signataire distant persistant au lancement, y compris les sessions déjà enregistrées ; aucun repli silencieux vers une identité éphémère.

## [0.24.2] - 2026-12-10

- La compilation affiche le SHA-256 de l’archive de déploiement et crée son fichier .sha256 vérifiable.

## [0.24.1] - 2026-12-10

- Suppression de la phrase secrète des sessions distantes NIP-46 ; conservation de la seule clé de transport dans publication.json (0600).
- Les anciennes sessions chiffrées nécessitent un nouvel appairage. La protection des identités locales NIP-49 est inchangée.

## [0.24.0] - 2026-12-10

- F8 : connexion et déconnexion depuis le catalogue ; déverrouillage des identités locales enregistrées.
- Barre de titre : profil Nostr vérifié (kind 0), identité locale ou distante et statut de connexion.

## [0.23.1] - 2026-12-10

- Connexion bunker/QR depuis la configuration : choix préalable du mode, enregistrement chiffré sans ouvrir l’interface pour une session persistante, avertissement avant ouverture pour une session éphémère.

## [0.23.0] - 2026-12-10

- Import de torrents publics v1 et reprise des brouillons de publication.
- NIP-46 unifié bunker/QR : changement de relais, authentification externe, logout et conservation chiffrée optionnelle.

## [0.12.6] - 2026-12-09

- La compilation génère un paquet de déploiement autonome, sans correctif source ni tests.
- Installation indépendante des fichiers de compilation sur la machine cible.

## [0.12.5] - 2026-12-09

- Manifeste SHA-256, attestation de compilation transférable et contrôle des copies installées.
- Refus avant installation d’un binaire absent ou incohérent ; aucune compilation sur la cible.

## [0.12.4] - 2026-12-09

- Indicateurs Catalogue et Relais Nostr distincts en haut du panneau de recherche.
- Tri compact à droite de la pagination et libellés simplifiés.

## [0.12.3] - 2026-12-09

- Registre persistant des événements exclus lors de l’assainissement ; filtrage lors de toute ingestion Nostr.
- Compteur et remise à zéro explicite des exclusions dans F10.

## [0.12.2] - 2026-12-09

- Aide contextuelle dynamique pour chaque opération du menu F10, avec conséquences et précautions.
- Terminologie française : index des filtres de recherche.

## [0.12.1] - 2026-12-09

- Isolation des événements du menu F10 et des widgets du catalogue ; protection des recherches avant montage.

## [0.12.0] - 2026-12-09

- Suivi du catalogue, des facettes et du parcours historique par relais.
- Menu F10 : sauvegarde, contrôle, reconstruction, réinitialisation, compactage et assainissement manuel.
- Aucune suppression automatique des torrents sans date NIP-35.

## [0.10.0] - 2026-12-08

- Pagination directe, choix de taille et affichage borné à 1000 lignes.
- Liens IMDb/TMDB à partir des identifiants explicites ; F7 copie la fiche.
- Conservation des identifiants NIP-35 reçus dans la base existante.

## [0.9.6] - 2026-12-08

- Copie du magnet par OSC 52 explicite vers le terminal de contrôle (Entrée et F2).

## [0.9.5] - 2026-12-08

- Correction des conflits d'unicité dans les triggers de facettes, y compris les bases existantes.
- Acquisition du verrou d'écriture avant la lecture des lots ; lots réduits à 100.
- Disponibilité des facettes dès que la couverture initiale est complète, sans attendre la vidange de la file des mises à jour.

## [0.9.4] - 2026-12-08

- Correction du nom de variable du parseur NIP-35 (te).

## [0.9.3] - 2026-12-08

- Correction de compilation : import de path/filepath pour la lecture des extensions.

## [0.9.2] - 2026-12-08

- Facettes intégrées à vcggtx, dans la base existante.
- Suppression des unités supplémentaires introduites en 0.9.0.
- Procédure build/install inchangée.

## [0.9.1] - 2026-12-07

- Conservation de la procédure build puis install via le menu existant.

## [0.9.0] - 2026-12-07

- Facettes persistantes SQLite, indexées en arrière-plan par un timer.
- Priorité aux métadonnées déjà indexées ; analyse des noms en complément.
- Catégories NIP-35 et recherche disponibles pendant la construction initiale.

## [0.8.0] - 2026-12-07

- Facettes dynamiques calculées à partir des annonces réellement indexées.
- Source, codecs vidéo et audio, format séparés ; valeur inconnue `---`.
- Sous-catégories complétées par les motifs présents dans les noms.
- Catalogue analysé une fois au lancement et sur F9 ; filtrage en mémoire.

## [0.7.0] - 2026-12-07

### Modifié

- Interface terminal : cinq listes déroulantes combinables et recherche
  intuitive par titre (mots partiels, casse et accents ignorés).
- Filtrage de toutes les pages candidates, avec pagination des résultats
  retenus ; réinitialisation par Ctrl+R.
- Année issue des métadonnées ou du nom ; langue et format détectés dans
  les noms, sans modification du service d'indexation.

## [0.6.0] - 2026-12-05

### Ajouté

- `backup` : sauvegarde de la base, service en marche, après contrôle
  d'intégrité.
- `maintain` : contrôle d'intégrité et compactage de la base.
- `schedule` : minuterie systemd de sauvegarde et d'entretien
  (`vercinggtorix-maintenance.timer`), proposée une fois par `install`.
- `install` migre une installation faite sous les anciens noms.

### Modifié

- Tout porte le nom du projet : service `vercinggtorix.service`,
  utilisateur système `vercinggtorix`, `/etc/vercinggtorix`,
  `/var/lib/vercinggtorix/vercinggtorix.db`. Seul le binaire s'appelle
  `vcggtx`. Lighthouse reste crédité comme logiciel d'origine.
- Fichiers renommés : `lighthouse.patch` en `vercinggtorix.patch`,
  `lighthouse.service` en `vercinggtorix.service`, `lighthouse.py` (module
  qBittorrent) en `vercinggtorix.py`, et l'interface terminal
  `vercinggtorix.py` en `vercinggtorix`.
- `vercinggtorix.patch` : configuration lue dans `/etc/vercinggtorix`.

## [0.5.0] - 2026-12-05

### Ajouté

- `lighthouse.patch` : le service repère les torrents dont le nom contient
  une lettre d'une écriture autre que latine (table `torrents_nonlatin`,
  remplie au démarrage pour l'existant puis à chaque nouvelle annonce).
  Le paramètre `latin=1` de `/api/search` et `/api/stats` les écarte des
  résultats et des compteurs. Ils restent en base.

### Modifié

- `vercinggtorix.py` : seuls les torrents au nom en alphabet latin sont
  affichés et comptés.

## [0.4.0] - 2026-12-05

### Ajouté

- `vercinggtorix.py` : interface terminal de recherche (Textual),
  installée sous le nom `vercinggtorix`. Catégories et sous-catégories
  présentes dans le catalogue, recherche, tri, copie du lien magnet dans
  le presse-papiers du terminal (OSC 52).
- `install` installe et met à jour l'interface ; `uninstall` propose de
  la supprimer. Si `python3-textual` manque, `install` propose de lancer
  `apt-get install python3-textual`.

## [0.3.1] - 2026-12-05

### Corrigé

- `install`, lors d'une mise à jour, ajoute sans question distincte les
  relais de la liste du script que l'installation n'a jamais reçus : ils
  sont annoncés avant la confirmation de la mise à jour. La 0.2.3 posait
  une question dont la réponse par défaut laissait la liste incomplète.
- Un relais retiré avec `relays` n'est pas rajouté par les mises à jour
  suivantes (`/etc/lighthouse/relays.merged`).

## [0.3.0] - 2026-12-05

### Ajouté

- `lighthouse.patch` : le classement lit aussi les identifiants NIP-35
  `tcat` (chemin de catégorie) et `newznab` (code de catégorie), que
  Lighthouse ignorait.
- `lighthouse.patch` : les torrents déjà en base sont reclassés quand une
  annonce les classe plus précisément, au fil du parcours de l'historique
  fait à chaque démarrage.

### Corrigé

- `lighthouse.patch` : une série annoncée avec les étiquettes `video` et
  `tv` était rangée dans les films.

## [0.2.3] - 2026-12-05

### Modifié

- Une seule liste de relais : les relais candidats retirés par la 0.2.2
  rejoignent les relais proposés par défaut à l'installation.
- `install`, lors d'une mise à jour, propose d'ajouter aux relais
  configurés ceux de cette liste qui n'y figurent pas.

## [0.2.2] - 2026-12-05

### Modifié

- `relays` : l'action `m` mesure tous les relais configurés.

### Supprimé

- `relays` : liste de relais candidats inscrite dans le script (action
  `c`). Il n'y a plus qu'une liste : celle des relais configurés.

## [0.2.1] - 2026-12-05

### Corrigé

- `lighthouse.patch` : une page d'historique restée sans réponse du
  relais (30 s) est redemandée jusqu'à quatre fois ; les annonces déjà
  reçues sont conservées.
- `lighthouse.patch` : un parcours d'historique interrompu reprend toutes
  les cinq minutes là où il s'est arrêté, tant que la connexion tient
  (régression de la 0.2.0 : il n'était relancé qu'après une coupure).

## [0.2.0] - 2026-12-05

### Ajouté

- `vercinggtorix.sh relays` : mesure, ajout et suppression de relais ;
  mesure d'une liste de relais candidats.
- `lighthouse.patch` : sous-commande `probe` (informations NIP-11,
  décompte NIP-45, échantillon des annonces récentes d'un relais).
- `install` propose de redémarrer qBittorrent et affiche l'état du
  service en fin d'installation.
- `install` met à jour une installation existante en conservant sa
  configuration, sa clé d'API, ses relais et son catalogue.
- `status` affiche l'état de chaque relais.

### Modifié

- Le binaire s'appelle `vcggtx` (auparavant `lighthouse`). Le service,
  l'utilisateur système, les dossiers et le module qBittorrent gardent
  le nom `lighthouse`.
- Le numéro de version est dans `VERSION.md` (auparavant `VERSION`).
- `configure` ne traite plus que le port et la clé d'API ; les relais se
  gèrent avec `relays`.
- README : la vérification de l'empreinte conditionne l'extraction.
- Toutes les suppressions du script désignent leur cible avec `${var:?}`.

### Corrigé

- `lighthouse.patch` : un relais injoignable au démarrage, ou dont la
  connexion tombait ensuite, n'était jamais réabonné. Chaque relais est
  maintenant surveillé : reconnexion, réabonnement, rattrapage des
  annonces publiées pendant la coupure.
- `lighthouse.patch` : une connexion perdue faisait tourner à vide la
  boucle de réception (canal fermé interrogé en continu).
- `lighthouse.patch` : une requête d'historique interrompue était prise
  pour la fin de l'historique.

## [0.1.0] - 2026-12-05

### Ajouté

- `vercinggtorix.sh` : script interactif de compilation, installation,
  configuration, état et désinstallation.
- Module de recherche qBittorrent interrogeant l'API Torznab locale.
- Unité systemd cloisonnée, utilisateur dédié.
- `lighthouse.patch` (sur le commit `4440a68` de bertho-zero/lighthouse) :
  récupération de l'historique complet des relais, page par page, avec
  test automatisé.

### Sécurité

- `lighthouse.patch` : suppression de `/api/auth/key` (clé d'API lisible
  sans authentification).
- `lighthouse.patch` : authentification exigée sur les routes de
  configuration initiale et d'identité Nostr.
- `lighthouse.patch` : suppression des en-têtes CORS et du middleware
  `RealIP` ; comparaison de la clé en temps constant ; clé acceptée dans
  l'en-tête `X-API-Key` ; écoute par défaut sur `127.0.0.1`.

## [0.11.0]
- Dates NIP-35 première/dernière publication et tris chronologiques globaux.
- Réindexation locale complète au premier démarrage après migration.
- Récupération des métadonnées historiques lors du backfill existant.
- Réutilisation des fichiers et identifiants IMDb conservés en base.

## [0.11.1]
- Une seule colonne de date, adaptée au tri.

## 0.13.0 — Module expérimental de publication
- F11 : assistant de création BitTorrent v1 et événement NIP-35.
- Trackers enregistrables, métadonnées NIP-35, NFO facultatif, choix des relais.
- Installateur : module facultatif et nak indépendant, téléchargement amd64 contrôlé.
- Signature provisoire, import de clés chiffrées et connexion à un signataire distant expérimentaux.
- Création d'identité persistante et QR NIP-46 non disponibles dans cette livraison.

## [0.13.1]
- F8 : publication ; F9 : gestion locale des identités chiffrées ; F11 libéré.
- Aucun changement au moteur d’indexation.

## [0.13.2]
- F8 et F9 restent dans Textual : explorateur, formulaire, aperçu et identités.
- Signature ncryptsec désactivée en attendant une interface sécurisée de saisie de la phrase secrète.

## [0.13.3]
- Raccourcis F1–F7, identités depuis la publication, navigation depuis le répertoire courant.
- Configuration publish des groupes de relais, progression et interruption du hachage.
- URL de fiche et import de description TVmaze pour séries IMDb.

## [0.13.4]
- Publication : listes de métadonnées issues du catalogue et règles de détection Scene, saisie manuelle prioritaire.

## [0.13.5]
- Navigateur : parent et racine.
- NIP-49 via libsodium, génération avec nak, signature avec clé déchiffrée transmise à son environnement enfant ; durée de conservation configurable (suppression à la prochaine lecture après expiration).

## [0.14.0]
- Gestion des trackers par ajout et suppression explicites.
- Identités nommées, export chiffré, expiration et session éphémère réutilisable.
- QR indisponible. Connexion au signataire distant expérimentale.

## [0.15.0]
- Publication : sous-catégorie facultative et précision libre, mots-clés séparés par des virgules sans dièse.
- Correction des hauteurs des barres de boutons ; confirmation dans une fenêtre dédiée.
- Progression de signature et d'envoi, rapport par relais et bilan explicite.

## [0.16.0]
- Préférence éphémère persistante ; création à l'ouverture, conservation de la même identité depuis la session.
- Menus de relais et actions du registre numérotés.
- Diagnostic des dépendances, proposition d'installation de libsodium et autotest local du fournisseur.
- Signature par invite masquée nak --prompt-sec, sans secret dans les arguments ni l'environnement.

## [0.16.1]
- Correction nak v0.22.3 : --prompt-sec est global et masqué dans l'aide. Utilisation avant event, validation fonctionnelle au lieu de recherche dans l'aide.
- Le pseudo-terminal envoie CR, conforme à go-tty v2.0.0.
- Validation indépendante de la génération et de la signature ; identité disponible même en cas d'échec de signature. Publication désactivée si le test échoue.

## [0.17.0]
- Respect des catégories Newznab explicites, même générales. Correction des annonces seules lors du parcours historique.
- Fiche torrent sur sélection, F2 conserve la copie rapide. Téléchargement via qBittorrent, export du vrai .torrent si métadonnées disponibles (infohash vérifié).
- Conservation des métadonnées originales lors du parcours des relais. Demande NIP-09 par le même auteur, remplacement par nouvelle annonce puis retrait de l'ancienne après acceptation.
- Indexation des demandes NIP-09 signées portant le tag k:2003, registre anti-réindexation par auteur et événement.

## [0.18.0]

- F6 : menu Publication, Mes uploads et Identités.
- Mes uploads : annonces de l’identité active, journal local des publications confirmées, fiche, magnet, gestion et mise en partage.
- Catalogue : étoile et magenta pour les annonces de l’identité active.
- Fiche : rubriques, description et fichiers séparés des identifiants.
- qBittorrent local : contrôle des empreintes des données et ajout arrêté, démarrage seulement après vérification confirmée.

## [0.18.1]
- Corrige la destination des fichiers .torrent : ~/torrents par défaut, configurable à l’installation, via publish (choix 9) et lors de la création.
- Création du dossier manquant avec les droits de l’utilisateur ; destination interne à la source autorisée si le fichier n’existe pas, écrite seulement après calcul des empreintes. Aucun écrasement.

## [0.19.0]

- Signataire distant Amber via URI bunker NIP-46 : connexion de session, vérification de l’identité par signature non publiée, validation cryptographique par nak verify, signature des annonces et demandes NIP-09.
- Connexion accessible depuis Identités ou publish choix 5. Aucune clé privée de l’identité importée ; clé de transport éphémère. URI et clé de transport uniquement dans l’environnement du processus nak, pas sur sa ligne de commande ni en configuration. Processus fermé au changement d’identité ou à la sortie.
- QR client indisponible avec nak 0.22.3.
- Destination : dossier de médias lui-même pour une sélection de dossier ; ~/torrents (ou dossier configuré) pour un média seul.

## [0.20.0]

- Appairage NIP-46 initié par le client : QR nostrconnect:// terminal, relais WSS configurable, jeton aléatoire à usage unique et vérification de l’auteur du signataire.
- Accessible depuis Identités > Connecter Amber > Appairage QR et publish choix 6.
- NIP-44 et signatures délégués à nak 0.22.3 ; abonnement WebSocket et corrélation des réponses dans l’interface.
- Dépendances facultatives python3-qrcode et python3-websocket proposées par l’installateur avec consentement.

## [0.20.1]

- Appairage Amber : relais par défaut relay.nip46.com, nrs.primal.net et auth.nostr1.com.
- Abonnement à plusieurs relais, exclusion des indisponibles, QR avec les relais confirmés uniquement et diagnostics par relais.
- NIP-42 : attente de l’acceptation d’AUTH, réémission du REQ ou de l’EVENT si auth-required ; refus définitifs conservés comme diagnostics.

## [0.21.0]

- Choix Tor à l'installation et à la configuration, proxy SOCKS5 existant
  configurable (127.0.0.1:9050 par défaut).
- Routage SOCKS5 du moteur Go et des opérations Nostr de l'interface,
  résolution distante et aucun repli direct.
- Vérification SOCKS5 avant enregistrement ; dépendances facultatives
  proposées uniquement avec consentement.

## [0.22.0]

- Menu de configuration centralisé `config` : identités, relais, dossiers,
  connexion, base de données ; choix numériques, conservation des préférences.
- Configuration des relais NIP-46, des trackers et de l'URL/utilisateur
  qBittorrent ; sélection facultative du dossier initial des médias.
- Tor : négociation SOCKS5 authentifiée stricte, identifiant d'isolation
  aléatoire par connexion, vérification TCP/SOCKS5/sortie Tor.
- Tests simulés Python et test Go du proxy intégré à la commande build.

## [0.22.1]

- Correction NIP-46 : fermeture des sockets entre demandes après l'appairage,
  reconnexion et réabonnement avant chaque signature, même identité de transport
  et même signataire. Les relais annoncés dans le QR sont conservés.
- En cas d'échec réseau, la session reste disponible pour une nouvelle tentative
  explicite ; pas de renvoi automatique d'une demande au résultat incertain.
- Régression simulée : appairage, fermeture des sockets, indisponibilité puis
  reprise de la signature sans changement de clé ni nouvel appairage.
- Refonte du README : prérequis, configuration, API et
  politique de distribution source/précompilée.
