-- Tag de modèle (Kothor, 16/12) : chaque modèle a son propre tag, du même nom, donné d'office à lui et à ses
-- héritiers (et à leurs fiches), réservé à eux. terme.modele_id dit à quel modèle un tag appartient.
ALTER TABLE terme ADD COLUMN modele_id TEXT REFERENCES type(objet_id);
CREATE UNIQUE INDEX terme_modele ON terme(modele_id) WHERE modele_id IS NOT NULL;
