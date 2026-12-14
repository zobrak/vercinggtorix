# Composants tiers et licences

Le programme est distribué sous GPL-3.0-or-later. Les composants tiers
conservent leurs licences propres. MIT est compatible avec GPLv3, sous
réserve de conserver les notices originales. Voir la
[liste des licences GNU](https://www.gnu.org/licenses/license-list.html).

## Moteur Go

Déclarations directes après application du patch au go.mod de Lighthouse
(commit 4440a6811a3b5575f2a27f0e00851c1fc26c954c) :

| Module | Version | Source de vérification |
|---|---|---|
| github.com/go-chi/chi/v5 | v5.1.0 | https://pkg.go.dev/github.com/go-chi/chi/v5@v5.1.0 |
| github.com/gobwas/ws | v1.4.0 | MIT — https://pkg.go.dev/github.com/gobwas/ws@v1.4.0 |
| github.com/jackpal/bencode-go | v1.0.2 | https://pkg.go.dev/github.com/jackpal/bencode-go@v1.0.2 |
| github.com/mattn/go-sqlite3 | v1.14.24 | https://pkg.go.dev/github.com/mattn/go-sqlite3@v1.14.24 |
| github.com/nbd-wtf/go-nostr | v0.37.5 | MIT — https://pkg.go.dev/github.com/nbd-wtf/go-nostr@v0.37.5/libsecp256k1 |
| github.com/rs/zerolog | v1.33.0 | https://pkg.go.dev/github.com/rs/zerolog@v1.33.0 |
| github.com/spf13/viper | v1.19.0 | https://pkg.go.dev/github.com/spf13/viper@v1.19.0 |

Le module go-nostr est modifié localement par le script de build.
Ne pas confondre avec [fiatjaf.com/nostr](https://pkg.go.dev/fiatjaf.com/nostr?tab=licenses),
sous Unlicense, non utilisé dans cette version.

La liste ci-dessus ne vaut pas inventaire exhaustif du binaire.
Le build collecte les notices des modules effectivement importés et
de la bibliothèque standard Go dans LICENSES/generated, et enregistre
les versions. La présence d'un fichier de licence ne constitue pas un
audit juridique ; vérifier notamment les notices imbriquées, les fichiers
C (SQLite), les bibliothèques système et les obligations de source.

## Composants externes (non incorporés dans l'archive source)

Python, Textual, Rich, websocket-client, qrcode, libsodium, nak, Tor,
qBittorrent, ffprobe et outils GNU/systemd sont installés séparément.
Leurs versions locales et licences doivent être vérifiées sur la cible ;
pour les paquets Debian, consulter /usr/share/doc/<paquet>/copyright.
Le téléchargement optionnel de nak ne change pas sa licence.
Ne pas redistribuer son binaire sans vérifier ses propres obligations.

## Métadonnées

Les licences logicielles ne couvrent pas les données récupérées.
Consulter les conditions propres à chaque fournisseur avant de republier
des descriptions, illustrations ou données, même dans un catalogue gratuit.

| Fournisseur | Documentation / conditions |
|---|---|
| TMDB | https://developer.themoviedb.org/docs/faq |
| OMDb | https://www.omdbapi.com/ |
| TVmaze | https://www.tvmaze.com/api |
| MusicBrainz | https://musicbrainz.org/doc/About/Data_License |
| Open Library | https://openlibrary.org/developers/api |
| Google Books | https://developers.google.com/books/terms |
| GitHub | https://docs.github.com/en/site-policy/github-terms/github-terms-of-service |
| Wikidata | https://www.wikidata.org/wiki/Wikidata:Licensing |

L'accès à une API n'autorise pas automatiquement la republication.
Les droits des tiers sur les illustrations, textes et contenus restent
applicables. L'import de descriptif reste facultatif. En vue d'un
agrégateur public, conserver la provenance et vérifier les droits avant
d'utiliser les données enrichies.

## Statut de l'audit

Lighthouse : notice originale vérifiée et incluse. go-nostr : licence MIT
identifiée pour la version utilisée ; texte original à collecter au build.
Dépendances transitives et compatibilité effective : à vérifier sur la
sortie d'une compilation réelle. Aucune certification de conformité
globale ni autorisation de diffusion publique n'est revendiquée.
