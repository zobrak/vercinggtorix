# Compilation et distribution

Cible : Debian 13, Go (minimum déclaré 1.23.0, toolchain suggérée
go1.24.1 par l'amont), GCC et libc6-dev, Git, Python 3.
Le build conserve la configuration actuelle de Go ; reproduction
bit à bit non garantie.

Sources :
- Lighthouse, commit 4440a6811a3b5575f2a27f0e00851c1fc26c954c.
- vercinggtorix.patch, contrôlé via SOURCE.sha256.
- Modification de go-nostr v0.37.5 incluse dans vercinggtorix.sh.
- go.mod et go.sum issus du commit et du patch.

```bash
sha256sum --strict -c SHA256SUMS
./vercinggtorix.sh build
```

Le script vérifie les sources, récupère les modules, applique le patch,
teste le transport et le moteur, compile avec CGO et FTS5, puis produit
le paquet de déploiement. Il collecte également les notices des modules
importés. Le manifeste contrôle l'intégrité, pas l'identité de l'éditeur.

Documentation Go : https://go.dev/ref/mod ; https://go.dev/doc/toolchain.

Avant toute diffusion publique du binaire, archiver et rendre accessible
le source correspondant complet (arbre amont modifié, remplacement
go-nostr, dépendances requises, scripts de build, notices), vérifier
les licences du graphe réellement lié et publier les empreintes signées.
Le paquet source n'est pas à lui seul cette archive autonome.
Ne pas présumer que des URL vers des dépôts externes suffisent.
