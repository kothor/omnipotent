-- Citations détaillées : la citation originale reste dans « extrait » ; on y ajoute sa traduction,
-- le commentaire (pertinence, nature de la source, date de lecture…) et le rang dans la liste des sources
-- de la fiche (les notes y renvoient parfois par numéro). Rôles : confirme, contredit, nuance,
-- non retenue, provenance (d'où vient la fiche, ex. l'export Notion).
ALTER TABLE citation ADD COLUMN traduction TEXT;
ALTER TABLE citation ADD COLUMN commentaire TEXT;
ALTER TABLE citation ADD COLUMN rang INTEGER;
