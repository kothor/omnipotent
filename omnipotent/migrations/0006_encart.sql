-- Encart d'un type (comme l'infobox de Wikipédia) : la liste JSON de ce qu'il montre en tête de fiche
-- (liens, classements, champs, dates…), dans l'ordre. Hérité par les sous-types qui n'en ont pas.
ALTER TABLE type ADD COLUMN encart TEXT;
