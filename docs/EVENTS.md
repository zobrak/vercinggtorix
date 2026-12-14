# Événements de sortie

Fichier généré par `python3 vercinggtorix_core/events.py doc` : ne pas modifier à la main.

Chaque sortie du programme est une suite d'événements portant un code stable. Rendus :
`--sortie table` (défaut, tableaux alignés), `--sortie kv` (une ligne `CODE champ=valeur` par événement),
`--sortie json` (un objet JSON par ligne). Les événements `ERR.*` et ceux d'avancement vont sur le flux d'erreur.

## Codes

| Code | Flux | Sens | Champs |
|---|---|---|---|
| `SANTE.CTRL` | sortie | un contrôle de santé | etat, controle, valeur, limite |
| `SANTE.VERDICT` | sortie | verdict de santé : OK, ALERTE ou ECHEC, date du relevé | etat, echecs, alertes, releve |
| `SANTE.AUCUN` | sortie | aucun contrôle de santé enregistré | - |
| `OP.ETAPE` | sortie | une étape d'opération (état : OK, ECHEC, IGNORE, ABANDON) | operation, etape, etat, detail |
| `OP.PLAN` | sortie | une action prévue, montrée avant la confirmation | operation, action, cible |
| `OP.BILAN` | sortie | fin d'une opération (état : OK, ECHEC, ABANDON) | operation, etat, detail |
| `SONDE.RELAIS` | sortie | mesure d'un relais : NIP-11, connexion, volume de torrents, échantillon | relais, nip11, cause_nip11, nom, logiciel, version, nips, max_limit, auth, paiement, ecritures_restreintes, conditions, connexion, ms, cause, annonces, echantillon, demandes, cause_echantillon, plus_recent, plus_ancien, editeurs |
| `SELFTEST.CAS` | sortie | un cas de l'autotest (verdict : CONFORME ou ÉCART) | n, cas, attendu, obtenu, verdict, motif_attendu, nom_attendu, nom_obtenu |
| `SELFTEST.ISSUE` | sortie | nombre de cas par issue obtenue | issue, cas, conformes |
| `SELFTEST.BILAN` | sortie | bilan de l'autotest | executes, sautes, conformes, ecarts |
| `AUDIT.RESUME` | sortie | audit en lecture seule : annonces et noms relus | base, annonces, noms |
| `AUDIT.MOTIF` | sortie | entrées que les règles actuelles refusent, par motif | nombre, motif, exemples |
| `AUDIT.BILAN` | sortie | bilan de l'audit | refuses, melanges |
| `ETAT.SERVICE` | sortie | état du service et adresse d'écoute | etat, ecoute |
| `ETAT.CATALOGUE` | sortie | nombre de torrents indexés | torrents |
| `ETAT.ENTRETIEN` | sortie | entretien automatique : état, fréquence, prochain passage, dernière sauvegarde | etat, frequence, prochain, sauvegarde |
| `FILTRE.SEUIL` | sortie | un seuil statistique mesuré sur le catalogue | metrique, seuil, au_dessus, echantillon, requis, medcouple, mesure_le |
| `FILTRE.QUARANTAINE` | sortie | annonces en quarantaine sur le total (pour mille ; visée 1) | retenus, total, pour_mille, visee |
| `FILTRE.BAYES` | sortie | état du filtre bayésien et décisions apprises | etat, reintegres, rejets, compares, necessaires, accord, manque |
| `FILTRE.INSUFFISANT` | sortie | mesure impossible : pas assez d'annonces | mesure, annonces, requis |
| `FILTRE.RECALCUL` | sortie | seuils recalculés sur le catalogue | seuils, annonces |
| `SECURITE.BILAN` | sortie | bilan du contrôle de sécurité du catalogue | catalogue, controles, conformes, suspects, non_controles, file, complet |
| `SECURITE.MOTIF` | sortie | annonces suspectes par motif | motif, nombre |
| `SECURITE.SERVICE` | sortie | service et API lors du bilan | service, api |
| `FILTRE.REJET` | sortie | un rejet automatique (événement, auteur, règles de rejet du passage) | date, evenement, auteur, indices |
| `FILTRE.REJETS` | sortie | nombre de rejets automatiques et de lignes affichées (le reste : rejects --csv) | total, affiches |
| `FILTRE.GROS` | sortie | lignes du journal des messages de plus de 1 Mio | lignes |
| `MESSAGES.TROPGROS` | sortie | messages de plus de 1 Mio abandonnés, par relais | relais, nombre |
| `RELAIS.VIA` | sortie | chemin de connexion des relais : Tor ou connexion directe | via |
| `RELAIS.ETAT` | sortie | un relais du catalogue : état, volume, dernière réussite, panne | relais, etat, annonces, reussie, panne, essais, cause |
| `RELAIS.ERREUR` | sortie | texte brut de la dernière erreur d'un relais | relais, texte |
| `RELAIS.LISTE` | sortie | un relais d'une liste de l'interface (origine : réglée ou défaut) | liste, origine, relais |
| `DECOUV.RESUME` | sortie | état de la découverte NIP-66 | etat, derniere_passe, prochaine_passe, moniteurs, candidats, testes, nouveaux |
| `DECOUV.ERREUR` | sortie | dernière erreur de la découverte | cause |
| `DECOUV.MONITEUR` | sortie | un moniteur NIP-66 lu | moniteur, rapports, frais, inconnus, relais_10002, frequence_s |
| `DECOUV.SOURCE` | sortie | un relais source de rapports | source, rapports |
| `DECOUV.BASE` | sortie | décompte de la base de découverte (type : relais, moniteurs, reprises) | type, etat, nombre |
| `DECOUV.SUIVI` | sortie | un relais suivi par l'indexeur | relais, torrents, connexion, parcours |
| `DECOUV.PROPOSITION` | sortie | un relais proposé pour une liste | relais, liste, motif, annonces |
| `DECOUV.PASSE` | sortie | une passe de découverte passée | date, mesures |
| `DECOUV.RELAIS` | sortie | un relais testé (état : OK, sans NIP-35, auth, paiement, délai, HTTP, TLS, injoignable, refusé, échec) | relais, etat, logiciel, annonces |
| `DECOUV.TOTAL` | sortie | nombre de relais testés dans un état | etat, nombre |
| `DECOUV.PROGRES` | erreur | avancement du test d'un relais (flux d'erreur) | etape, total, relais |
| `DECOUV.REPLI` | sortie | aucun rapport des clés réglées : repli sur le moniteur par défaut | moniteur |
| `DECOUV.ESPACEMENT` | sortie | espacement médian des passes annoncé par les moniteurs | mediane_s |
| `DECOUV.RAPPORTS` | sortie | rapports lus (n_<réseau> : requêtes filtrées par réseau) | total, sans_filtre, n_tor, n_i2p, ecartes_age, sources_muettes |
| `DECOUV.ADRESSES` | sortie | adresses de relais trouvées, connues, retenues, testées | trouvees, connues, retenues, testees |
| `DECOUV.NOTICE` | sortie | messages NOTICE reçus d'un relais pendant le test | relais, nombre, dernier |
| `DECOUV.VERDICT` | sortie | verdict du contrôle de découverte : OK ou ECHEC | etat, rapports, testes, nip35 |
| `ERR.USAGE` | erreur | commande ou argument invalide | commande, attendu |
| `ERR.PREREQUIS` | erreur | droit, installation ou service manquant | manque |
| `ERR.REFUS` | erreur | opération refusée par une règle de sécurité | regle |
| `ERR.ALERTE` | erreur | avertissement non bloquant | operation, detail |
| `ERR.ECHEC` | erreur | opération échouée | operation, cause |

## Invites et menus

Les questions du script (`install`, `config`, `schedule`, `uninstall`, menu `relays`) sont des invites, pas des événements : `Libellé [défaut] : `, Entrée garde le défaut.
Les entrées de menu s'écrivent `N - Libellé : état`. Tout ce que le script annonce avant une confirmation (`OP.PLAN`), pendant (`OP.ETAPE`) et après (`OP.BILAN`) est un événement.
Le champ `detail` des événements `ERR.*` et `OP.*` porte une courte description humaine ; les autres champs sont des valeurs.

## Exports CSV

Fichiers de données (pas des événements) : première ligne = en-têtes, séparateur virgule, guillemets si besoin.

| Commande | En-têtes |
|---|---|
| `rejects --csv` | date, evenement, auteur, indices |

## États

États des contrôles : `OK`, `ALERTE`, `ECHEC`, `INFO`.

## Codes de retour

| Code | Sens |
|---|---|
| 0 | terminé |
| 1 | échec du contrôle ou de l'opération |
| 2 | commande ou argument invalide |
| 3 | droit ou installation manquant |
| 4 | refusé par une règle de sécurité |
