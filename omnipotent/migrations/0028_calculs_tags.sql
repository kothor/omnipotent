-- Calculs définis à la main, PR 2 (Kothor, 21/12) : « Compter », « Le plus ancien », « Le plus récent » ne gardent,
-- au choix, que les fiches qui ont l'un de ces tags (les tags servent seulement à identifier des fiches, Kothor 21/12).
-- ``tags`` : JSON, liste d'ids de termes ; vide : toutes les fiches.
ALTER TABLE propriete_calculee ADD COLUMN tags TEXT;
