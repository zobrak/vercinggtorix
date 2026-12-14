# Livre blanc de VercinGGtoriX

Ce document présente le modèle de données, la chaîne de filtrage et les limites des mesures. Les [guides](GUIDES.md) décrivent les opérations courantes. La [référence](REFERENCE.md) détaille les paramètres et l’API.

## Objet

VercinGGtoriX indexe les annonces de torrents Nostr de kind 2003 (NIP-35), les rend consultables localement et permet de créer, signer et publier de nouvelles annonces. Aucun environnement graphique n'est nécessaire, y compris pour l'appairage QR avec Amber par SSH. Le moteur repose sur [Lighthouse](https://github.com/bertho-zero/lighthouse) (MIT, commit 4440a68), compilé avec un correctif propre au projet. Aucune donnée BitTorrent ne transite : partage et téléchargement relèvent d'un client tel que qBittorrent.

Une annonce décrit une ressource. Sa présence sur un relais ne garantit ni la disponibilité des fichiers ni l’existence de pairs actifs. L’indexation et la consultation fonctionnent indépendamment de tout transfert de fichiers.

Fonctions : catalogue SQLite avec recherche plein texte et filtres dynamiques ; parcours historique des relais avec reconnexion ; fiche détaillée ; création de torrents et annonces NIP-35 ; identités éphémères, NIP-49 et signataire NIP-46 ; gestion des annonces propres (NIP-09) ; Tor facultatif ; sauvegardes, compactage, exclusions persistantes ; modération et quarantaine ; bulletin quotidien NIP-23.

## Architecture

| Composant | Fonction |
|---|---|
| `vcggtx` | Moteur Go : indexation Nostr, SQLite, serveur HTTP local |
| `vercinggtorix` | Interface Python/Textual : affichage seul (écrans, touches, menus) |
| `vercinggtorix_core/` | Cœur sans Textual ni Rich : base, opérations root, réglages, filtres d'affichage, identités, publication, registre d'actions |
| `vercinggtorix_platform/` | Presse-papiers, fichiers, liens du terminal, derrière une interface remplaçable |
| `vercinggtorix_cli/` | Menus interactifs de la ligne de commande (`config`) |
| `vercinggtorix.py` | Module de recherche qBittorrent facultatif |
| `vercinggtorix.sh` | Compilation, installation, configuration, entretien |
| `nak` | Fournisseur facultatif de clés et de signatures |

Le cœur porte toutes les requêtes SQL, les opérations root (liste fixe, `sudo`, jamais de shell), les règles et le registre d'actions (identifiant, libellé, raccourci, motif d'indisponibilité). L'affichage n'en contient aucune : un test échoue si le cœur importe Textual, ou si l'affichage contient une requête, un `sudo` ou un sous-processus. Une interface de bureau peut se brancher sur le même cœur. Les valeurs réglables se lisent par `config.NOM` au moment de l'appel, jamais par `from config import NOM`. Le contrôle du code (`check_code.py`) exige annotations et docstrings.

L'interface web de Lighthouse n'est pas distribuée. L'API écoute sur la boucle locale ; hors boucle locale, elle reste en HTTP non chiffré et la clé de lecture circule en clair.

## Interface sans droits root

L'interface tourne sous un compte ordinaire. Les actions root sont une liste fixe de commandes `vercinggtorix --admin OPÉRATION`, autorisées une à une dans sudoers, sans argument libre : les paramètres passent par l'entrée standard et sont contrôlés à nouveau par root. Un compromis du compte de l'interface ne donne donc pas un shell root. La lecture de la base par un non-root exige le service en marche.

## Filtrage

### Principe

**Neutralité éditoriale.** Le catalogue sépare les contrôles d’admission et la présentation. Une donnée sans usage immédiat peut rester dans l’événement. Les règles de sécurité et de modération, puis les préférences locales, déterminent sa destination. Une fois l’annonce admise, les enrichissements portent sur des données dérivées et préservent les octets signés.

