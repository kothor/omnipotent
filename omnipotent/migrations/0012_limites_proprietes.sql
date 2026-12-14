-- Modèle d'un type, suite : combien de fois une fiche peut avoir une propriété, « au moins N » et « au plus N ».
-- Un personnage a au plus une naissance ; un traité, au moins deux signataires… ``nature`` : « lien » (``code`` =
-- id du type de relation, ``sens`` = « sortant » ou « entrant »), « axe » (``code`` = code de l'axe : nombre de
-- termes de cet axe) ou « champ » (``code`` = code du champ : nombre de valeurs), ``sens`` vide pour ces deux-là.
-- ``maximum`` NULL : pas de limite propre (infini, ou celle du parent). ``minimum`` : seulement à partir de 2 (au
-- moins 0 = facultatif, au moins 1 = obligatoire : c'est la règle du modèle qui le dit). La borne d'un parent vaut
-- pour ses sous-modèles, qui peuvent seulement la durcir. Rangé dans les catalogues
-- (catalogues/limite_propriete.jsonl) ; chaque changement s'inscrit dans l'historique de la fiche du type.
CREATE TABLE limite_propriete (
    type_id TEXT NOT NULL REFERENCES type(objet_id),
    nature  TEXT NOT NULL CHECK (nature IN ('lien', 'axe', 'champ')),
    code    TEXT NOT NULL,
    sens    TEXT NOT NULL DEFAULT '' CHECK (sens IN ('sortant', 'entrant', '')),
    maximum INTEGER CHECK (maximum IS NULL OR maximum >= 1),
    minimum INTEGER CHECK (minimum IS NULL OR minimum >= 2),
    PRIMARY KEY (type_id, nature, code, sens)
);
