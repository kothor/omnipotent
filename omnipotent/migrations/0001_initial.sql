-- Schéma initial d'omnipotent. Principe : tout est un objet ; les catalogues sont des données.
-- Une date = trois colonnes : <nom>_giga, <nom>_reste (secondes, voir omnipotent/temps.py), <nom>_precision,
-- plus <nom>_horloge (objet horloge ; NULL = horloge réelle).

-- Objets ----------------------------------------------------------------------------------------
CREATE TABLE objet (
    id               TEXT PRIMARY KEY,              -- identifiant stable, propre à omnipotent
    type_id          TEXT NOT NULL REFERENCES type(objet_id),
    notion_id        TEXT UNIQUE,                   -- identifiant de la page Notion d'origine
    etat_redaction   TEXT NOT NULL DEFAULT 'validée',   -- brouillon, à relire, validée
    statut_canonique TEXT NOT NULL DEFAULT 'réel',      -- réel, canon, hypothèse, prédiction
    visibilite       TEXT NOT NULL DEFAULT 'privé',     -- privé, partageable, public
    cree_le          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    modifie_le       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE nom (
    id        INTEGER PRIMARY KEY,
    objet_id  TEXT NOT NULL REFERENCES objet(id) ON DELETE CASCADE,
    texte     TEXT NOT NULL,
    sorte     TEXT NOT NULL DEFAULT 'principal',   -- principal, alias, ancien nom…
    langue    TEXT,
    debut_giga INTEGER, debut_reste INTEGER, debut_precision TEXT, debut_horloge TEXT REFERENCES objet(id),
    fin_giga   INTEGER, fin_reste   INTEGER, fin_precision   TEXT, fin_horloge   TEXT REFERENCES objet(id)
);

CREATE TABLE note (
    objet_id TEXT PRIMARY KEY REFERENCES objet(id) ON DELETE CASCADE,
    markdown TEXT NOT NULL
);

CREATE TABLE piece_jointe (
    id        INTEGER PRIMARY KEY,
    objet_id  TEXT NOT NULL REFERENCES objet(id) ON DELETE CASCADE,
    chemin    TEXT NOT NULL,                       -- relatif au dossier des fichiers, hors base
    type_mime TEXT,
    legende   TEXT
);

-- Types et champs déclarés -----------------------------------------------------------------------
CREATE TABLE type (
    objet_id  TEXT PRIMARY KEY REFERENCES objet(id) DEFERRABLE INITIALLY DEFERRED,
    code      TEXT NOT NULL UNIQUE,
    parent_id TEXT REFERENCES type(objet_id)
);

CREATE TABLE champ (
    id          TEXT PRIMARY KEY,
    type_id     TEXT NOT NULL REFERENCES type(objet_id),   -- hérité par les sous-types
    code        TEXT NOT NULL,
    libelle     TEXT NOT NULL,
    nature      TEXT NOT NULL,     -- texte, nombre, date, booléen, série
    unite       TEXT,
    obligatoire INTEGER NOT NULL DEFAULT 0,
    multiple    INTEGER NOT NULL DEFAULT 0,
    UNIQUE (type_id, code)
);

CREATE TABLE valeur (
    id        INTEGER PRIMARY KEY,
    objet_id  TEXT NOT NULL REFERENCES objet(id) ON DELETE CASCADE,
    champ_id  TEXT NOT NULL REFERENCES champ(id),
    texte     TEXT,
    nombre    REAL,
    date_giga INTEGER, date_reste INTEGER, date_precision TEXT, date_horloge TEXT REFERENCES objet(id),
    -- validité (une valeur peut changer dans le temps ; une série = plusieurs valeurs datées)
    debut_giga INTEGER, debut_reste INTEGER, debut_precision TEXT, debut_horloge TEXT REFERENCES objet(id),
    fin_giga   INTEGER, fin_reste   INTEGER, fin_precision   TEXT, fin_horloge   TEXT REFERENCES objet(id),
    selon_id   TEXT REFERENCES objet(id),       -- NULL = vérité de l'univers ; sinon point de vue
    statut_canonique TEXT
);

-- Catégorisation : axes à vocabulaire contrôlé et hiérarchique ------------------------------------
CREATE TABLE axe (
    id       TEXT PRIMARY KEY,
    code     TEXT NOT NULL UNIQUE,
    libelle  TEXT NOT NULL,
    multiple INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE terme (
    id         TEXT PRIMARY KEY,
    axe_id     TEXT NOT NULL REFERENCES axe(id),
    parent_id  TEXT REFERENCES terme(id),
    libelle    TEXT NOT NULL,
    definition TEXT,
    objet_id   TEXT REFERENCES objet(id),       -- page descriptive éventuelle (ex. concept Notion)
    UNIQUE (axe_id, libelle)
);

CREATE TABLE synonyme (
    terme_id TEXT NOT NULL REFERENCES terme(id) ON DELETE CASCADE,
    texte    TEXT NOT NULL,
    PRIMARY KEY (terme_id, texte)
);

CREATE TABLE axe_type (                          -- règles par type : axes permis / obligatoires
    axe_id      TEXT NOT NULL REFERENCES axe(id),
    type_id     TEXT NOT NULL REFERENCES type(objet_id),
    obligatoire INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (axe_id, type_id)
);

CREATE TABLE classement (
    id         INTEGER PRIMARY KEY,
    objet_id   TEXT NOT NULL REFERENCES objet(id) ON DELETE CASCADE,
    terme_id   TEXT NOT NULL REFERENCES terme(id),
    provenance TEXT NOT NULL DEFAULT 'manuel',  -- manuel (l'emporte) ou calculé
    debut_giga INTEGER, debut_reste INTEGER, debut_precision TEXT, debut_horloge TEXT REFERENCES objet(id),
    fin_giga   INTEGER, fin_reste   INTEGER, fin_precision   TEXT, fin_horloge   TEXT REFERENCES objet(id)
);

-- Relations typées, datées, qualifiées ------------------------------------------------------------
CREATE TABLE type_relation (
    id              TEXT PRIMARY KEY,
    code            TEXT NOT NULL UNIQUE,
    libelle         TEXT NOT NULL,           -- ex. « Scission de »
    libelle_inverse TEXT,                    -- ex. « Scissions » ; NULL si symétrique
    symetrique      INTEGER NOT NULL DEFAULT 0,
    axe_qualificatifs_id TEXT REFERENCES axe(id)   -- vocabulaire propre à ce type de relation
);

CREATE TABLE type_relation_admis (
    type_relation_id TEXT NOT NULL REFERENCES type_relation(id) ON DELETE CASCADE,
    cote             TEXT NOT NULL,          -- source ou cible
    type_id          TEXT NOT NULL REFERENCES type(objet_id),
    PRIMARY KEY (type_relation_id, cote, type_id)
);

CREATE TABLE relation (
    id               INTEGER PRIMARY KEY,
    type_relation_id TEXT NOT NULL REFERENCES type_relation(id),
    source_id        TEXT NOT NULL REFERENCES objet(id) ON DELETE CASCADE,
    cible_id         TEXT NOT NULL REFERENCES objet(id) ON DELETE CASCADE,
    debut_giga INTEGER, debut_reste INTEGER, debut_precision TEXT, debut_horloge TEXT REFERENCES objet(id),
    fin_giga   INTEGER, fin_reste   INTEGER, fin_precision   TEXT, fin_horloge   TEXT REFERENCES objet(id),
    evenement_debut_id TEXT REFERENCES objet(id),
    evenement_fin_id   TEXT REFERENCES objet(id),
    selon_id   TEXT REFERENCES objet(id),
    statut_canonique TEXT,
    ordre      INTEGER
);

CREATE TABLE relation_qualificatif (
    relation_id INTEGER NOT NULL REFERENCES relation(id) ON DELETE CASCADE,
    terme_id    TEXT NOT NULL REFERENCES terme(id),
    PRIMARY KEY (relation_id, terme_id)
);

-- Perceptions -------------------------------------------------------------------------------------
CREATE TABLE perception (
    id            INTEGER PRIMARY KEY,
    porteur_id    TEXT NOT NULL REFERENCES objet(id) ON DELETE CASCADE,
    vise_id       TEXT NOT NULL REFERENCES objet(id) ON DELETE CASCADE,
    nature_id     TEXT REFERENCES terme(id),      -- religieuse, morale, utilitaire…
    justification TEXT,
    debut_giga INTEGER, debut_reste INTEGER, debut_precision TEXT, debut_horloge TEXT REFERENCES objet(id),
    fin_giga   INTEGER, fin_reste   INTEGER, fin_precision   TEXT, fin_horloge   TEXT REFERENCES objet(id),
    statut_canonique TEXT
);

CREATE TABLE perception_qualificatif (
    perception_id INTEGER NOT NULL REFERENCES perception(id) ON DELETE CASCADE,
    terme_id      TEXT NOT NULL REFERENCES terme(id),
    PRIMARY KEY (perception_id, terme_id)
);

-- Lignes temporelles et univers -------------------------------------------------------------------
CREATE TABLE ligne_temporelle (
    objet_id   TEXT PRIMARY KEY REFERENCES objet(id) ON DELETE CASCADE,
    parente_id TEXT REFERENCES ligne_temporelle(objet_id),
    divergence_giga INTEGER, divergence_reste INTEGER, divergence_precision TEXT
);

CREATE TABLE appartenance_ligne (                -- non exclusive : un objet peut traverser plusieurs lignes
    objet_id TEXT NOT NULL REFERENCES objet(id) ON DELETE CASCADE,
    ligne_id TEXT NOT NULL REFERENCES objet(id) ON DELETE CASCADE,
    PRIMARY KEY (objet_id, ligne_id)
);

-- Sources et citations ----------------------------------------------------------------------------
CREATE TABLE citation (
    id           INTEGER PRIMARY KEY,
    source_id    TEXT NOT NULL REFERENCES objet(id),
    cible_table  TEXT NOT NULL,     -- objet, valeur, nom, relation, perception, classement
    cible_id     TEXT NOT NULL,
    localisation TEXT,              -- page, URL, QID, ligne du jeu de données
    extrait      TEXT,
    consulte_le  TEXT,
    certitude_id TEXT REFERENCES terme(id),
    role         TEXT NOT NULL DEFAULT 'confirme'   -- confirme, contredit, nuance
);

-- Articles et conformité --------------------------------------------------------------------------
CREATE TABLE application_article (
    article_id TEXT NOT NULL REFERENCES objet(id) ON DELETE CASCADE,
    cible_id   TEXT NOT NULL REFERENCES objet(id) ON DELETE CASCADE,   -- univers, ligne, type, objet…
    PRIMARY KEY (article_id, cible_id)
);

CREATE TABLE verdict (
    id              INTEGER PRIMARY KEY,
    objet_id        TEXT NOT NULL REFERENCES objet(id) ON DELETE CASCADE,
    article_id      TEXT NOT NULL REFERENCES objet(id) ON DELETE CASCADE,
    version_article TEXT,
    verdict         TEXT NOT NULL,      -- respecté, non respecté, à revérifier
    justification   TEXT,
    verificateur    TEXT NOT NULL,      -- Kothor, Claude, Claudine
    le              TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

-- Historique et propositions ----------------------------------------------------------------------
CREATE TABLE historique (
    id          INTEGER PRIMARY KEY,
    le          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    auteur      TEXT NOT NULL,          -- Kothor, Claude, Claudine, import
    table_nom   TEXT NOT NULL,
    ligne_id    TEXT NOT NULL,
    action      TEXT NOT NULL,          -- création, modification, suppression
    avant       TEXT,                   -- JSON
    apres       TEXT,                   -- JSON
    proposition_id INTEGER REFERENCES proposition(id)
);

CREATE TABLE proposition (
    id          INTEGER PRIMARY KEY,
    auteur      TEXT NOT NULL,
    description TEXT,
    statut      TEXT NOT NULL DEFAULT 'en attente',   -- en attente, acceptée, refusée
    cree_le     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE proposition_changement (
    id             INTEGER PRIMARY KEY,
    proposition_id INTEGER NOT NULL REFERENCES proposition(id) ON DELETE CASCADE,
    operation      TEXT NOT NULL        -- JSON : table, action, identifiant, valeurs
);

-- Recherche plein texte et index ------------------------------------------------------------------
CREATE VIRTUAL TABLE recherche USING fts5(objet_id UNINDEXED, noms, note, tokenize = 'unicode61 remove_diacritics 2');

CREATE INDEX objet_type ON objet(type_id);
CREATE INDEX nom_objet ON nom(objet_id);
CREATE INDEX nom_texte ON nom(texte);
CREATE INDEX valeur_objet ON valeur(objet_id, champ_id);
CREATE INDEX valeur_date ON valeur(date_giga, date_reste);
CREATE INDEX classement_objet ON classement(objet_id);
CREATE INDEX classement_terme ON classement(terme_id);
CREATE INDEX relation_source ON relation(source_id, type_relation_id);
CREATE INDEX relation_cible ON relation(cible_id, type_relation_id);
CREATE INDEX relation_debut ON relation(debut_giga, debut_reste);
CREATE INDEX perception_porteur ON perception(porteur_id);
CREATE INDEX perception_vise ON perception(vise_id);
CREATE INDEX citation_cible ON citation(cible_table, cible_id);
CREATE INDEX citation_source ON citation(source_id);
CREATE INDEX historique_ligne ON historique(table_nom, ligne_id);
CREATE INDEX terme_parent ON terme(parent_id);
CREATE INDEX type_parent ON type(parent_id);
