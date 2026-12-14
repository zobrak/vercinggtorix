# Guides

Une tâche par section. Prérequis : installation faite ([TUTORIEL](TUTORIEL.md)). Valeurs exactes : [REFERENCE](REFERENCE.md). Raisons : [EXPLICATION](EXPLICATION.md).

## Compiler soi-même

Prérequis : paquets de compilation (voir REFERENCE, Compilation). Utilisateur normal, depuis le dossier source :

```bash
./vercinggtorix.sh build
```

Étapes de la commande : vérification de l'intégrité des sources, récupération du commit Lighthouse fixé, application du correctif, tests Go (dont SOCKS5), compilation, création de `vercinggtorix-VERSION-linux-ARCH.tar.gz`. Cette archive seule est transférée vers la cible, puis installée comme dans le tutoriel.

Utiliser une archive source vérifiée ou un arbre Git correspondant à une version identifiée. Voir [Compilation et distribution](../BUILD.md).

## Mettre à jour

> **Limite de la 0.33.8.** Ne pas lancer cette mise à jour depuis la 0.33.6. Une incompatibilité avec le module Python installé peut interrompre la migration après modification de la configuration. Consulter les [limites connues](../LIMITES.md) avant toute opération.

Pour les installations compatibles, effectuer les opérations suivantes dans le dossier du paquet de déploiement.

1. Sauvegarder (`./vercinggtorix.sh db backup`).
2. Extraire le nouveau paquet complet dans le dossier de déploiement, après vérification de son empreinte. Ne pas mélanger des fichiers de versions différentes.
3. En root : `./vercinggtorix.sh install`.

La mise à jour affiche le changelog des versions concernées avant confirmation, conserve normalement base, clé API et configurations, remplace les composants et redémarre le moteur. Un réglage déjà défini n'est jamais redemandé ; `config` le modifie. Quand une version change le format de la base ou les règles du filtre, la notice de version l'annonce (CHANGELOG.md). Une base d'une version antérieure à la 0.33.7 déclenche la migration de test (voir « Migrer sur bases vierges ») : nouvelles bases, anciennes conservées. Les paquets Python du système que les anciennes versions installaient sont proposés au retrait (`./vercinggtorix.sh config packages` repose la question).

Les correctifs de sécurité des bibliothèques Python arrivent par une nouvelle version, non par `apt upgrade`.

## Autoriser les opérations root de l'interface

L'interface n'a jamais les droits root. Chaque opération root est une commande fixe autorisée dans `/etc/sudoers.d/vercinggtorix`.

1. `./vercinggtorix.sh config`, rubrique 9 : choisir le compte de l'interface et autoriser les commandes sans mot de passe.
2. Sans autorisation sans mot de passe : `sudo -v` avant de lancer l'interface.

Le groupe `vercinggtorix` donne accès à la clé API : ne pas y mettre un compte non fiable.

## Rechercher, filtrer, trier

1. Ctrl+F, saisir la requête, Entrée.
2. Filtres : catégorie, sous-catégorie, année, langue, source, codecs, format.
3. F4 : critère de tri ; Affichage > Taille de page : taille des pages.
4. Édition > Réinitialiser : retirer les filtres.

## Agir sur plusieurs lignes

1. Espace coche la ligne du curseur ; Ctrl+A coche tout ; les boutons « Cocher la ligne », « Tout cocher », « Rien » font de même à la souris.
2. Lancer l'action : elle porte sur les lignes cochées, sinon sur la ligne du curseur.
3. Confirmer une seule fois pour le lot.

Catalogue : F2 copie les magnets cochés, un par ligne ; Modération > Exclure ce torrent exclut tous les infohash cochés.

## Publier un torrent

