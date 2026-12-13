-- Lien calculé (comme un « rollup » de Notion) : la liste JSON des types de lien à suivre, dans l'ordre,
-- pour trouver ses cibles. Ex. « Lieu de mort » = ["Personnages:Mort", "Histoire:Géographie"] : les lieux
-- de l'événement de mort. Un lien calculé ne se saisit pas : il se recalcule quand le chemin change.
ALTER TABLE type_relation ADD COLUMN calcul TEXT;
-- Les deux liens qui étaient des rollups dans Notion (mêmes valeurs que CONFIG["liens_calcules"], que
-- « organiser » pose aussi) : déclarés dès la migration, pour qu'une base existante en profite tout de suite.
UPDATE type_relation SET calcul = '["Personnages:Naissance", "Histoire:Géographie"]'
    WHERE code = 'Personnages:Lieu de naissance';
UPDATE type_relation SET calcul = '["Personnages:Mort", "Histoire:Géographie"]'
    WHERE code = 'Personnages:Lieu de mort';
