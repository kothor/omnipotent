-- Valeurs partagées : une valeur (Date, Fin, En cours, Population…) est définie UNE fois, avec son nom général
-- et son type (texte, nombre, date, booléen), puis réutilisée par les modèles qui la déclarent (table champ,
-- reliée par le code : le nom dans un modèle peut différer, « Date » pour Événement, « Début » ailleurs).
-- Rangé dans catalogues/valeur_def.jsonl. Remplie ici à partir des champs existants (nom le plus courant).
CREATE TABLE valeur_def (
    id      TEXT PRIMARY KEY,                         -- « vd:<code> »
    code    TEXT NOT NULL UNIQUE COLLATE NOCASE,
    libelle TEXT NOT NULL,
    nature  TEXT NOT NULL,                            -- texte, nombre, date, booléen
    unite   TEXT
);

INSERT INTO valeur_def (id, code, libelle, nature, unite)
SELECT 'vd:' || c.code, c.code,
       (SELECT c2.libelle FROM champ c2 WHERE c2.code = c.code GROUP BY c2.libelle
        ORDER BY count(*) DESC, c2.libelle LIMIT 1),
       min(c.nature), min(c.unite)
FROM champ c GROUP BY c.code;

-- Un champ déclaré sur un modèle crée sa valeur si elle n'existe pas encore (toutes les façons d'en créer un :
-- import, saisie d'un champ nouveau, commande) ; il ne peut pas changer le type d'une valeur existante.
CREATE TRIGGER champ_valeur_type BEFORE INSERT ON champ
WHEN EXISTS (SELECT 1 FROM valeur_def WHERE code = NEW.code AND nature <> NEW.nature)
BEGIN
    SELECT RAISE(ABORT, 'cette valeur existe déjà avec un autre type');
END;

CREATE TRIGGER champ_valeur_type_maj BEFORE UPDATE OF nature, code ON champ
WHEN EXISTS (SELECT 1 FROM valeur_def WHERE code = NEW.code AND nature <> NEW.nature)
BEGIN
    SELECT RAISE(ABORT, 'cette valeur existe déjà avec un autre type');
END;

CREATE TRIGGER champ_valeur_cree AFTER INSERT ON champ
BEGIN
    INSERT OR IGNORE INTO valeur_def (id, code, libelle, nature, unite)
    VALUES ('vd:' || NEW.code, NEW.code, NEW.libelle, NEW.nature, NEW.unite);
END;
