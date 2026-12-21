-- Calculs définis à la main (Kothor, 21/12, PR 1 du fil « Définir ses propres calculs ») : une propriété calculée
-- suit une RECETTE choisie dans un menu, plus un calcul fixé dans le code. ``calcul`` devient le code de la propriété
-- (libre : « duree », « periode » restent ceux d'avant ; l'encart la montre par « sorte:<code> »). ``recette`` :
-- « ecart » (années entre deux dates), « de-a » (deux dates bout à bout), « reprendre » (une valeur d'une fiche
-- liée) ; ``entrees`` (JSON) : ce qu'elle lit, chaque entrée un chemin de propriétés (voir
-- omnipotent/proprietes_calculees.py). Vides : la recette d'avant (« duree » = écart, « periode » = de … à …, de Début
-- à Fin). Le CHECK sur ``calcul`` disparaît : SQLite oblige à refaire la table.
CREATE TABLE propriete_calculee_neuve (
    type_id TEXT NOT NULL REFERENCES type(objet_id),
    calcul  TEXT NOT NULL,
    libelle TEXT NOT NULL,
    recette TEXT,
    entrees TEXT,
    PRIMARY KEY (type_id, calcul)
);
INSERT INTO propriete_calculee_neuve (type_id, calcul, libelle) SELECT type_id, calcul, libelle FROM propriete_calculee;
DROP TABLE propriete_calculee;
ALTER TABLE propriete_calculee_neuve RENAME TO propriete_calculee;
