# Crédits et provenance

- VercinGGtoriX contributors (2026) : interface terminal, installation,
  intégration qBittorrent, correctifs moteur et publication. GPL-3.0-or-later.
- Lighthouse Contributors (2025) : moteur d'origine sous MIT.
  [Amont utilisé par le build](https://github.com/bertho-zero/lighthouse) ;
  [commit de référence](https://github.com/bertho-zero/lighthouse/tree/4440a6811a3b5575f2a27f0e00851c1fc26c954c).
  Le copyright et le texte original sont conservés dans
  [LICENSES/Lighthouse-MIT.txt](LICENSES/Lighthouse-MIT.txt).
- [go-nostr contributors](https://github.com/nbd-wtf/go-nostr) :
  bibliothèque Nostr v0.37.5 (MIT), adaptée pour le transport SOCKS5.
- [nak](https://github.com/fiatjaf/nak/tree/v0.22.3),
  [Textual](https://github.com/Textualize/textual),
  [Rich](https://github.com/Textualize/rich),
  [libsodium](https://github.com/jedisct1/libsodium),
  [qBittorrent](https://github.com/qbittorrent/qBittorrent),
  [Tor](https://www.torproject.org/) : outils et bibliothèques externes.
- [Nostr NIPs](https://github.com/nostr-protocol/nips) :
  spécifications du protocole, notamment NIP-09, 35, 46, 49.
- Les autres dépendances restent attribuées à leurs auteurs respectifs ;
  voir [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Aucune affiliation, approbation ni contribution personnelle non vérifiée
n'est revendiquée.

## Bibliothèques Python de l'interface (0.31.0)

Elles ne sont pas redistribuées dans cette archive : l'installateur les
télécharge de pypi.org dans un environnement à part, aux versions et
empreintes de `requirements.txt` : textual 8.2.8, rich 15.0.0,
markdown-it-py 4.3.0, mdit-py-plugins 0.7.0, linkify-it-py 2.2.0, mdurl 0.1.2,
pygments 2.21.0, platformdirs 4.14.10, typing-extensions 4.16.0, nh3 0.3.8,
html2text 2025.4.15, qrcode 8.2, websocket-client 1.9.2. Chacune reste sous sa
propre licence, publiée sur sa page pypi.org.
