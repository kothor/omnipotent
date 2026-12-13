-- Pastille d'un terme (surtout les univers) : une couleur CSS (« #c0392b »), éventuellement suivie d'un symbole
-- (« #c0392b ☭ »). Montrée à gauche des lignes des listes, en tête de fiche ; un sous-univers sans pastille
-- prend celle de son parent.
ALTER TABLE terme ADD COLUMN pastille TEXT;
