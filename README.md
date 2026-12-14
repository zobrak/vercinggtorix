# VercinGGtoriX

VercinGGtoriX permet de rechercher, consulter et publier des annonces de torrents sur Nostr depuis un terminal. Ce guide concerne la version 0.33.8 pour Debian 13 amd64 avec systemd.

Le moteur s’appuie sur [Lighthouse](https://github.com/bertho-zero/lighthouse) pour indexer localement les événements NIP-35 (kind 2003). Une recherche dans le catalogue ne nécessite aucun téléchargement de fichier. La publication utilise une identité Nostr pour signer l’annonce.

## Documentation

| Besoin | Page | Type |
|---|---|---|
| Installer et lancer une première recherche | [docs/TUTORIEL.md](docs/TUTORIEL.md) | Tutoriel |
| Accomplir une tâche (publier, relais, Tor, modération, entretien) | [docs/GUIDES.md](docs/GUIDES.md) | Guides |
| Retrouver un fait (commandes, menus, touches, API, emplacements, valeurs) | [docs/REFERENCE.md](docs/REFERENCE.md) | Référence |
| Comprendre le modèle et les mesures | [Livre blanc](docs/EXPLICATION.md) | Conception |
| Architecture, modules, flux de données | [Architecture](docs/ARCHITECTURE.md) | Conception |
| Interroger le catalogue par HTTP ou Torznab | [API locale](docs/REFERENCE.md#api-locale) | Référence |
| Codes des événements de sortie | [docs/EVENTS.md](docs/EVENTS.md) | Référence |
| Options de l'interface | `man -l docs/vercinggtorix.1` | Référence |
| Commandes du script | `man -l docs/vercinggtorix.sh.8`, `./vercinggtorix.sh --help` | Référence |
| Construire depuis les sources | [BUILD.md](BUILD.md) | Guide |
| Historique des versions | [CHANGELOG.md](CHANGELOG.md) | Historique |
| Compatibilité et limites connues | [LIMITES.md](LIMITES.md) | Référence |

## Première installation

Un seul ordinateur suffit pour héberger le catalogue et ouvrir l’interface. Par défaut, l’API écoute sur la boucle locale. L’intégration avec qBittorrent est facultative. Les adresses du réseau d’exemple sont fictives.

Pour une mise à jour, consulter les [limites de compatibilité](LIMITES.md). Pour une installation neuve, utiliser le paquet de déploiement Linux extrait. Depuis les sources, [compiler le paquet](BUILD.md) au préalable.

```bash
apt install python3 python3-venv ca-certificates     # root
./vercinggtorix.sh install                           # root, depuis le dossier extrait
vercinggtorix                                        # compte de l'interface
```

Détail et vérifications : [docs/TUTORIEL.md](docs/TUTORIEL.md).

## Assistance

Pour signaler une anomalie, indiquer la version, les étapes de reproduction, le résultat attendu et le résultat observé. Remplacer les données locales par des valeurs fictives avant de partager un extrait de journal. Ne jamais joindre de fichier de configuration contenant des clés.

## Licences

GPL-3.0-or-later ([LICENSE](LICENSE)). Lighthouse : MIT ([LICENSES/Lighthouse-MIT.txt](LICENSES/Lighthouse-MIT.txt)). Dépendances : [CREDITS.md](CREDITS.md), [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