1. Fichier > Nouveau (Ctrl+N).
2. Choisir un fichier ou un dossier local. Le navigateur démarre dans le dossier de lancement, ou dans celui configuré.
3. Compléter titre, description, catégorie, sous-catégorie, mots-clés (séparés par des virgules, sans `#`), références média, trackers publics. L'inférence depuis les noms est heuristique : vérifier les valeurs.
4. Section NFO (source dossier) : consulter le fichier existant, puis le conserver, le remplacer ou l'exclure ; sans NFO, le générer, coller un texte ou continuer sans. Le choix précède le calcul.
5. Destination du .torrent : la configuration personnalisée l'emporte ; sans elle, le dossier source, ou `~/torrents` pour un fichier seul.
6. Calculer les empreintes, vérifier. Le calcul est interruptible (« Interrompre »). Le .torrent est écrit après le calcul des pièces.
7. Choisir l'identité, signer, publier après confirmation. Le résultat donne acceptations, erreurs et délais par relais.

Brouillons : enregistrés dans `~/.config/vercinggtorix/drafts` après création ou import et avant publication ; Publication > Mes torrents > Brouillons les reprend.

Recherche documentaire : Rechercher les métadonnées > catégorie, fournisseur, résultat ; Importer renseigne le formulaire ; le descriptif externe n'est importé que sur option explicite. Fournisseurs : `config`, rubrique 6.

## Importer un .torrent

1. Fichier > Ouvrir (Ctrl+O).
2. L'écran cherche le média à côté du fichier (noms et tailles) et le sélectionne.
3. Média introuvable : le désigner dans l'arborescence. L'annonce et les champs saisis sont conservés.

## Après une publication

- Identité provisoire : la sauvegarde de la clé en NIP-49 (`ncryptsec`) est proposée. Phrase secrète confirmée ; conservation locale facultative. Sans sauvegarde, la clé disparaît à la fermeture. Conserver séparément le `ncryptsec` et sa phrase secrète.
- Échec total ou partiel : « Republier les échecs » renvoie l'événement déjà signé aux relais non confirmés. Reprise après fermeture : Publication > Mes torrents > À republier. Aucune nouvelle signature.

## Gérer ses annonces

Publication > Mes torrents : Uploads, Gérer une annonce, À republier, Corbeille.

- Remplacer une annonce : publier une nouvelle annonce puis, après acceptation, demander le retrait de l'ancienne (NIP-09). Les relais ne garantissent pas la suppression ; les annonces d'autres auteurs ne sont pas retirées.
- Corbeille : consulter, restaurer, supprimer définitivement, vider. Restaurer remet l'annonce dans Uploads sans la republier ; la suppression NIP-09 déjà acceptée n'est pas défaite : Gérer > Publier le remplacement crée un nouvel événement.
- Mise en partage via qBittorrent (liaison activée) : le .torrent original et le dossier parent avec les médias présents sont requis ; noms, tailles et empreintes des pièces sont contrôlés ; le torrent est ajouté arrêté ; le partage démarre si la vérification à 100 % est observée, sinon contrôle manuel dans qBittorrent ; aucun média n'est déplacé.

## Gérer les identités

Fichier > Identités > Gérer (F8).

| Type | Fonctionnement |
|---|---|
| Éphémère | Clé nouvelle à chaque ouverture ; « Conserver cette session » la garde |
| Persistante | Génération ou import `ncryptsec1…` (NIP-49), phrase secrète, durée de conservation facultative |
| Session importée | Déchiffrement temporaire, aucune clé brute stockée |
| Signataire distant | Bunker NIP-46 ou QR Amber ; la clé du compte reste chez le signataire ; jeton et clé de transport éphémères |

F8 liste les identités locales enregistrées, la session distante enregistrée et la session active ; « Nouvelle éphémère » est une action distincte. La barre de titre affiche le statut, le nom du profil (`display_name`, puis `name`) ou l'identifiant public abrégé. La déconnexion explicite révoque la session distante, même persistante ; les identités locales chiffrées restent.

