-- « Derniers changements » (page d'accueil) : les changements d'un auteur, du plus récent au plus ancien, et la
-- liste des auteurs, sans relire toutes les photos avant/après de l'historique.
CREATE INDEX historique_auteur ON historique(table_nom, auteur, id);
