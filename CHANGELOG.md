# Journal des changements

## v0.0.2 (en cours)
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
