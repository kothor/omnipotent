-- Certitudes d'un sujet (Kothor, 23/12) : la liste (Établi, Probable, Pas tranché…) et ce que chacune veut dire, à régler
-- par la commande « certitude ». Un sujet la porte dans la note, « Certitude : Établi » sous son titre (voir sujets.py).
CREATE TABLE certitude (
    nom        TEXT PRIMARY KEY,
    ordre      INTEGER NOT NULL,       -- 1 = la plus sûre
    definition TEXT
);
