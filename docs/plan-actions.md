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
12. **Sauvegarde** : copie datée automatique de la base.
13. **Recette** : comparer les comptes (fiches, liens, sortes) avec Notion, corriger, puis basculer.

## Calendrier : le MVP en une semaine (objectif de Kothor, à partir du samedi 12/12)

- **Jour 1 (sam.)** : poste de travail (étape 1), processus de développement (CI, tests, branches), analyse de l'export (2), échantillon (3).
- **Jour 2** : schéma SQLite (4) et début de l'importeur (5).
- **Jour 3** : importeur complet sur toute la base, rapport des liens non retrouvés, dépôt des données.
- **Jour 4** : API de lecture (6) et interface de consultation (7).
- **Jour 5** : édition (8) et écriture des fichiers de données.
- **Jour 6** : vues, univers et lignes temporelles (9), Sorte et formules essentielles (10).
- **Jour 7** : exports (11), sauvegarde (12), recette contre Notion (13).

Le point le plus risqué est l'importeur (jour 3) : la reconstruction des relations dépend de la forme réelle de l'export. Si ça déborde, on retarde les formules plutôt que la consultation et l'édition.

## Travailler à la fois en local et dans le cloud (décidé le 10/12)

- Les données vivent dans un second dépôt privé, à part du code, sous forme de fichiers texte (un fichier par fiche, ou un export par base), pas du fichier SQLite lui-même.
- Au démarrage, l'application reconstruit la base SQLite à partir de ces fichiers ; après une modification, elle les réécrit.
- En local : récupérer (pull) avant de travailler, envoyer (push) après. Dans le cloud : pareil, sur le même dépôt.
- Règle simple pour éviter les conflits : ne pas modifier la même fiche aux deux endroits en même temps.
- Avantage en plus : chaque modification est historisée et réversible, et Claude peut travailler sur les données depuis le cloud.

## Points à trancher en route

- Quelles formules sont « essentielles » pour la v1 (à choisir à l'étape 10, à partir de formules.md).
