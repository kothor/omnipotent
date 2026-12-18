-- Propriété « fiches » d'un modèle (Kothor, 18/12) : une propriété de type lien accepte des fiches qui ont l'un de
-- ces tags (le tag d'un modèle couvre ses sous-modèles). Posé sur un modèle, hérité par ses sous-modèles, qui peuvent
-- seulement le resserrer. Sans ligne : déduit des liens qui existent. Rangé dans catalogues/cible_lien.jsonl.
CREATE TABLE cible_lien (
    type_id          TEXT NOT NULL REFERENCES type(objet_id),
    type_relation_id TEXT NOT NULL REFERENCES type_relation(id),
    sens             TEXT NOT NULL CHECK (sens IN ('sortant', 'entrant')),
    terme_id         TEXT NOT NULL REFERENCES terme(id) ON DELETE CASCADE,
    PRIMARY KEY (type_id, type_relation_id, sens, terme_id)
);
