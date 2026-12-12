# omnipotent

Application locale pour la base de worldbuilding, pour remplacer Notion.

- Périmètre de la v1 (validé le 10/12/2026) : [docs/mvp.md](docs/mvp.md)
- Liste d'actions et pile technique : [docs/plan-actions.md](docs/plan-actions.md)

Dépôt privé. Le travail doit pouvoir continuer aussi bien depuis le PC que depuis le cloud.

## Utilisation

Dossiers : le code dans `omnipotent/`, les données dans `omnipotent-donnees/` juste à côté.

```
python -m omnipotent recuperer            # avant de travailler : récupère les données, reconstruit la base
python -m omnipotent envoyer "message"    # après : enregistre et envoie les changements
python -m omnipotent importer export.zip  # (ré)importe un export Notion
```

Règle : récupérer avant de travailler, envoyer après, et ne pas modifier la même fiche sur le PC et dans le cloud en même temps.
