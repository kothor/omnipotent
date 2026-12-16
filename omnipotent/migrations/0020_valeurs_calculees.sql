-- Valeurs calculées : une valeur partagée peut être calculée au lieu d'être saisie (nature « calcul ») ; son
-- réglage (entrées, formule ou calcul écrit dans le programme, forme) est rangé en JSON dans ``calcul``
-- (voir omnipotent/formules.py). Elle se montre dans l'encart des modèles (clé « valeur:<code> »).
ALTER TABLE valeur_def ADD COLUMN calcul TEXT;
