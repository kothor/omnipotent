# omnipotent : liste d'actions de la v1

Proposition du 10/12/2026, écrite sans relire la base. Les versions des outils seront vérifiées au démarrage.

## Pile technique proposée (gratuite)

- **Données** : SQLite (un seul fichier), recherche plein texte avec FTS5 (inclus dans SQLite).
- **Cœur** : Python avec FastAPI, qui expose une API JSON locale. Tout passe par elle : l'interface v1 aujourd'hui, le site, le mobile et Claudine plus tard.
- **Interface** : une application web (Svelte + Vite) ouverte dans le navigateur. Elle pourra devenir une appli installable (PWA) pour le mobile.
- **Plus tard pour Claudine** : un modèle local via Ollama, qui appellera la même API.
- **Code** : dépôt privé kothor/omnipotent, tests automatiques avec pytest.

## Processus de développement (demandé le 11/12)

- **Branches** : `main` contient toujours une version qui marche. Chaque fonctionnalité se développe sur sa propre branche, puis passe par une pull request.
- **Revue** : Claude ouvre la pull request et décrit ce qui change. Kothor relit et fusionne, ou délègue la fusion quand tout est vert.
- **Tests automatisés (pytest)** :
  - tests unitaires pour chaque fonction délicate (dates et calendriers, héritage des lignes temporelles, formules, reconstruction des relations) ;
  - **TNR** : l'échantillon de test est importé, puis le résultat est comparé à un instantané de référence validé (fiches, liens, sortes, exports). Tout écart fait échouer les tests ; un changement voulu se valide en mettant à jour l'instantané dans la même pull request ;
  - tests de l'API (chaque point d'accès répond comme prévu).
- **Qualité** : vérification du style et des erreurs courantes avec ruff.
- **Intégration continue** : GitHub Actions lance tout cela à chaque pull request. Pas de fusion si c'est rouge. On reste dans le quota gratuit (2 000 minutes par mois, partagées avec recherche-web) : un seul job court, déclenché seulement sur les pull requests.
- **TNR sur la vraie base** : avant chaque fusion importante, un script local compare la base complète avant et après (comptes par base, par sorte, liens non retrouvés).
- **Versions** : chaque étape terminée reçoit une étiquette (v0.1, v0.2…) et une ligne dans un journal des changements.
- Mis en place dès le jour 1, avec les premiers fichiers de code.

## Étapes

1. **Poste de travail** : installer Python, Node et Git sur le PC, cloner le dépôt dans un seul dossier dédié.
2. **Analyse de l'export Notion** : inventaire des bases, colonnes, formats des relations, des dates et des sous-pages. Résultat dans docs/analyse-export.md.
3. **Échantillon de test** : extraire quelques dizaines de fiches de l'export et les mettre dans le dépôt, pour pouvoir développer et tester depuis le cloud sans le PC ni la base complète.
4. **Schéma SQLite** : une seule table d'objets plus des jointures génériques et des catalogues (voir « Tout est un objet » dans mvp.md), avec les 8 fondations de mvp.md : identifiant stable, relations typées et datées, noms multiples, source et certitude, statut canonique, historique, migrations numérotées, pièces jointes hors base ; plus les compléments du 11/12 : successions, appartenance multiple aux lignes, champs par type, visibilité, champ « selon », catalogue des types de relations repris de relations.md, perceptions, état de rédaction et propositions) : bases, fiches, définitions de propriétés, valeurs (avec date de début et de fin), lignes temporelles (parente + date de divergence), dates (secondes en deux entiers + précision + horloge, voir mvp.md), liens, types hiérarchiques, axes de classement et vocabulaires contrôlés, notes Markdown, vues enregistrées.
5. **Importeur** : CSV vers fiches et valeurs, Markdown vers notes, reconstruction des relations à partir du texte, rapport des liens non retrouvés. Il doit pouvoir être relancé sans créer de doublons ni écraser ce qui a été modifié dans l'appli (rapport des conflits).
6. **API de lecture** : listes, fiches, rétroliens, recherche.
7. **Interface de consultation** : listes par base, fiche complète, liens cliquables.
8. **Édition** : propriétés, tags, relations, notes, création et suppression ; état de rédaction et écran des propositions (accepter ou refuser un lot).
9. **Vues** : filtres, tris, vues enregistrées, filtre par univers et par ligne temporelle (avec l'héritage d'avant la divergence).
10. **Champs calculés** : la Sorte et les formules essentielles, recodées en Python et testées sur l'échantillon.
11. **Exports** : CSV par base ou par vue, Markdown par fiche.
12. **Sauvegarde** : copie datée automatique de la base. Fait (copies zip quotidiennes dans `omnipotent-copies`, page « Copies de sauvegarde », restauration).
13. **Recette** : comparer les comptes (fiches, liens, sortes) avec Notion, corriger, puis basculer.

