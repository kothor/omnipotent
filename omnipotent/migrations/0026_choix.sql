-- Propriété « choix » (Kothor, 21/12, PR 9 « Choix ») : un champ de nature « choix » n'accepte que les options de sa
-- liste, ``options`` (tableau JSON de textes, dans l'ordre de la page Modèle). ``multiple`` (colonne déjà là) : 1 si
-- une fiche peut en choisir plusieurs (« 0 ou plus », « 1 ou plus ») ; la valeur d'une fiche est alors le texte de
-- ses options, séparées par « , ». Rangé avec le champ, dans catalogues/champ.jsonl.
ALTER TABLE champ ADD COLUMN options TEXT;
