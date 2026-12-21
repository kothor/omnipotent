-- Citations d'une propriété (Kothor, 18/12) : une citation peut appuyer une valeur de la fiche (``cible_table =
-- 'valeur'``) ou un lien (``'relation'``), pas seulement la fiche entière. Quand la valeur ou le lien disparaît, ses
-- citations disparaissent avec lui (sinon elles resteraient accrochées à un numéro qui peut resservir).
CREATE TRIGGER IF NOT EXISTS citations_de_la_valeur AFTER DELETE ON valeur BEGIN
    DELETE FROM citation WHERE cible_table = 'valeur' AND cible_id = CAST(old.id AS TEXT);
END;
CREATE TRIGGER IF NOT EXISTS citations_du_lien AFTER DELETE ON relation BEGIN
    DELETE FROM citation WHERE cible_table = 'relation' AND cible_id = CAST(old.id AS TEXT);
END;
