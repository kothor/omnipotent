-- Double type (Kothor, 18/12) : une propriété « fiches » peut aussi prendre UNE valeur (date, nombre ou texte) à la
-- place d'une fiche liée (Naissance : la date tapée OU l'événement). La valeur va dans un champ du modèle rattaché
-- au lien : lien_id (type de lien) et lien_sens (« sortant » ou « entrant » ; un lien symétrique : « sortant »).
-- Fiches liées et valeur se comptent ensemble pour le nombre de la propriété.
ALTER TABLE champ ADD COLUMN lien_id TEXT REFERENCES type_relation(id);
ALTER TABLE champ ADD COLUMN lien_sens TEXT CHECK (lien_sens IN ('sortant', 'entrant'));
CREATE INDEX champ_lien ON champ(lien_id) WHERE lien_id IS NOT NULL;
