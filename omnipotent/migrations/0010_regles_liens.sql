-- Modèle d'un type : pour chaque type de lien, la règle « obligatoire », « facultatif » ou « interdit ».
-- ``sens`` : « sortant » (la fiche est la source du lien) ou « entrant » (elle en est la cible : les
-- événements qui la citent…). Pas de ligne = règle héritée du type parent ; à la racine, facultatif.
-- Rangé dans les catalogues (catalogues/regle_lien.jsonl) ; chaque changement s'inscrit dans l'historique
-- de la fiche du type.
CREATE TABLE regle_lien (
    type_id          TEXT NOT NULL REFERENCES type(objet_id),
    type_relation_id TEXT NOT NULL REFERENCES type_relation(id) ON DELETE CASCADE,
    sens             TEXT NOT NULL CHECK (sens IN ('sortant', 'entrant')),
    regle            TEXT NOT NULL CHECK (regle IN ('obligatoire', 'facultatif', 'interdit')),
    PRIMARY KEY (type_id, type_relation_id, sens)
);
