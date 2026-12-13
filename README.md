# omnipotent

Application locale pour la base de worldbuilding, pour remplacer Notion.

- Périmètre de la v1 (validé le 10/12/2026) : [docs/mvp.md](docs/mvp.md)
- Liste d'actions et pile technique : [docs/plan-actions.md](docs/plan-actions.md)

Dépôt privé. Le travail doit pouvoir continuer aussi bien depuis le PC que depuis le cloud.

## Installation sur le PC

Voir [docs/installation.md](docs/installation.md) (Windows : deux fichiers à double-cliquer).

## Utilisation

Dossiers : le code dans `omnipotent/`, les données dans `omnipotent-donnees/` juste à côté.

```
python -m omnipotent recuperer            # avant de travailler : récupère les données, reconstruit la base
python -m omnipotent envoyer "message"    # après : enregistre et envoie les changements
python -m omnipotent synchroniser         # les deux à la suite, message écrit à partir des fiches changées
python -m omnipotent importer export.zip  # (ré)importe un export Notion
```

Interface dans le navigateur (adresse http://127.0.0.1:8765, sur la machine seulement) :

```
python -m omnipotent interface            # bouton « Quitter » ou Ctrl+C pour l'arrêter
python -m omnipotent interface --recuperer  # récupère d'abord les données (progression affichée)
```

Pour modifier l'interface elle-même : sources dans `interface/` (Svelte) ; `npm run build` dans ce dossier
met à jour `omnipotent/statique` pour essayer en local. Ne pas committer `omnipotent/statique` : l'action
« Après fusion » le construit dans main (voir [CLAUDE.md](CLAUDE.md)).

Lire et modifier la base (l'auteur par défaut est « Claude », `--auteur Kothor` sinon) :

```
python -m omnipotent chercher "makhno" --type Personnage
python -m omnipotent lire "Nestor Makhno"              # nom exact, identifiant ou identifiant Notion
python -m omnipotent types | champs Personnage | types-relation --pour "Nestor Makhno" | termes sorte
python -m omnipotent creer Personnage "Jean Dupont" --note "…" --source https://… --extrait "…"
python -m omnipotent modifier <id> --champ "début=1917-11-07" --ajout-note "…" --classer "sorte:Guerre"
python -m omnipotent lier <id> "Culture" <id> --source https://…
python -m omnipotent delier <id> "Culture" <id>
python -m omnipotent historique <id>
python -m omnipotent supprimer <id>                    # corbeille (masquée partout, restaurable)
python -m omnipotent restaurer <id> | corbeille
python -m omnipotent organiser                          # catégories Notion rangées par axe (univers…), liens datés
python -m omnipotent ligne "Thanarchy" --parente "Univers réels" --divergence 2015-01-11   # ligne temporelle
python -m omnipotent ligne "Les Terres de l’Aube" --a-part   # ligne à part : ni mélangée ni héritée
python -m omnipotent lignes                             # lignes déclarées
python -m omnipotent chercher "séisme" --univers "Thanarchy"   # héritage compris (« hérité de … »)
python -m omnipotent calendrier "Julien" --definition-fichier julien.json --pour "Univers réels"   # voir omnipotent/calendriers.py
python -m omnipotent calendriers | date "Julien:1917-10-25"     # calendriers déclarés ; une date dans chacun
python -m omnipotent modifier <id> --champ "début=Julien:1917-10-25"   # saisir une date dans un calendrier
```

`--json` donne une sortie lisible par un programme. Une note longue peut venir d'un fichier (`--note-fichier`).

Règle : récupérer avant de travailler, envoyer après, et ne pas modifier la même fiche sur le PC et dans le cloud en même temps.

Présence (pour Claude dans le cloud) : `presence` dit si Kothor travaille sur le PC en ce moment ; `presence poser`
avant de modifier (l'interface du PC affiche alors « Claude travaille dans le cloud »), `presence retirer` à la fin.
Les commandes qui modifient avertissent d'elles-mêmes si Kothor est sur le PC.
Toujours modifier par ces commandes, l'interface ou l'API (jamais directement en SQL) : l'envoi ne réécrit que les
fiches qui ont une nouvelle ligne d'historique.

## Droits

Code publié pour être lu : aucune licence n'est accordée, tous droits réservés (pas de réutilisation, de copie
ni de modification sans l'accord de l'auteur). Les données de la base ne sont pas dans ce dépôt.
