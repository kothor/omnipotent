-- Modèle racine qui ne fait que regrouper (« Entité », au-dessus de Faction, Personnage, Lieu…) : 1. Il n'a
-- aucune fiche à lui et ne dit pas ce qu'est une fiche : le nom affiché, la recherche, les liens proposés et les
-- champs créés à la volée suivent sa branche (Faction pour un Parti). NULL : non. Rangé dans catalogues/type.jsonl.
ALTER TABLE type ADD COLUMN regroupe INTEGER;