Tout flux reçu du réseau est hostile par défaut : une signature valide relie un événement à sa clé, elle ne garantit pas l'innocuité des données. Chaque règle définit les conditions dans lesquelles une menace est caractérisée (rejet), suspectée (quarantaine) ou écartée (catalogue). Une mesure statistique atypique est une observation : sa signification dépend de la menace recherchée. Aucune quantité universelle d'indices ne commande l'admission, la quarantaine ou le rejet. Le corpus de recette vérifie les règles ; il ne fixe pas la politique. Le taux de quarantaine est un indicateur d'efficacité, jamais un critère.

### Verdict à l'entrée

Le verdict est calculé une fois, avant tout stockage, et n'est jamais recalculé : ni un changement de seuils, de règles ou de modèle, ni l'entretien ne déplacent, rejettent ou font apprendre le stock. Une nouvelle réception suit les règles du moment.

| Niveau | Rôle | Effet |
|---|---|---|
| N0 | Lecture bornée (1 Mio) | Abandon de réception ; ni verdict ni sanction |
| N1 | Sanctions de l'utilisateur : auteur, événement, infohash | Arrêt avant la signature ; une base illisible arrête aussi (refus par défaut) |
| N2 | Conformité et admissibilité : identifiant, signature, structure, UTF-8, iframe, tracker visant une destination locale, élément actif, URI data:, SQL dans un nom | Rejet ; compté pour le relais, l'auteur n'étant pas mis en cause |
| N3 | Sécurité : règles par champ, motifs de doute, mesures | Rejet, quarantaine ou catalogue selon l'effet de chaque règle |
| Préférences | Alphabets (toute la prose de l'annonce), rétention ; après N3, avant stockage, pour les deux destinations | Hors préférences : rejet sans conservation, compteur seul ; l'événement signé n'est jamais modifié |

Un rejet technique ou statistique ne crée jamais de sanction N1. Sa répétition ne lui donne aucune autorité supplémentaire.

### Effets en vigueur

- Rejet N2 : iframe (voir ci-dessous), tracker visant une destination locale, UTF-8 invalide, élément actif caractérisé et URI `data:` portant des données, motif SQL dans un nom.
- Rejet N3 : séquence de contrôle du terminal, caractère de contrôle interdit, inversion forcée du sens (Trojan Source), remplissage.
- Quarantaine : écritures mélangées dans un mot.
- Observation tracée, sans effet sur la destination : date antérieure à 2001, grandeurs hors norme (taille, description, titre, bloc sans espace, mots-clés, tag répété, date dans le futur), paramètre de redirection dans un lien.

**Iframe.** Le contrôle N2 rejette tout événement contenant une iframe, même si le client sait neutraliser le contenu lors de son affichage.

**Contenu actif (motifs 4 et 7).** Est actif ce qu'un moteur de rendu HTML ou Markdown interpréterait : éléments `script`, `object`, `embed`, `applet`, `math`, `form`, `input`, `button`, `link`, `meta`, `base`, `style`, `frame`, `frameset` ; tout attribut gestionnaire d'événement (`on…`) ; style exécutant du code (`expression(`, `behavior:`, `-moz-binding`) ; schéma dangereux en position de lien (attribut, lien ou image Markdown, lien automatique, définition de référence, valeur de tag qui est une URI) : `javascript`, `vbscript`, `file` (liste de markdown-it), `ms-msdt`, `ms-officecmd`, `search-ms`, `search` (gestionnaires du système exploités). Le schéma est lu comme un navigateur le lit : entités décodées, échappements Markdown retirés, tabulations et retours ligne supprimés (WHATWG URL). Sont admis : la mention documentaire (dans du code Markdown ou en entités ; schéma nommé en prose), la référence à une illustration, HTML et Markdown compris, quel que soit le champ, les liens `http`, `https`, `nostr`, `magnet`, `mailto`, et les protocoles simplement non pris en charge ; leur admission n'ajoute aucune fonction. Une URI `data:` portant des données (type de média ou `;base64` suivi de la virgule) est rejetée dans tout champ. La longueur d'une suite sans espace n'est plus un critère de sécurité : elle reste une mesure. Les noms et chemins gardent la règle stricte de la 0.33.6 (`script`, `iframe`, `object`, `embed`, `svg`, `javascript:`, `vbscript:` même cités), sans l'image.

Les descriptions peuvent citer une balise isolée sans attribut, sans fermeture et sans balise suivante. Cette exception ne couvre ni les noms et chemins, ni les balises `style` et `iframe`. Hors noms et chemins, l’interface neutralise le SVG incorporé à l’affichage. Les scripts, gestionnaires d’événements et liens dangereux qu’il contient entraînent un rejet. Si N2 et N3 s’appliquent, N2 prime.

### Mesure plutôt que réglage

Les seuils statistiques viennent de la répartition mesurée sur le catalogue : boxplot ajusté de Hubert et Vandervieren, robuste aux distributions asymétriques ; medcouple calculé par sa définition sur un échantillon régulier de la série triée. Une grandeur presque constante (écart interquartile nul) n'est pas mesurable : aucun seuil, donc aucune observation. Sur une base vierge, la couche statistique est inactive. Comme les seuils dépendent des données du catalogue, une modification progressive de leur distribution peut influencer le filtrage.

### Filtre bayésien

Il distingue apprentissage et décision. Il apprend des sanctions de l'utilisateur (« abus ») et des réintégrations depuis la quarantaine, pour lesquelles l'utilisateur choisit à chaque fois d'apprendre ou non, sans valeur par défaut. Un laissez-passer n'apprend rien. Une contribution par décision, jamais deux ; il n'apprend jamais son propre vote ; un apprentissage ne déclenche aucune nouvelle inspection du catalogue. Son avis est enregistré à chaque passage (score) et comparé aux décisions ultérieures ; il n'a pas d'effet sur le verdict : le rejet probabiliste n'est pas activé. Au démarrage, le modèle est vide (aucun exemple livré).

La table `vcggtx_learning` associe chaque contribution à une décision unique et réversible. Les contributions ont le même poids. Le score du modèle ne modifie aucun verdict.

### Descriptions

Une description est un document : sa mise en forme est neutralisée à l'affichage par une bibliothèque (nh3, liste d'autorisation ; html2text pour la mise en page ; filtre du terminal). Les contenus non fiables sont rendus en texte littéral neutralisé, jamais comme Markdown, HTML ou codes de terminal ; aucune ressource n'est chargée. À l'admission, une iframe, un élément actif ou une URI `data:` rejettent l'événement, indépendamment de cette neutralisation ; une illustration distante est admise et jamais chargée. Les contrôles C1 tolérés (U+0080 à U+008F, U+0091 à U+0097, U+0099, U+009A : mojibake) sont affichés sous forme échappée.

