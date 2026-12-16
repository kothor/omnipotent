-- Valeur « liste de tags » : une valeur (nature « tags ») dont les choix sont des tags pris un par un
-- (``valeur_tag``, dans l'ordre de ``rang``) ; une fiche en choisit au moins ``au_moins`` (vide : 0) et au plus
-- ``au_plus`` (vide : pas de limite). Jamais deux tags qui ne vont pas ensemble dans une même liste (vérifié à
-- l'écriture). Rangé dans les catalogues (valeur_def.jsonl, valeur_tag.jsonl).
ALTER TABLE valeur_def ADD COLUMN au_moins INTEGER;
ALTER TABLE valeur_def ADD COLUMN au_plus INTEGER;
CREATE TABLE valeur_tag (
    valeur_id TEXT NOT NULL REFERENCES valeur_def(id) ON DELETE CASCADE,
    terme_id  TEXT NOT NULL REFERENCES terme(id) ON DELETE CASCADE,
    rang      INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (valeur_id, terme_id)
);
