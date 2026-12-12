-- Rôle temporel d'un type de lien : « debut » (naissance, apparition…), « fin » (mort, disparition…),
-- « lieu-debut » / « lieu-fin » (lieu de naissance, de mort…). Sert à dater une fiche par ses
-- événements et à afficher « Mort : 1934 · Paris » au lieu du nom de l'événement.
ALTER TABLE type_relation ADD COLUMN role_temps TEXT;