La connexion NIP-46 est conservée par défaut (réglage : `config` > Identités, option 5). Une session conservée est restaurée au démarrage, sans phrase secrète ; en cas d'échec, l'interface démarre déconnectée et F8 permet de réessayer. Un choix explicite d'identité locale désactive la restauration automatique jusqu'à une nouvelle restauration. La clé de transport est dans `publication.json` (0600) : un accès au compte système peut réutiliser l'autorisation du signataire. Une révocation non confirmée par un signataire ancien ou inaccessible : vérifier dans Amber.

## Connecter Amber par QR (sans bureau)

1. Fichier > Identités > Signataire distant… (ou `config`, rubrique Identités).
2. Choisir éphémère ou persistant (menu en ligne de commande : avant l'appairage).
3. Scanner le QR avec Amber ; autoriser la vérification initiale (non publiée) et les signatures nécessaires.
4. QR trop grand pour le terminal : agrandir la fenêtre ou réduire la police ; Échap annule.

Le QR est rendu en caractères Unicode/ANSI : ni X11, ni Wayland, ni navigateur, SSH possible. Seuls les abonnements confirmés figurent dans le QR. Erreur réseau : la session reste pour une nouvelle tentative sans rescanner ; si Amber a révoqué la session, refaire l'appairage. Aucune signature incertaine n'est renvoyée automatiquement.

## Publier le bulletin du jour

1. Publication > Agrégateur > Bulletin du jour (F9) : choisir le jour, cocher les catégories, « Générer le brouillon ».
2. Examiner et éditer le texte. Ne publier que les liens dont la diffusion est autorisée.
3. Identité signataire : celle de la session par défaut ; identité éditrice dédiée facultative (« Configurer l'identité éditrice » : création éphémère ou persistante, import `ncryptsec`, déverrouillage, export, retour à l'identité utilisateur). La clé éditrice ne remplace jamais la session utilisateur ; une clé persistante se déverrouille après chaque redémarrage.
4. Choisir les relais, confirmer l'aperçu Markdown.
5. Échec : Publication > Mes torrents > À republier.

« Examiner les rejets éditoriaux » liste les candidats écartés par motif ; ils peuvent être exclus des futurs bulletins ou réintégrés. Filtres du bulletin : titre contenant, mots exclus (séparés par des virgules) ; les filtres globaux (alphabets) s'appliquent automatiquement. Après une correction, ne pas republier une ancienne version du même jour.

## Migrer sur bases vierges

La commande `./vercinggtorix.sh db fresh` crée des bases vierges avec les privilèges root. Le script peut également déclencher cette migration automatiquement pour les schémas antérieurs à la 0.33.7. Voir les [limites de mise à jour](../LIMITES.md).

1. Le plan affiché liste ce qui est repris et ce qui ne l'est pas ; confirmation (non par défaut).
2. Le service s'arrête. Un dossier `/var/lib/vercinggtorix/test-AAAAMMJJ-HHMMSS/` reçoit un catalogue neuf (réglages, identités, alphabets, rétention, politique des rejets) et une base de sécurité neuve. Catalogue, quarantaine, sanctions, laissez-passer, statistiques, seuils et apprentissage ne sont pas repris : les événements auparavant bannis peuvent se présenter de nouveau et suivent la chaîne en vigueur.
3. Avant le démarrage, l'état du filtre bayésien est vérifié : celui d'une première installation (modèle vide, aucune sanction, aucune décision).
4. `config.yaml` pointe vers les nouveaux fichiers (`database: path`, `security_path`) ; relais configurés, clés et brouillons ne changent pas. Le service redémarre et relit les relais.

Les anciennes bases restent à leur place, inchangées et plus lues. La commande ne supprime pas les anciennes bases.

## Trier la quarantaine

Modération > Quarantaine (sécurité du catalogue).

1. Tri : gravité, puis auteur, date, titre (F4 ou « Trier »).
2. Sélectionner une ligne : motif, gravité, indices (mesure, valeur, seuil) et élément exact surligné dans la fiche de l'événement.
3. Réintégrer (faux positif ; une question demande à chaque fois si le filtre bayésien doit apprendre de cette décision : Oui, Non ou Annuler, sans valeur par défaut), supprimer, bannir (cases à cocher pour un lot) ; signalement NIP-56 : action distincte, explicite, signée avec l'identité connectée, auteurs vérifiés seulement.
4. Fiche : « Copier pour analyse » exporte un JSON ASCII neutralisé, sans envoi à un service externe.

Suppression et bannissement : locaux, persistants ; une sanction évince ce qu'elle vise des deux bases et de l'espace de l'utilisateur. Un torrent annoncé aussi par d'autres auteurs reste au catalogue sous le nom, la taille et la catégorie de leurs annonces. Si la purge est interrompue (arrêt de la machine, par exemple), les cibles restent masquées et la purge reprend au démarrage suivant du service ; vérifier : `journalctl -u vercinggtorix.service | grep reprise-purges` (`etat=OK`, ou `etat=ECHEC` avec la cause). Rejets automatiques : `./vercinggtorix.sh db rejects [--csv]` en extrait la liste (date, événement, auteur vérifié, règles). Corriger un rejet N3 : laissez-passer pour cet événement et cette règle seulement, sans apprentissage (écran non disponible dans cette version) :

```bash
printf '%s' '{"event":"<identifiant>","rule":"N3.terminal","justification":"<motif>","lift":false}' | sudo vercinggtorix --admin derogation
```

`"lift":true` retire le laissez-passer. Annuler l'apprentissage d'une décision : `printf '{"decision":N}' | sudo vercinggtorix --admin unlearn`.

## Traiter la quarantaine en lot

`triage-quarantaine.py` est désactivé depuis la 0.33.7 : il visait l'ancien schéma (quarantaine dans le catalogue). Il s'arrête sans rien écrire. Traitement par lot : cases à cocher de Modération > Quarantaine ; le choix d'apprentissage vaut pour tout le lot.

## Exclure un auteur, un événement ou un infohash

- Infohash : « Exclure ce torrent » dans la fiche, ou « Exclure cet infohash » dans le registre.
- Auteur ou événement : quarantaine.
- Lever : Modération > Registre ; les annonces reviennent par le parcours des relais.

## Gérer les relais et la découverte

`./vercinggtorix.sh relays` ou Fichier > Connexion > Relais : six listes (ajouter, retirer, rétablir les valeurs par défaut). Modifications root : opération fixe `relays`.

- Découverte : tâche de fond du service, activée par défaut (menu `relays` ou écran des relais : bouton à bascule).
- Propositions : l'écran montre statistiques, propositions et nombre réel de torrents apportés ; décision : ajouter à une liste ou refuser.
- Moniteurs : `relays`, entrée des moniteurs (fichier `/etc/vercinggtorix/monitors`) ; clés `npub`, `nprofile` ou hexadécimales.
- Contrôle : `./vercinggtorix.sh relays check [N]` lit les rapports des moniteurs (4 minutes au plus), teste N relais inconnus (5 par défaut, .onion d'abord), range les messages NOTICE dans le bilan et rend un verdict chiffré ; aucune écriture. Clé réglée sans rapport 30166 : lecture de nostr.watch à la place.
- Relire l'historique d'un relais : Fichier > Connexion > Relancer le parcours….

## Router par Tor

1. Fichier > Connexion > Tor, ou `config` > Connexion > Tor : adresse IP et port SOCKS5 (127.0.0.1:9050 par défaut).
2. Le contrôle teste TCP, SOCKS5 authentifié, sortie Tor. Échec : configuration précédente conservée.
3. Redémarrer l'interface.

Le proxy doit permettre l'isolation SOCKS (`IsolateSOCKSAuth`). Les identifiants distincts empêchent le partage de circuits ; ils ne garantissent pas des IP de sortie distinctes. L'API locale et le trafic BitTorrent ne passent pas par ce proxy : régler le client BitTorrent séparément. SOCKS5 n'est pas chiffré entre l'hôte et un proxy réseau : limiter l'écoute à un réseau de confiance.

## Choisir les alphabets

`config` > Catalogue et agrégateur > Alphabets autorisés (Latin par défaut). Les annonces d'un alphabet ajouté après coup reviennent en relisant l'historique : l'interface le propose au changement ; l'opération `history` (Outils > Base de données) le fait à tout moment. Retirer un alphabet masque les torrents déjà en base sans les supprimer. Le choix porte sur toute la prose d'une annonce (titre, nom, résumé, noms de fichiers, mots-clés, description) et s'applique au catalogue, à la recherche, à la fiche, à la quarantaine et au bulletin ; une fiche dont un texte sort des alphabets sélectionnés est refusée (« Fiche hors des alphabets sélectionnés. »).

## Entretenir la base

```bash
./vercinggtorix.sh status           # service, index, relais
./vercinggtorix.sh db backup        # sauvegarde vérifiée
./vercinggtorix.sh db maintain      # intégrité, compactage proposé
./vercinggtorix.sh health           # verdict et mesures, lecture seule
./vercinggtorix.sh health schedule  # planifie le contrôle et la rotation des journaux de relais
./vercinggtorix.sh schedule         # entretien automatique : jour, semaine, mois ou OnCalendar libre
./vercinggtorix.sh db fences        # recalcule les seuils du filtre
./vercinggtorix.sh security selftest
./vercinggtorix.sh db audit         # lecture seule
./vercinggtorix.sh db fresh         # migration de test sur bases vierges
```

`db backup` copie le catalogue et la base de sécurité (`security.sqlite3`) dans le dossier de sauvegarde.

Outils > Base de données (F7) : sauvegarde, contrôle, reconstruction des index, réindexation des filtres, relecture de l'historique, compactage, assainissement, exclusions, réinitialisation. Avant d'utiliser une opération destructive (`sanitize`, `reset`, `clear-exclusions`) : lire son aide dans l'écran, vérifier la sauvegarde. `sanitize` est manuel ; il exclut durablement les identifiants Nostr connus des entrées supprimées ; une entrée sans identifiant exploitable peut réapparaître. La reconstruction des index ne répare pas une corruption physique. Prévoir l'espace du compactage. Conserver des sauvegardes hors machine.

Diagnostic :

```bash
journalctl -u vercinggtorix.service -n 50 --no-pager
journalctl -u vercinggtorix-maintenance.service -n 20 --no-pager
systemctl list-timers vercinggtorix-maintenance.timer
```

`./vercinggtorix.sh uninstall` : suppression élément par élément, chaque suppression confirmée (non par défaut).

## Lier qBittorrent

Facultatif, désactivé par défaut.

1. `./vercinggtorix.sh config`, rubrique 7 : activer.
2. Module de recherche : écrit sous le compte qBittorrent, jamais par root ; un lien symbolique à son emplacement est refusé. Il apparaît sous « VercinGGtoriX (Nostr NIP-35) » ; un redémarrage de qBittorrent peut être nécessaire.
3. Liaison WebUI : la fiche ajoute le magnet par l'API WebUI ou exporte un .torrent quand le client a récupéré les métadonnées ; infohash vérifié, fichiers existants non écrasés.

Sans liaison, la fiche copie le magnet. Le mot de passe qBittorrent est saisi à l'action, jamais mémorisé.

## Changer le thème

Affichage > Thème… : thème choisi mémorisé dans `~/.config/vercinggtorix/interface.json`. Défaut : catppuccin-mocha.

## Exporter des listes

Outils > Exporter… : quarantaine, rejets éditoriaux, registre de modération, attaques refusées, catalogue ; CSV (formules neutralisées, CWE-1236) ou JSON ; fichier neuf en mode 0600, jamais d'écrasement.
