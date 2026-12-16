-- Famille d'un modèle : ce que le code sait faire de ses fiches (la seule chose codée en dur d'un modèle).
-- « evenement » : une date (ponctuel) ; « entite » : un début et une fin (dates, ou événements de début et
-- de fin) ; « article » : aucune date. Posée sur un modèle racine ; ses sous-modèles en héritent (on n'hérite
-- qu'au sein de sa famille). NULL : celle du modèle parent ; à la racine, « article ». Rangée dans les
-- catalogues (catalogues/type.jsonl).
ALTER TABLE type ADD COLUMN famille TEXT CHECK (famille IN ('evenement', 'entite', 'article'));
