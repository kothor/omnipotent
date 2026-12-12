# Lignes de journal en attente

Chaque PR ajoute **son propre fichier** ici (par exemple `changelog.d/essai-a-tester.md`), avec sa ou ses
lignes de journal (« - … (demandé par Kothor) : … »), au lieu de modifier `CHANGELOG.md` : deux PR menées
en parallèle n'écrivent ainsi jamais au même endroit, et ne se gênent plus.

Après chaque fusion dans `main`, l'action GitHub « Après fusion » (`.github/workflows/apres-fusion.yml`)
range ces lignes en tête de la version en cours de `CHANGELOG.md` (la plus récente en haut) et efface les
fichiers. À la main : `python outils/journal.py`.