### Limites

Les limites du filtre ne constituent pas une garantie contre les dénis de service réseau ou les bogues du terminal. Un nom public qui se résout vers une adresse locale n'est pas détecté (aucune résolution à l'admission). Les sorties API, Torznab et les rendus `table`/`kv` du script n'échappent pas les contrôles C1 tolérés. La détection du contenu actif n'utilise pas d'analyseur HTML complet (choix motivé par CVE-2024-45338 sur la version de `golang.org/x/net` du graphe) : un balisage malformé au-delà des tolérances usuelles des navigateurs peut lui échapper ; la neutralisation à l'affichage reste la seconde barrière. Les raccourcisseurs d'adresses ne sont pas reconnus. Le mojibake de cyrillique (lettres latines Ð, Ñ) est vu comme du latin par le filtre d'alphabets.

## Modération

Trois cibles indépendantes (auteur, événement, infohash) pour qu'une sanction vise exactement ce qu'elle nomme. Une sanction évince ce qu'elle vise des deux bases et de l'espace de l'utilisateur (files de publication, brouillons, journal des annonces propres) ; elle est vérifiée au premier envoi et à chaque reprise. Toute sanction se lève depuis l'historique, qui ne garde que ce qui identifie l'objet et permet la levée : conserver le contenu d'un objet banni reviendrait à l'héberger. La quarantaine garde l'événement entier, car l'étude de l'attaque l'exige. Signalements émis (NIP-56) : jamais automatiques. Signalements reçus : seuil de plusieurs auteurs distincts, isolés seulement pour illegal et malware, aucune action automatique ; objectif : modération efficace au regard de la loi sans céder à l'intimidation ni aux vengeances.

