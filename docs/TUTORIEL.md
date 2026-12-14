# Tutoriel : de l'archive à la première recherche

Ce tutoriel décrit une première installation sur une machine Debian 13 amd64 utilisant systemd. Il faut un accès administrateur pour installer le service. Pour les autres opérations, voir les [guides](GUIDES.md) et la [référence](REFERENCE.md).

## 1. Prérequis

En root :

```bash
apt install python3 python3-venv ca-certificates
```

Vérification : `python3 --version` affiche une version 3 ; `python3 -c "import venv"` ne produit aucune erreur.

## 2. Vérifier et extraire l'archive

Archive de déploiement : `vercinggtorix-VERSION-linux-amd64.tar.gz`, avec l'empreinte publiée par le mainteneur.

```bash
printf '%s  %s\n' 'EMPREINTE_PUBLIEE' 'vercinggtorix-VERSION-linux-amd64.tar.gz' | sha256sum -c - &&
mkdir vercinggtorix &&
tar -xzf vercinggtorix-VERSION-linux-amd64.tar.gz -C vercinggtorix
```

`EMPREINTE_PUBLIEE` : à remplacer par la valeur officielle. Sans archive précompilée : [Compiler soi-même](GUIDES.md#compiler-soi-même).

Résultat attendu : `vercinggtorix-VERSION-linux-amd64.tar.gz: OK`, puis un dossier `vercinggtorix/`.

## 3. Installer

En root, depuis le nouveau dossier `vercinggtorix/` :

```bash
./vercinggtorix.sh install
```

L'installateur vérifie le manifeste, la version et le binaire, puis pose des questions : Entrée accepte la valeur par défaut. Il crée le compte de service, l'environnement Python, le service et le compte de l'interface.

Vérifications :

```bash
vercinggtorix --version
systemctl is-active vercinggtorix.service
curl --noproxy '*' http://127.0.0.1:9999/health
```

Résultat attendu : la version, `active`, une réponse de santé du moteur.

## 4. Lancer l'interface

Avec le compte de l'interface choisi à l'installation (ou en root, qui bascule vers ce compte) :

```bash
vercinggtorix
```

L'appartenance au groupe `vercinggtorix` prend effet à la prochaine ouverture de session. Le service doit être en marche.

## 5. Attendre le premier parcours

La durée de la première indexation dépend du nombre de relais et du volume d’annonces. Suivre la progression dans la barre supérieure de l’interface ou avec `./vercinggtorix.sh status` (root).

## 6. Rechercher et copier un magnet

1. Ctrl+F, saisir un terme, Entrée.
2. Flèches : choisir une ligne.
3. Entrée : ouvrir la fiche du torrent.
4. F2 : copier le magnet.

Le magnet copié est collé dans le client BitTorrent de son choix.

## 7. Suite

| Besoin | Page |
|---|---|
| Publier un torrent | [GUIDES](GUIDES.md#publier-un-torrent) |
| Régler Tor | [GUIDES](GUIDES.md#router-par-tor) |
| Comprendre le filtrage | [EXPLICATION](EXPLICATION.md#filtrage) |
| Touches, menus, commandes | [REFERENCE](REFERENCE.md) |
