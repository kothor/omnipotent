-- Propriété calculée d'un modèle (Kothor, 20/12, PR 8 « Calculs ») : comme une formule de Notion, elle ne se saisit
-- pas, elle se lit sur chaque fiche. ``calcul`` : « duree » (années entre le début et la fin : Âge à la mort, Durée)
-- ou « periode » (les dates, du début à la fin : Date). Déclarée sur un modèle, elle vaut pour ses sous-modèles ;
-- l'encart la montre par la clé « sorte:<calcul> ». Rangé dans catalogues/propriete_calculee.jsonl.
CREATE TABLE propriete_calculee (
    type_id TEXT NOT NULL REFERENCES type(objet_id),
    calcul  TEXT NOT NULL CHECK (calcul IN ('duree', 'periode')),
    libelle TEXT NOT NULL,
    PRIMARY KEY (type_id, calcul)
);
