# Analyse de l'export Notion du 12/12/2026

Zip de référence : `94fef274…_ExportBlock-f5040e2d…zip` (dans les fichiers du projet, pas sur GitHub). Six sous-zips imbriqués, 43 101 fichiers : 42 528 pages Markdown, 564 CSV, 9 images. Lu directement en mémoire, sans décompression.

## Structure

- `Worldbuilding/<Base> <id>_all.csv` : une ligne par fiche, toutes les propriétés (le CSV sans `_all` ne garde que les colonnes visibles de la vue : on l'ignore).
- `Worldbuilding/<Base>/<Titre> <id>.md` : une page par fiche. En tête, les propriétés (`Nom: valeur`), puis le corps de la page. Les sous-pages sont dans un dossier du même nom.
- `Concepts/` : la base des tags (132 concepts). Sa colonne « BDD utilisables » dit dans quelles bases un tag est permis : elle alimentera les règles par type.
- 549 CSV imbriqués : bases intégrées dans des pages (surtout « Sans titre » dans Concepts/Thanarchy). À importer comme pages ordinaires dans un premier temps.
- Ignorées (vides, abandonnées, confirmé par Kothor) : Œuvres, Événements, Évolution politique.

## Bases et volumes

| Base | Fiches | Colonnes |
|---|---|---|
| Histoire | 25 746 | 40 |
| Factions | 7 962 | 30 |
| Personnages | 3 280 | 15 |
| Population | 1 988 | 10 |
| Faire | 1 079 | 13 |
| Géographie | 739 | 15 |
| Cultures | 659 | 14 |
| Biologie | 190 | 14 |
| Concepts | 132 | 6 |
| Relations (personnages) | 87 | 5 |
| Relations (factions) | 20 | 5 |

## Relations : reconstruction fiable

Chaque lien porte l'identifiant Notion (32 caractères hexadécimaux) de la page visée, sous deux formes :
- `Titre (../Worldbuilding/Base/Titre%20<id>.md)` : 170 440 occurrences ;
- `Titre (https://app.notion.com/p/Titre-<id>?pvs=21)` ou `https://app.notion.com/<id>` : 4 991 occurrences.

Mesuré sur l'export complet : 313 795 liens, dont **99,81 % pointent vers une page présente** dans l'export ; le reste vise surtout les quelques pages manquantes (personnages, concepts). L'importeur extrait l'identifiant par expression régulière, quelle que soit la forme, et ne se fie jamais au titre. Les titres contenant des parenthèses ne posent donc pas de problème.

## Correspondance des colonnes vers le schéma

**Relations de filiation (catalogue repris de relations.md), Factions :** Hérite de / Héritage, Scission de / Scissions, Intégration dans / Récupération de, Interlude / Interlude de, élément parent / Sous-élément, Membres (symétrique). Chaque paire est une seule relation avec son nom inverse : on importe un seul sens et on vérifie que l'autre concorde.

**Autres relations :** Culture dominante, Géographie, Biologie / Espèce, Événements, Factions (événements), Personnages, Périodes, Période précédente / suivante, Début / Fin de période, Naissance, Mort, Lieu de naissance / de mort, Apparition / Disparition, Ancêtre probable / Descendants probables, Dérive de / Dérivations, Renforcée par, Parallèles, Brouillon/Récit, Related to Population.

**Catégories** (liens vers Concepts) : deviennent des classements sur les axes (Univers, Champ, Portée, Appartenance…), selon l'axe de chaque concept.

**Dates :** déjà numériques (années entières, jusqu'à -7 180 000 000), plus Jour 1 / Mois 1 / Jour 2 / Mois 2 dans Histoire. Elles se convertissent directement en secondes avec leur précision (année, mois ou jour selon ce qui est rempli). Colonnes « Année », « Année 1 (365) », « Calcul d'âge », « Durée de période » : formules figées, recalculées par l'appli, pas importées comme faits.

**Choix simples :** Type (Histoire, Géographie), Biologie (type), État (Faire), En cours, Sorte (35 valeurs, formule figée) → axes ou champs du type.

**Formules de contrôle figées** (Vérification, Vérif univers) : non importées ; elles seront recodées en contrôles.

**Textes :** Nom, Notes, corps des pages → noms et note Markdown de l'objet.

## Points à traiter à l'import

- 6 personnages et 5 relations de factions sans page séparée, 19 relations de factions sans titre : à lister dans le rapport.
- Titres avec caractères interdits sous Windows (`<`, `>`) : le nom de fichier est modifié par Notion, le titre du CSV fait foi.
- Faire : pages imbriquées sur plusieurs niveaux ; importée comme base ordinaire.

Le détail colonne par colonne (taux de remplissage, valeurs distinctes, exemple) est dans `docs/annexe-colonnes.txt`.

## Comparaison du 13/12/2026 et second export

L'export complet n'a pas toutes les sous-pages de Faire : 3 648 manquent, et l'export « Faire » seul du 10/12
(`a4bf5d95…zip`) les contient. On importe donc les deux : `python -m omnipotent importer <complet.zip> <faire.zip>`
(une page présente dans les deux est prise dans le premier). Les pages .md omettent certaines colonnes (ex.
« Année 1 (365) ») : les CSV « _all » font foi pour vérifier. `python -m omnipotent comparer <mêmes zips>` contrôle
fiche par fiche (titre, sous-type, catégories, liens, valeurs, dates) et écrit `rapport-comparaison.md`.
