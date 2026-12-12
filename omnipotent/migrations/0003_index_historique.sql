-- Retrouver vite l'historique d'un objet, quelle que soit la table (mise à jour partielle de la base).
CREATE INDEX historique_objet ON historique(ligne_id);
