-- Sources en désaccord (Kothor, 21/12) : une citation qui contredit une propriété dit ce que la source donne à la
-- place (« 6 juillet 1934 ») ; la fiche garde la valeur retenue (d'office celle de la source la plus fiable), les
-- autres restent visibles avec leur source.
ALTER TABLE citation ADD COLUMN valeur TEXT;
