-- Modèle d'un type, suite : en plus des liens (regle_lien), les classements (un axe : univers, champ…) et les
-- champs (début, fin…) sont obligatoires, facultatifs ou interdits. ``nature`` : « axe » (``code`` = code de
-- l'axe) ou « champ » (``code`` = code du champ). Pas de ligne = règle héritée du type parent ; à la racine,
-- facultatif. Rangé dans les catalogues (catalogues/regle_propriete.jsonl) ; chaque changement s'inscrit dans
-- l'historique de la fiche du type.
CREATE TABLE regle_propriete (
    type_id TEXT NOT NULL REFERENCES type(objet_id),
    nature  TEXT NOT NULL CHECK (nature IN ('axe', 'champ')),
    code    TEXT NOT NULL,
    regle   TEXT NOT NULL CHECK (regle IN ('obligatoire', 'facultatif', 'interdit')),
    PRIMARY KEY (type_id, nature, code)
);
