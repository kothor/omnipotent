-- Lien à sens unique strict : si A → B existe, B → A est refusé (et A → A aussi). Ex. « Membres » : l'OTAN a
-- pour membres les États-Unis (sur la fiche des États-Unis : « Membre de : OTAN ») ; les États-Unis ne
-- peuvent pas avoir l'OTAN pour membre en même temps.
ALTER TABLE type_relation ADD COLUMN sans_reciproque INTEGER NOT NULL DEFAULT 0;
-- Même valeur que CONFIG["liens_sans_reciproque"], que « organiser » pose aussi.
UPDATE type_relation SET sans_reciproque = 1, symetrique = 0 WHERE code = 'Factions:Membres';
