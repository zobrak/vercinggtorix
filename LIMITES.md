# Compatibilité et limites de la version 0.33.8

## Installation

- Le paquet cible Debian 13 sur amd64 avec systemd. La construction requiert les outils décrits dans BUILD.md.
- La migration depuis la 0.33.6 échoue si le programme charge l’ancien module Python dépourvu de `security`. Un échec ne garantit pas la restauration de la configuration. Cette version ne convient pas à cette mise à jour.
- Lors d’une mise à jour, la nouvelle unité peut démarrer avant le remplacement de l’interface. La reprise des purges au premier démarrage n’est alors pas garantie.
- L’autotest dépend de `nh3` et `html2text`. En présence d’une autre installation, il peut utiliser des composants déjà installés. Son succès seul ne prouve donc pas que le paquet est autonome.

## Restitution

- L’interface échappe les caractères C1 tolérés. L’API JSON, Torznab et les sorties `table` et `kv` peuvent les restituer tels quels. Les clients doivent neutraliser les caractères de contrôle avant l’affichage dans un terminal.
- Le contrôle des destinations locales intervient sans résolution DNS. Un nom public peut désigner une adresse privée.
- La commande `db fresh` crée de nouvelles bases. Elle ne reconstruit pas un catalogue existant. La commande `db rebuild` est absente.
