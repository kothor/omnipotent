# Échantillon de test

100 pages **inventées**, avec leurs lignes dans les CSV « _all », pour les tests de non-régression (TNR). Même
arborescence et même structure qu'un export Notion « Markdown & CSV ».

Le dépôt de code est public : cet échantillon ne contient pas les vraies fiches de la base. Il a été obtenu en
extrayant 100 vraies pages (avec leurs voisins sur un ou deux niveaux de liens), puis en remplaçant chaque mot
par un mot inventé (toujours le même pour un même mot) : les liens, les dates, les identifiants, les catégories,
les sources et leurs citations gardent exactement leur forme, et l'import donne les mêmes nombres d'objets, de
relations et de citations qu'avec les vraies pages.

Regénérer (deux étapes, jamais l'une sans l'autre ; le dossier intermédiaire ne doit pas être committé) :

1. `python -I outils/extraire_echantillon.py <export.zip> /tmp/echantillon-reel <ids séparés par des virgules> 25`
2. `python -I outils/anonymiser_echantillon.py /tmp/echantillon-reel tests/echantillon`

Ne pas modifier à la main : les TNR comparent l'import de cet échantillon à un instantané de référence
(`MAJ_INSTANTANE=1 pytest tests/test_import.py` pour le régénérer).
