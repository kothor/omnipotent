# Échantillon de test

100 pages extraites de l'export Notion du 12/12/2026, avec leurs lignes dans les CSV « _all », pour les tests de non-régression (TNR). Même arborescence que l'export.

Points de départ (avec leurs voisins sur un ou deux niveaux de liens) : Fédération arabe d'Irak et de Jordanie (faction), Nestor Makhno (personnage), Guerre civile russe (histoire), Anarchisme (culture).

Regénérer : `python -I outils/extraire_echantillon.py <export.zip> tests/echantillon <ids séparés par des virgules> 25`. Ne pas modifier à la main : les TNR comparent l'import de cet échantillon à un instantané de référence.
