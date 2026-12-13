-- Modèle d'un type, suite : combien de fois une fiche peut avoir une propriété (« au plus N »). Un personnage a
-- au plus une naissance ; une fiche au plus un univers… ``nature`` : « lien » (``code`` = id du type de relation,
-- ``sens`` = « sortant » ou « entrant »), « axe » (``code`` = code de l'axe : nombre de termes de cet axe) ou
-- « champ » (``code`` = code du champ : nombre de valeurs), ``sens`` vide pour ces deux-là. Pas de ligne = pas
-- de limite propre : la limite d'un parent vaut pour ses sous-modèles, qui peuvent seulement la baisser.
-- Rangé dans les catalogues (catalogues/limite_propriete.jsonl) ; chaque changement s'inscrit dans
-- l'historique de la fiche du type.
CREATE TABLE limite_propriete (
    type_id TEXT NOT NULL REFERENCES type(objet_id),
    nature  TEXT NOT NULL CHECK (nature IN ('lien', 'axe', 'champ')),
    code    TEXT NOT NULL,
    sens    TEXT NOT NULL DEFAULT '' CHECK (sens IN ('sortant', 'entrant', '')),
    maximum INTEGER NOT NULL CHECK (maximum >= 1),
    PRIMARY KEY (type_id, nature, code, sens)
);
