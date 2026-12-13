-- Modèle d'un type : vers quelles fiches chaque lien peut aller (« Naissance » d'un personnage : vers un
-- Événement de sorte Naissance). ``vers`` : liste JSON de {"type": code du type (sous-types compris),
-- "sorte": libellé d'un terme de l'axe sorte, facultatif}. Pas de ligne = liste héritée du type parent ; à la
-- racine, aucune. Sert à choisir le type de lien quand on ajoute un lien vers une fiche (mode Modifier).
-- Rangé dans les catalogues (catalogues/vers_lien.jsonl) ; chaque changement s'inscrit dans l'historique de la
-- fiche du type.
CREATE TABLE vers_lien (
    type_id          TEXT NOT NULL REFERENCES type(objet_id),
    type_relation_id TEXT NOT NULL REFERENCES type_relation(id) ON DELETE CASCADE,
    sens             TEXT NOT NULL CHECK (sens IN ('sortant', 'entrant')),
    vers             TEXT NOT NULL,
    PRIMARY KEY (type_id, type_relation_id, sens)
);
