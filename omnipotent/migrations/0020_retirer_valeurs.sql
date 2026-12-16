-- Retrait des valeurs partagées (PR 135) et des listes de tags (PR 137), à la demande de Kothor (16/12) : on se
-- concentre d'abord sur les modèles et les tags. Ces tables ne servaient qu'à elles et n'ont jamais reçu de
-- données envoyées : les champs des modèles (table champ) et les valeurs des fiches ne changent pas.
DROP TRIGGER IF EXISTS champ_valeur_type;
DROP TRIGGER IF EXISTS champ_valeur_type_maj;
DROP TRIGGER IF EXISTS champ_valeur_cree;
DROP TABLE IF EXISTS valeur_tag;
DROP TABLE IF EXISTS valeur_def;