## Stockage

Deux bases : le catalogue (annonces admises, index, facettes) et la base de sécurité (sanctions, décisions, traces, quarantaine, apprentissage), inaccessible aux requêtes du catalogue. Un événement complet compressé, stocké une fois, sert à tout : index léger, fiche enrichie par l'événement d'origine. Rien n'est sacrifié, rien n'est gaspillé. SQLite est conservé (PostgreSQL écarté : réécriture de la couche de données et démon à administrer). Alphabets non sélectionnés : non stockés, compteur seul ; un alphabet ajouté après coup demande la relecture de l'historique.

## Découverte de relais

Principe : découvrir des relais qu'on ne connaît pas, sans urgence ni agressivité envers le réseau. Tâche de fond du service, activée par défaut, séquentielle (un moniteur puis un relais à la fois, pause entre deux requêtes) ; une passe peut durer plusieurs heures. Elle utilise les connexions que l'indexeur tient déjà ; Tor n'est jamais contourné.

Étapes :

1. nostr.watch est un point de départ. Les moniteurs qui s'annoncent (kind 10166) sur les relais connus sont lus aussi, sans validation, 20 au plus par passe. Un relais n'est candidat que si au moins deux moniteurs le signalent. La fréquence retenue pour espacer les passes est la médiane des fréquences annoncées.
2. La liste de relais du moniteur (kind 10002, NIP-65) fournit ses relais d'écriture (4 au plus), interrogés en premier comme sources.
3. Les rapports (kind 30166, un par relais surveillé) sont lus auprès de ces sources puis de chaque connexion de l'indexeur. Pages de la taille acceptée (`max_limit` NIP-11, 500 à défaut, 1000 au plus) ; avec Tor réglé, requête `#n = tor` en plus (NIP-66 range les .onion sous le tag `n`) ; `#n = i2p` viendra avec I2P.
4. Le client ignore les rapports dont l’âge dépasse la fenêtre de fraîcheur. Le champ `frequency` indique la fréquence de publication du moniteur.
5. Seules les adresses absentes des listes sont candidates, gardées telles que publiées (chemin compris) ; les relais .onion (`ws://`) y figurent.
6. Un candidat est testé par la même connexion que le service : répond-il, sert-il du NIP-35 ? Sans réponse : « non conforme à nos conditions de connexion pour cette fois », avec la cause (hôte injoignable par Tor, connexion refusée, certificat, délai…) ; nouveau test à la passe suivante.
7. Un candidat servant du NIP-35 est suivi par l'indexeur ; ses annonces passent par la chaîne de filtrage. L'utilisateur voit statistiques, propositions et nombre réel de torrents apportés, et décide.

Un relais n'est jamais écarté au premier test : il cesse d'être interrogé après n passes consécutives sans succès, n étant mesuré (barrière haute de Tukey, Q3 + 1,5 × l'écart interquartile, des durées d'échec des relais revenus). Tant que moins de 20 reprises sont connues, n n'existe pas et rien n'est abandonné. Une fiche NIP-11 exigeant authentification ou paiement écarte d'emblée (lecture sans l'un ni l'autre). Un moniteur trouvé par son annonce suit la même règle. Ce qu'un relais a fait cataloguer reste jusqu'à l'expiration de la rétention : seules les sanctions par auteur, événement ou infohash retirent des annonces.

Sources de la spécification NIP-66 : kinds 30166 et 10166, `frequency`, `timeout`, tag `n`, « les clients ne doivent pas exiger les 30166 », « ne pas se fier à une seule source ». La spécification ne prescrit rien pour la réception : lecture du 10002 (modèle outbox), fenêtre de fraîcheur et espacement d'après `frequency` sont des déductions.

Le retrait d’un relais candidat conserve les annonces déjà reçues. La lecture de l’historique sollicite au maximum trois relais simultanément.

## Tor

Aucune connexion directe quand Tor est réglé, jamais de contournement : un relais qui refuse Tor est constaté, non contourné. L'identifiant d'isolation de 256 bits par connexion évite le partage de circuits entre relais. L'absence ou l'illisibilité du fichier de proxy refuse toute connexion plutôt que de passer en direct.

