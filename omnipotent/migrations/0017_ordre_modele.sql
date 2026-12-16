-- Ordre des propriétés d'un modèle dans ses blocs (obligatoires, facultatives, interdites) : la liste JSON de
-- leurs clés (« champ:début », « axe:univers », « code », « ~code »), dans l'ordre choisi en glissant les lignes.
-- Une propriété absente de la liste vient après, dans l'ordre par défaut. NULL : l'ordre du modèle parent.
-- Rangé dans les catalogues (catalogues/type.jsonl).
ALTER TABLE type ADD COLUMN ordre TEXT;
