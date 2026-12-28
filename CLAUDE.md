# Consignes de travail (pour Claude, dans tous les fils)

Kothor fusionne lui-même les PR et connaît mal git. Plusieurs fils travaillent en même temps sur ce dépôt :
tout est fait pour que deux PR menées en parallèle ne se gênent pas.

## Une PR = une étape

- Partir de `origin/main` à jour, sur une branche `claude/<sujet>-<horodatage>` (une branche fusionnée ne se
  réutilise pas : le force-push est refusé).
- Tests : chaque PR ajoute des tests, et prouve qu'ils **échouent sur le code d'avant** (nouveaux tests lancés
  sur `origin/main`) puis **passent après** ; écrire « échoue avant : n/n, passe après : n/n » dans la PR.
  `ruff check .` et `pytest` doivent passer (`pytest -n auto` : en parallèle, ~4 fois plus rapide).
- **Première ligne du texte de la PR** (juste après les lignes d'attribution) : **« À fusionner sans tester »** ou
  **« À tester avant de fusionner »**, avec la raison en quelques mots ; la même consigne en tête de l'annonce à
  Kothor. « Essayer une PR » la lit (avant le premier titre « ## ») et l'affiche en pastille à côté du lien GitHub.
- Description de la PR : ce que ça fait, **« ## À tester »** (liste numérotée de gestes concrets sur le PC, avec
  le résultat attendu : elle s'affiche dans le bandeau de « Essayer une PR », donc garder ce titre exact),
  résultat des tests, **« ## Texte proposé pour la fusion »**.
- Dans « À tester », **écrire dans chaque étape faisable les actions qui la font**, entre accents graves, dans
  l'ordre et à l'endroit du texte où elles doivent apparaître : la version d'essai affiche chaque action comme
  un **lien** (son argument souligné, à sa place dans la phrase) ; un clic sur le lien la joue. Pas de bouton.
  Actions :
  `ouvrir: Nom exact de la fiche` · `liste: Type` · `chercher: texte` · `cliquer: Texte du bouton ou du lien`
  · `filtrer: Colonne = valeur` (dans une liste ouverte ; `Nom` = la recherche) · `page: #/adresse`.
  Exemple : « 1. Ouvrir la fiche : l'encart est en haut à droite. `ouvrir: Nestor Makhno` ». Une étape à
  regarder ou à faire à la main n'a pas d'action. Plusieurs actions dans une étape : « 2. Ouvrir les factions
  `liste: Faction` puis filtrer `filtrer: Nom = anarch` : la liste se réduit. »
- Les étapes nomment des **fiches de la vraie base de Kothor** (Nestor Makhno, factions anarchistes…), celle
  qu'il essaie sur son PC : jamais les noms inventés de l'échantillon des tests (`tests/echantillon`, ex.
  « Talike Panipo »), qui n'existent pas chez lui. Vérifier le nom exact avec `python -m omnipotent chercher`
  sur une copie des données.
- Avant d'annoncer la PR à Kothor : la remettre à jour sur main (`git merge origin/main`), attendre la CI verte
  (Linux, interface ; Windows seulement si la PR touche au lanceur, à la synchro ou aux scripts, voir
  `outils/ci_windows.py`), puis lui expliquer simplement : ouvrir le lien, bouton vert « Merge pull
  request », puis « Confirm merge » ; et la rubrique « À tester ».

## Fichiers à ne pas modifier dans une PR (conflits)

- **Où ranger le code** (découpé par domaine pour limiter les conflits ; le test `test_decoupage` refuse un
  fichier de plus de 1 200 lignes) : une commande ou une option CLI dans `omnipotent/commandes/<domaine>.py`
  (`lecture`, `fiches`, `liens`, `catalogue`, `en_masse`) ; une lecture de la base dans
  `omnipotent/edition/<domaine>.py`, une écriture dans `omnipotent/edition/ecrire_<domaine>.py` (méthode
  d'`Edition`). `omnipotent/__main__.py` ne garde que le lanceur, la synchro, la présence et les copies.

- **`CHANGELOG.md`** : ne pas y toucher. Écrire sa ligne de journal dans un fichier à soi,
  `changelog.d/<sujet>.md` (« - Titre (demandé par Kothor) : ce qui change, en mots simples. »). Après la
  fusion, l'action « Après fusion » la range dans `CHANGELOG.md`.
- **`omnipotent/statique/`** (interface construite) : ne pas le committer. Lancer `npm run build` dans
  `interface/` pour essayer en local, puis `git checkout -- omnipotent/statique` (ou `git restore`) avant de
  committer. L'action « Après fusion » construit l'interface dans main ; pour « Essayer une PR », omnipotent
  télécharge celle que la CI de la PR a construite (artefact « interface »).
- **Migrations** (`omnipotent/migrations/NNNN_*.sql`) : prendre le numéro suivant celui de main **au moment de
  la remise à jour** ; si une autre PR a pris le même numéro entre-temps, renuméroter la sienne. Le test
  `test_numeros_de_migration_uniques_et_sans_trou` le signale. Une migration publiée ne change plus.

La CI avertit (sans échouer) si une PR modifie `CHANGELOG.md` ou `omnipotent/statique`.

## Données

- Modifier les données par la CLI ou l'API d'omnipotent (`python -m omnipotent …`), jamais en SQL brut.
- Juste avant tout envoi vers `omnipotent-donnees` : `python -m omnipotent presence` ; si « Kothor travaille
  sur le PC », le prévenir et attendre son feu vert.
- Un fil du cloud démarre souvent avec `omnipotent-donnees` sur sa propre branche : avant de commencer, y lancer
  `git fetch origin main && git checkout -B main origin/main`, puis `recuperer`. `envoyer` refuse toute autre branche.

## Annuler un envoi (un lot qui a mal tourné), aussi depuis le cloud

Chaque `envoyer` est une version du dépôt des données (affichée : « Version X, bien reçue… » ; sinon `git log`
dans le dossier des données, ou l'historique des fiches). Pour la défaire :
`recuperer`, puis `restaurer-copie --annuler-envoi X` (aperçu : fiches remises, déjà comme avant, sautées),
puis `--appliquer`, puis `presence` et `envoyer "Annule l'envoi X" --auteur Claude`. Chaque fiche est remise
élément par élément (note, nom, lien, classement…) ; ce qui a changé depuis ailleurs est gardé ; une fiche dont la
même partie a été rechangée depuis est **sautée** et listée (journal TSV) : annuler d'abord les envois plus
récents qui l'ont touchée (du plus récent au plus ancien, un `envoyer` entre deux), ou la régler à la main.
Une fiche créée par l'envoi va à la corbeille. L'historique garde le lot et ajoute « annulation de l'envoi … ».
Pas de `git revert` à la main : il bloque tout au moindre recoupement et efface la trace du lot.

## La note d'une fiche : une introduction, puis des sujets

Première ligne : l'introduction, une phrase d'environ 120 caractères au plus. Ensuite, seulement des sujets (forme exacte : haut
de `omnipotent/sujets.py`) : `## Titre` qui nomme la chose (« Les marins », jamais une question ni « Déroulement »), dessous
`Certitude : X` si ses sources ont été croisées, le texte (ce qui s'est passé et ce qu'on en conclut), puis
`### Raisonnement` (preuves, « Contre : … », « À vérifier : … »). Les certitudes et leur sens : `certitude` (`--creer`,
`--renommer`, `--definition`, `--place`, `--supprimer`).

## Chercher et lire plusieurs fiches : une seule commande

`chercher "Nom A" "Nom B" …` ou `chercher --fichier noms.txt` (un par ligne, `-` : entrée standard) : une ligne par nom,
`=` la fiche existe, `~` les plus proches (à regarder avant de créer), `0` rien (essayer une autre graphie ou un sigle).
`lire A B …` : l'essentiel de chaque fiche ; `--entier` pour les extraits et l'historique, `--court` pour une seule.
Accents, majuscules et ponctuation indifférents.

## Corrections de données en masse : commandes toutes faites

Pour corriger beaucoup de fiches à la fois, **utiliser ces commandes plutôt qu'écrire un script** (moins de
tokens, moins d'erreurs). `modifier`, `supprimer`, `delier` et `retyper` visent une fiche ou un lien (nommés) ou, sans eux, tout ce
qu'un filtre désigne : **un nouveau besoin de correction en masse = une option de plus sur une commande existante, pas une
nouvelle commande** (Kothor, 14/12). Changer le type d'une fiche : `modifier FICHE --nouveau-type T`. Toutes : **aperçu par défaut** (rien n'est écrit), `--appliquer` pour écrire (tout ou
rien), résumé de 2-4 lignes, journal TSV (une ligne par fiche changée : id, nom, type, changement) dans
`journaux-corrections/` (`--journal DOSSIER`, `-` : aucun), `--json` pour un bilan machine, historique sur chaque
fiche (donc partie au prochain `envoyer`), liens calculés et règles des modèles respectés (fiche refusée =
sautée et comptée « Sautés »).

| Commande | Ce qu'elle fait |
|---|---|
| `modifier <filtre> [--classer X] [--declasser X] [--etat E] [--statut S] [--nouveau-type T] [--champ C=V] [--retirer-champ C] [--ajout-note N] [--source S]` | les changements de `modifier` sur toutes les fiches du filtre (sans fiche nommée) ; `--declasser A --classer B` : B remplace A (dates gardées, pas de doublon) ; sans critère, `--declasser A` vise les fiches classées A ; une fiche sans A ou déjà à jour ne compte pas |
| `creer --fichier LOT.json`, `modifier --fichier LOT.json` | tout un lot de fiches **différentes** (notes, propriétés, liens, citations) décrit dans un fichier : **à utiliser au lieu d'écrire un script** ; `{{SOURCE: quelques mots => traduction}}` dans une note ou une valeur = citation, la phrase exacte est retrouvée dans le texte lu ; format : haut de `omnipotent/lot.py` ; doublons, phrases introuvables et noms ambigus donnés d'un coup, rien d'écrit tant qu'il en reste |
| `charger-sources ADRESSE… --dossier D` (`--fichier` : une adresse par ligne) | avant un lot : télécharge le texte de chaque page (Wikipédia avec sa version, PDF page par page) et prépare `sources.json` (adresse, texte, titre, auteurs, date quand la page les dit) ; le lot le reprend avec `"sources": "sources.json"` et pose ces informations sur les sources (`{auteurs}`, `{parution}` : haut de `omnipotent/lot.py`) ; n'écrit rien dans la base |
| `retyper ANCIEN NOUVEAU [filtre]` | tous les liens d'un type prennent un autre type ; `~code` : aussi retournés ; fondu si déjà présent (un seul lien : `retyper SOURCE ANCIEN CIBLE NOUVEAU`) |
| `delier RELATION <filtre>` | retire les liens d'un type portés par les fiches du filtre (`~code` : ceux qui y arrivent) ; au moins un critère (un seul lien : `delier SOURCE RELATION CIBLE`) |
| `delier [TYPE] --doublons` | fond les liens identiques en double (sources et dates reportées sur le lien gardé) |
| `delier TYPE --si AUTRE` | retire les liens TYPE quand AUTRE relie déjà les mêmes fiches (`~AUTRE` : dans l'autre sens ; répétable) |
| `supprimer <filtre>` | met à la corbeille (restaurable) ; au moins un critère obligatoire |
| `modele CIBLE --fondre M1,M2… [--sous PARENT]` | fond des modèles en un (créé au besoin) ; chaque fiche reçoit `sorte:<son ancien modèle>` ; règles communes reprises, règle perdue = refus sans `--forcer` |
| `pointer-citations SOURCE --colonne C --cle K [--date D] [--repli R] [--correspondances F] [--fichier LEGENDE]` | donne aux citations d'une source le repère de leur ligne dans le jeu de données joint (`K=valeur`) : extrait (passages « ») cherché dans C ; plusieurs lignes : date de la fiche dans D, sinon même valeur de R ; ambigu = sauté ; plusieurs jeux joints : `--fichier` dit lequel (repère `[LEGENDE] K=valeur`) |
| `fusionner GARDEE FONDUE…` ou `--paires FICHIER` | fond des fiches en double : la gardée garde titre, type et valeurs, reçoit les autres noms (alias), la note (« Note de la fiche fondue »), champs et classements manquants, sources, fichiers et liens ; la fondue va à la corbeille ; paire refusée par le modèle (ex. 2 apparitions) = sautée : fondre d'abord les événements liés |
| `citation FICHE --source S [--sur PROPRIÉTÉ[=VALEUR]] [--identifiant ENDROIT] [--extrait X] [--traduction X] [--commentaire X] [--sens confirme\|contredit\|nuance]` | ajoute une citation à la fiche ou à une de ses propriétés (une valeur, un lien : « Naissance », « Membre de=Armée… ») ; une adresse déjà connue sous une autre écriture (`%28`, `www.`, mobile, ancre) retombe sur la même source ; citation identique = rien d'ajouté ; `--passage TEXTE` : appuie ce passage de la note (repère `[^N]` posé après lui, numéroté dans l'ordre d'apparition) ; `--sur P --valeur V` : la source dit autre chose (sens contredit ; retenue d'office : la valeur qu'appuient le plus de camps, puis la source la plus fiable, propriété « Fiabilité » du modèle Source ; un camp = des sources qui remontent à une même fiche par leurs propriétés « fiches » (Auteurs, Liée à…) et les Éléments parents, `edition/recoupement.py` ; une valeur sans source compte pour un camp) ; `citation FICHE N --sur P --retenir` : retenir à la main la valeur de cette citation ; `citation FICHE N [--sur P] --retirer` ou `--sens`, `--identifiant`… pour la changer ; `fusionner SOURCE_GARDÉE SOURCE_DOUBLON` reporte les citations |
| `modifier [filtre] --ranger-citations` | range les anciennes citations « de toute la fiche » : les repères Notion de la note (¹ ²…) deviennent ceux de leur citation (repère k = k-ième citation ; fiche à plusieurs citations : seulement si une année de la phrase se retrouve dans la citation) ; une citation qui donne une date complète (AAAA-MM-JJ) va sur la propriété qui a cette date (valeur, ou date de la fiche liée) ; le reste ne bouge pas |
| `modifier [filtre] --ranger-sujets` | chaque ligne « • Pouvoir : … » d'une note devient un sujet « ## Pouvoir » ; texte et renvois inchangés ; une note qui a déjà des titres avant ces lignes est laissée |
| `modifier [filtre] --dater-pages-notion` | écrit sur la provenance « Export Notion » de chaque fiche le jour de création de sa page Notion (lu dans l'identifiant) ; sans critère : toutes les fiches |

Filtre commun (critères cumulés ; pour les liens, il porte sur la fiche qui porte le lien) : `--type CODE`
(sous-types compris), `--classe TAG`, `--sauf-classe TAG` (un tag se désigne par son **nom seul**, ex. `--classe Guerre` ; il compte aussi les fiches dont un tag l'entraîne ou dont le modèle l'a ; `axe:terme` marche encore), `--nom-contient TEXTE` (contenu dans un nom),
`--ids FICHIER` (un id par ligne ou 1re colonne d'un TSV : **un journal précédent convient**), `--vides` (ni note,
ni champ, ni lien, ni classement, ni source, ni image), `--sans-source` (aucune citation, ni sur la fiche ni sur ses propriétés ; provenance Notion non comptée), `--forme ponctuel|prolongé` (une date seule ; ou une fin, un
événement de début ou de fin). Exemples :

```
python -m omnipotent modifier --declasser "univers:Thanarchy" --classe "univers:Univers réels"
python -m omnipotent modifier --classe Guerre --etat "à relire"
python -m omnipotent modifier --type Faction --nom-contient anarch --etat "à relire"
python -m omnipotent delier "Histoire:Factions (événements)" --si "~Factions:Apparition" --si "~Factions:Disparition"
python -m omnipotent supprimer --vides --appliquer
```

Façon de faire : lancer l'aperçu, lire le résumé (ouvrir le journal seulement en cas de doute), relancer avec
`--appliquer`, puis `presence` et `envoyer "…" --auteur Claude` (`--massif` au-delà de 500 fiches). Les noms
de types de lien : `types-relation` ; d'axes et termes : `termes` (les axes), `termes AXE` ; catalogue : un tag par son nom, `terme NOM` (`--creer [--definition TEXTE]` : nouveau tag à plat), un univers ou un terme d'un axe, `terme AXE TERME` (`--creer [--nouvel-axe LIBELLÉ]`, `--renommer X` : les fiches le
gardent, `--parent TERME|racine`, `--definition TEXTE`, `--supprimer` s'il ne sert plus) ; un type de lien, `type-lien CODE` (`--creer LIBELLE
[--inverse X] [--symetrique] [--sans-reciproque] [--role R]`, `--libelle X --inverse Y` pour le renommer,
`--supprimer` s'il ne sert à aucun lien) ; ligne temporelle d'un univers :
`ligne UNIVERS --parente LIGNE --divergence DATE` (`--aucune` : plus de parente) ; famille d'un modèle (Événement :
une date ; Entité : événements de début et de fin ; Article : aucune date ; la seule chose codée en dur d'un modèle,
voir `omnipotent/familles.py`) : `modele RACINE --famille F`, `modele M --deplacer PARENT --famille F` (on n'hérite
qu'au sein de sa famille ; champs, règles et encart hérités sont gardés ; la famille impose des règles verrouillées, `modeles.regles_de_famille` : Événement, date obligatoire, ni fin ni lien de début ou de fin ; Entité, aucune date). Racine qui ne fait que regrouper (Entité au-dessus de Faction, Personnage…) : `modele M --regroupe oui` (aucune fiche à elle ; nom affiché, recherche, liens proposés suivent la branche, `edition.commun.branche`). Nom affiché d'un champ : `modele M --renommer-champ CODE=NOM` (le code et les valeurs ne changent pas). Propriétés (champs) : une propriété appartient au modèle qui la déclare, vaut pour ses sous-modèles et est toujours obligatoire (ni facultative ni interdite ; une case à cocher vide n'est jamais en défaut) ; en créer une : `nouveau-champ` ou « + Ajouter une propriété » ; `modele M --retirer-propriete CODE` (refusé si une fiche y a une valeur) ; la réserver à un sous-modèle, avec ses valeurs : `modele M --descendre PROPRIÉTÉ --vers SOUS-MODÈLE` (répétable ; aperçu, puis `--appliquer`). Propriété propre à une fiche (aucune autre fiche ne l'a) : `modifier FICHE --propriete NOM=TYPE --champ NOM=VALEUR`, `--retirer-propriete NOM` (avec sa valeur). Tags (un terme de classement, sauf univers) : `modele M --tag TAG=obligatoire` (seulement obligatoire : ni interdit ni facultatif ; répétable ; `herite` le retire ; il vaut aussi pour les sous-modèles ; un tag obligatoire vaut pour toutes les fiches du modèle, filtre `--classe` compris) ; règles entre tags : `terme TAG --avec TAG=REGLE` (interdit vaut dans les deux sens ; obligatoire = le modèle reçoit aussi l'autre tag). Un cas que ces commandes ne couvrent pas :
script avec `Edition` (jamais de SQL brut), et penser à proposer une nouvelle commande.
