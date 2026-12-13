-- Lien calculé (comme un « rollup » de Notion) : la liste JSON des types de lien à suivre, dans l'ordre,
-- pour trouver ses cibles. Ex. « Lieu de mort » = ["Personnages:Mort", "Histoire:Géographie"] : les lieux
-- de l'événement de mort. Un lien calculé ne se saisit pas : il se recalcule quand le chemin change.
ALTER TABLE type_relation ADD COLUMN calcul TEXT;
