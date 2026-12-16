-- Tags : les termes de classement (sauf les univers) sont des tags.
-- ``tag_modele`` : un modèle pose un tag « obligatoire » (le modèle et toutes ses fiches l'ont, sans rien écrire
-- sur elles), « interdit » (aucune de ses fiches ne peut l'avoir) ou « facultatif » (chaque fiche choisit) ; hérité
-- par les sous-modèles, qui peuvent seulement durcir. ``tag_regle`` : avec quels autres tags un tag doit
-- (« obligatoire » : le modèle qui le reçoit reçoit aussi l'autre), ne peut pas (« interdit ») ou peut
-- (« facultatif ») aller dans un modèle. Rangés dans les catalogues (catalogues/tag_modele.jsonl, tag_regle.jsonl).
CREATE TABLE tag_modele (
    type_id  TEXT NOT NULL REFERENCES type(objet_id),
    terme_id TEXT NOT NULL REFERENCES terme(id) ON DELETE CASCADE,
    regle    TEXT NOT NULL CHECK (regle IN ('obligatoire', 'facultatif', 'interdit')),
    PRIMARY KEY (type_id, terme_id)
);
CREATE TABLE tag_regle (
    terme_id TEXT NOT NULL REFERENCES terme(id) ON DELETE CASCADE,
    autre_id TEXT NOT NULL REFERENCES terme(id) ON DELETE CASCADE,
    regle    TEXT NOT NULL CHECK (regle IN ('obligatoire', 'facultatif', 'interdit')),
    PRIMARY KEY (terme_id, autre_id),
    CHECK (terme_id != autre_id)
);
