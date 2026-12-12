# Journal des changements

## v0.0.2 (en cours)
- Vraies sources : chaque entrée des sections « Sources » des pages Notion devient une citation complète (source, citation originale, traduction, commentaire, rang dans la liste) ; « Sources non utilisées » → citations « non retenue » ; éléments Wikidata cités sans lien reconnus ; liens cités au fil du texte repris comme sources. La section Sources sort de la note : la fiche l'affiche à partir des citations (numérotée, citation, traduction, commentaire) ; ce qui n'est pas une source reconnaissable reste dans la note (« Sources (remarques) »). L'export Notion n'apparaît plus que comme provenance. Migration 0002 (traduction, commentaire, rang).
- Correction : dans la liste d'un type, « Suivantes » revenait aussitôt à la première page (signalé par Kothor à la première utilisation). La page remonte aussi en haut.
- Guide d'installation : dossier à la racine d'un disque (pas dans Documents, synchronisé par OneDrive), durées réalistes sous Windows.
- Installation sur le PC : guide pas à pas (docs/installation.md), `installer-windows.bat` (une fois) et `omnipotent.bat` (à chaque fois : mise à jour du code, récupération des données, ouverture de l'interface).
- Compatibilité Windows : fichiers de données écrits avec des fins de ligne « \n » sur tous les systèmes (sinon chaque envoi depuis Windows aurait modifié tous les fichiers), sorties de git lues en UTF-8. Les tests tournent maintenant aussi sous Windows, avec le Python le plus récent.
- Interface locale dans le navigateur (`python -m omnipotent interface`) : types et sous-types avec leurs comptes, liste par type (filtre, pages de 100), recherche avec suggestions, fiche complète (champs, classements, relations dans les deux sens, note mise en forme, sources, historique), édition simple (nom, autres noms, état, champs, note, classements, liens, source des changements), création de fiche, boutons Récupérer / Envoyer. Les liens des notes importées ouvrent la fiche dans omnipotent. L'interface est livrée déjà construite : sur le PC, seul Python est nécessaire.
- API locale JSON (FastAPI, `/api/…`, documentation sur `/api/docs`), sur les mêmes fonctions que la ligne de commande ; n'écoute que sur la machine elle-même.
- `types-relation --pour` beaucoup plus rapide sur la base complète (0,2 s au lieu de 39 s) ; il propose les liens de toute la famille du type.
- Synchronisation plus sûre : « recuperer » garde les changements faits dans la base mais pas encore envoyés (ils sont mis de côté puis rejoués par-dessus ceux de l'autre poste, au lieu d'être effacés par la reconstruction). L'historique est maintenant rangé dans le fichier de chaque fiche : deux postes qui modifient des fiches différentes ne se gênent plus (avant, le fichier d'historique unique provoquait un conflit à chaque fois). L'ancien format est encore lu.
- Lecture et édition en ligne de commande, pour travailler depuis le cloud : `chercher` (sans tenir compte des accents), `lire` (fiche complète : champs, classements, relations dans les deux sens, note, sources, derniers changements), `types`, `champs`, `types-relation`, `termes`, `historique` ; `creer`, `modifier` (nom, autres noms, note, champs, dates, classements, état, type), `lier`, `delier`. Chaque changement est fait d'un bloc (une erreur n'écrit rien), garde l'auteur et l'état avant/après dans l'historique, et peut citer une source (URL ou fiche) avec un extrait. Seuls les types, champs, termes et types de relation déjà déclarés sont acceptés (`--creer-champ` pour déclarer un champ). Une fiche modifiée ainsi n'est plus écrasée par un nouvel import Notion.
- Dates : saisie « AAAA », « AAAA-MM » ou « AAAA-MM-JJ » (années négatives comprises) et affichage selon la précision.
- Correction : l'import complet échouait quand une fiche était classée dans un concept lu plus loin dans l'export (tous les objets sont maintenant créés avant leurs liens). Test de non-régression ajouté.
- Synchronisation PC / cloud (`python -m omnipotent recuperer` / `envoyer`) par le dépôt de données : récupération avec reconstruction de la base, envoi avec message, changements sur des fiches différentes rejoints automatiquement, conflit signalé sans rien perdre si la même fiche a changé des deux côtés.
- Ligne de commande `python -m omnipotent` (importer, recuperer, envoyer).
- Stockage des données en fichiers texte (un fichier JSON par objet, catalogues en JSONL) et reconstruction de la base à partir d'eux : base de la synchronisation PC / cloud.

## v0.0.1 (en cours)
- Analyse de l'export Notion (docs/analyse-export.md).
- Squelette Python, tests (pytest), contrôle de style (ruff), intégration continue sur les pull requests.
- Extraction des identifiants Notion dans les liens exportés.
- Échantillon de test de 100 pages (tests/echantillon) et son outil d'extraction.
- Schéma SQLite initial (migration 0001) : objets, types et champs déclarés, valeurs datées, axes et termes, relations typées, perceptions, lignes temporelles, sources et citations, articles et verdicts, historique, propositions, recherche plein texte.
- Lecture de l'export Notion (zip imbriqués ou dossier) et importeur relançable : objets, noms, notes, sous-types, catégories, Sorte, dates des événements, sources des pages, relations avec détection des paires inverses, rapport d'import.
- TNR : instantané de l'import de l'échantillon (tests/instantanes).
- Représentation du temps : instants en secondes sur une portée illimitée, précision, calendrier grégorien proleptique.
