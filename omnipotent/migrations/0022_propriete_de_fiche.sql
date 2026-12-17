-- Propriété propre à une fiche (Kothor, 17/12) : une fiche peut déclarer sa propre propriété et la remplir ; aucune
-- autre fiche ne l'a. Elle se range avec les propriétés des modèles (table champ, catalogue champ.jsonl) mais
-- porte la fiche qui la déclare (objet_id) ; sa valeur va dans la table valeur comme les autres. type_id suit le
-- type de la fiche (déclencheur) : les lectures des modèles écartent ces lignes (objet_id IS NULL).
ALTER TABLE champ ADD COLUMN objet_id TEXT REFERENCES objet(id) ON DELETE CASCADE;
CREATE INDEX champ_objet ON champ(objet_id) WHERE objet_id IS NOT NULL;
CREATE TRIGGER champ_de_fiche_suit_le_type AFTER UPDATE OF type_id ON objet
BEGIN
    UPDATE champ SET type_id = NEW.type_id WHERE objet_id = NEW.id;
END;
