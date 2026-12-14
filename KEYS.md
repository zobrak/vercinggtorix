# Clés de signature de VercinGGtoriX

## Attestation du mainteneur

Je soussigné ZobraK, mainteneur du [projet VercinGGtoriX](https://github.com/zobrak/vercinggtorix), atteste contrôler les deux clés OpenPGP identifiées ci-dessous. J’ai certifié l’identité OpenPGP de VercinGGtoriX avec ma clé principale ZobraK.

Je signe mes commits et les tags de version avec mon identité ZobraK. Pour les distributions officielles, la signature du projet porte sur le fichier de sommes SHA-256 qui identifie chaque archive couverte.

Les deux signatures détachées de cette attestation portent sur le même fichier `KEYS.md`, octet pour octet. Elles attestent le contrôle des deux sous-clés de signature à la date des signatures.

## Empreintes OpenPGP

### [ZobraK](keys/zobrak.asc) · github@zobrak.net

| Usage | Empreinte complète | Expiration |
|---|---|---|
| Clé principale et certification | `FC0B 21FA A208 1AD8 76B6 DC43 3C77 7717 1C02 9D32` | 13 décembre 2029 |
| Signature des commits, des tags et de cette attestation | `F257 39E4 48E0 A706 7090 9B41 DA74 1FB0 C7B1 CED2` | 14 décembre 2027 |

### [VercinGGtoriX](keys/vercinggtorix.asc) · vercinggtorix@zobrak.net

| Usage | Empreinte complète | Expiration |
|---|---|---|
| Clé principale du projet | `B142 A13B 0190 D3AB 2DD5 C5A9 AC72 8934 DC5F 01E0` | 13 décembre 2029 |
| Signature des distributions et de cette attestation | `FDE4 09EE 0EBD E3BD 11A6 5410 8726 B5DB 1271 872B` | 14 décembre 2027 |

Les exports publics contiennent aussi des sous-clés de chiffrement, marquées `[E]`. Elles ne servent pas à vérifier les signatures.

## Identités Nostr

J’atteste que les clés publiques Nostr suivantes identifient le mainteneur et le projet.

### ZobraK · mainteneur

`npub1veex2xjl2f5k9zrk0eh3l7arn6m69w6ede2hdavgnsfap90ts4mscrwca6`

[Preuve GitHub de ZobraK](https://gist.github.com/zobrak/c42961cb9a26e960abb8aff11825763c)

### VercinGGtoriX · compte officiel du projet

`npub1kh665wz34t6zz4gep8s8nsz49zww3q5fvkrlqfhe9ukzw2ah38assf8dy0`

[Preuve GitHub de VercinGGtoriX](https://gist.github.com/zobrak/77d5d6d9aae8c9505b29b7073d73a8fb)

Pour vérifier le lien selon la [NIP-39](https://github.com/nostr-protocol/nips/blob/master/39.md), vérifier que le profil signé par chaque clé Nostr contient une balise `i` associant `github:zobrak` à l’identifiant du Gist correspondant. Vérifier ensuite que le compte GitHub `zobrak` a publié ce Gist et que celui-ci contient la même clé publique Nostr.

Les signatures OpenPGP couvrent les deux clés publiques Nostr inscrites ici. Le contenu des profils et des Gists peut évoluer indépendamment de cette attestation.

## Vérifier la chaîne de confiance

Exécuter les commandes depuis la racine du dépôt avec GnuPG 2.4 disposant de l’option [`--assert-signer`](https://manpages.debian.org/trixie/gpg/gpg.1.en.html).

### 1. Authentifier les clés

Avant d’accorder sa confiance au projet, comparer l’empreinte complète de la clé principale ZobraK à une copie déjà authentifiée ou la confirmer auprès du mainteneur par un canal indépendant. Une personne capable de remplacer tout le dépôt pourrait aussi remplacer ce document, les clés et les signatures ensemble.

```sh
gpg --show-keys --with-subkey-fingerprint keys/zobrak.asc keys/vercinggtorix.asc
```

Vérifier les identités, les empreintes et les dates de validité. En cas de divergence, interrompre la vérification.

### 2. Contrôler la certification du projet

Les commandes suivantes ajoutent les clés publiques au trousseau local et conservent la certification tierce.

```sh
gpg --import keys/zobrak.asc
gpg --import-options no-self-sigs-only --import keys/vercinggtorix.asc
gpg --keyid-format long --check-sigs B142A13B0190D3AB2DD5C5A9AC728934DC5F01E0
```

Sous l’identité VercinGGtoriX, rechercher la ligne `sig!` de ZobraK portant l’identifiant `3C7777171C029D32`. Le point d’exclamation indique une signature valide. L’identifiant affiché dans cette ligne sert au repérage. La confiance repose sur l’empreinte complète vérifiée à l’étape précédente.

### 3. Vérifier les deux signatures de cette attestation

Utiliser le fichier original, sans conversion des fins de ligne ni copie depuis une page HTML.

```sh
gpg --assert-signer F25739E448E0A70670909B41DA741FB0C7B1CED2 --verify keys/KEYS.md.zobrak.asc KEYS.md
gpg --assert-signer FDE409EE0EBDE3BD11A654108726B5DB1271872B --verify keys/KEYS.md.vercinggtorix.asc KEYS.md
```

Les deux commandes doivent réussir. Une signature manquante ou invalide laisse l’attestation incomplète.

## Vérifier une distribution

Placer l’archive, son fichier `.sha256` et la signature `.sha256.asc` dans un même dossier. Dans cet exemple pour Linux amd64, remplacer `VERSION` par le numéro de la distribution. Vérifier d’abord la signature du manifeste. Contrôler ensuite le contenu de l’archive.

```sh
gpg --assert-signer FDE409EE0EBDE3BD11A654108726B5DB1271872B --verify vercinggtorix-VERSION-linux-amd64.tar.gz.sha256.asc vercinggtorix-VERSION-linux-amd64.tar.gz.sha256 &&
sha256sum --strict --check vercinggtorix-VERSION-linux-amd64.tar.gz.sha256
```

Avant extraction, vérifier que le fichier annoncé comme conforme est bien l’archive choisie. Pour une archive source, utiliser les noms correspondants et son propre manifeste signé.

## Renouvellement et révocation

Les empreintes ci-dessus identifient les clés de cette édition. Avant de vérifier une nouvelle distribution, récupérer les certificats publics à jour et vérifier les éventuelles révocations. Une copie ancienne peut omettre une révocation récente.

Une nouvelle sous-clé de publication doit être rattachée à la clé principale du projet et son empreinte annoncée dans une nouvelle attestation signée. Une signature de contribution ne confère aucun droit de publication. En cas de compromission d’une clé principale, suspendre la confiance et authentifier sa remplaçante par un canal indépendant.