## Calendrier révisé : échéance du 23/12 (décidé le 12/12)

**Priorité absolue** : la base Notion importée dans omnipotent, et la possibilité d'y travailler depuis le PC et depuis le cloud. Le reste du MVP vient ensuite, si le temps le permet.

Le développement se fait dans le cloud (par Claude, sur GitHub) ; sur le PC, Kothor n'a qu'à installer les outils, récupérer le code et lancer l'appli.

- **12-13/12** : poste de travail, CI et tests, analyse de l'export, échantillon de test. Il faut que l'export soit accessible depuis le cloud (déposé dans le projet).
- **14-16/12** : schéma (objets, types, champs, relations, dates, sources et citations, historique) et importeur complet sur toute la base, sources existantes comprises, avec rapport des liens non retrouvés.
- **17/12** : dépôt de données privé en fichiers texte, reconstruction de la base SQLite au démarrage, synchronisation (récupérer / envoyer). Essai complet PC ↔ cloud.
- **18/12** : outil en ligne de commande pour chercher, lire, créer et modifier des objets, avec historique et citation des sources. C'est ce qui permet à Claude de travailler sur la base depuis le cloud.
- **19-20/12** : interface locale minimale : liste, fiche, recherche, édition simple.
- **21/12** : répétition générale : une journée de travail réel depuis le cloud, sans le PC, puis corrections.
- **22/12** : marge et gel. Notion reste intact en lecture, comme filet de sécurité.

**Ce qui tient d'ici le 23** : l'import complet, la synchronisation PC/cloud, le travail sur la base par Claude depuis le cloud, la consultation et l'édition simple sur le PC.

**Ce qui risque de ne pas tenir** (repoussé après le retour) : vues enregistrées, Sorte et formules recodées, exports, écran des propositions, saisie des perceptions et des sources, lignes temporelles dans l'interface. Le schéma les prévoit tous, donc rien ne sera à refaire.

**À savoir** : depuis le cloud, Kothor travaille par l'intermédiaire de Claude (demandes dans le projet), pas avec l'interface, qui tourne sur le PC. Héberger l'interface en ligne gratuitement et en privé n'est pas prévu pour le 23.

## Travailler à la fois en local et dans le cloud (décidé le 10/12)

- Les données vivent dans un second dépôt privé, à part du code, sous forme de fichiers texte (un fichier par fiche, ou un export par base), pas du fichier SQLite lui-même.
- Au démarrage, l'application reconstruit la base SQLite à partir de ces fichiers ; après une modification, elle les réécrit.
- En local : récupérer (pull) avant de travailler, envoyer (push) après. Dans le cloud : pareil, sur le même dépôt.
- Règle simple pour éviter les conflits : ne pas modifier la même fiche aux deux endroits en même temps.
- Avantage en plus : chaque modification est historisée et réversible, et Claude peut travailler sur les données depuis le cloud.

## Points à trancher en route

- Quelles formules sont « essentielles » pour la v1 (à choisir à l'étape 10, à partir de formules.md).
