-- Corbeille : une fiche supprimée est gardée (avec son historique et ses liens), masquée partout, et restaurable.
ALTER TABLE objet ADD COLUMN supprime_le TEXT;