## Sécurité du modèle

- Une annonce NIP-35 publie noms, chemins, métadonnées et trackers : ne publier que ce dont la diffusion est autorisée. Date, nombre de pairs et annonce ne prouvent ni l'authenticité ni la disponibilité du contenu.
- Clés persistantes chiffrées NIP-49. Signature locale par le terminal de contrôle de nak (`--prompt-sec`), pas par les arguments ni l'environnement. Le transport NIP-46 utilise des variables de processus temporaires, lisibles par un processus privilégié ou du même UID. La mémoire Python n'est pas garantie effacée. L'expiration d'une identité n'efface pas de façon sécurisée les anciennes sauvegardes.
- La clé API est un secret d'administration ; l'API n'est pas destinée à une exposition publique ni à un reverse proxy.
- Deux clés (lecture, administration). Le service ne connaît que l'empreinte de la clé d'administration : ni le fichier de configuration ni un service compromis ne la révèlent. Les routes héritées de Lighthouse sont supprimées (404).
- Une annonce kind 2003 n'est pas modifiable en place (l'identifiant dépend du contenu signé) : remplacement = nouvelle annonce puis demande NIP-09, non garantie par les relais.
- Les événements historiques absents des relais ne sont pas reconstituables. Le classement automatique est heuristique.
- Les tests de reconnexion avec Amber reposent sur une simulation. La compatibilité peut varier selon la version du client.
- Distribution publique : fournir le code source correspondant au binaire (correctifs, script de build, dépendances selon leurs licences), les notices de licences tierces, les empreintes SHA-256 et idéalement une signature du manifeste externe. Le manifeste interne ne protège pas d'un paquet remplacé en entier.

## Bulletin

NIP-23 (kind 30023, Markdown) : le titre est lié à l'annonce originale NIP-19, un lien magnet est fourni. Le moteur vérifie l'identifiant et la signature des événements reçus ; le bulletin écarte les entrées exclues, les titres à caractères de contrôle ou de formatage invisibles, les titres trop longs et les champs numériques invalides ; les liens sont construits à partir d'identifiants hexadécimaux, les titres sont échappés. Les clients exclusivement kind 1 ne rendent pas le bulletin. Le rendu des magnets et des liens Nostr dépend du lecteur. Ces contrôles ne garantissent ni la disponibilité ni la sûreté des fichiers.

## Licences

VercinGGtoriX : GPL-3.0-or-later ([LICENSE](../LICENSE)). Lighthouse : MIT. Les dépendances conservent leurs licences : [CREDITS](../CREDITS.md), [THIRD_PARTY_NOTICES](../THIRD_PARTY_NOTICES.md). Historique : [CHANGELOG](../CHANGELOG.md) ; [limites de la version](../LIMITES.md).

## Données de test et interprétation

Les mesures suivantes proviennent d’essais sur une machine de test. Elles caractérisent les échantillons observés. Les résultats peuvent varier selon les relais interrogés, la date de collecte et les règles d’admission.

| Mesure | Population observée | Résultat |
|---|---|---|
| Nombre de mots-clés par annonce | 33 624 annonces déjà admises, version 0.29.11 | 33 601 avec au plus 5 mots-clés (99,93 %), 23 avec 6 à 16 (0,07 %), aucune au-delà |
| Fraîcheur des rapports de surveillance | 2 598 rapports | 1 984 périmés, âge médian d’environ 307 jours |
| Compression de listes et de descriptions | Textes du catalogue de test | Taille après compression comprise entre 7 % et 20 % de la taille initiale |
| Compression de cas synthétiques | Cas L03 à L07 du corpus, DEFLATE au niveau le plus rapide | 24,7 % pour une description variée de 300 Ko, 0,44 % à 0,79 % pour les textes répétitifs |

L’échantillon du catalogue exclut les annonces déjà rejetées. Il ne permet donc pas d’estimer la fréquence des rejets ni de déduire une limite universelle de mots-clés. La fraîcheur des rapports décrit la surveillance des relais, sans indiquer la disponibilité des fichiers.
