"""« Essayer une PR » plus rapide : copie légère de la base (sans l'historique ancien) et durée de chaque étape."""

import sqlite3
from pathlib import Path

from omnipotent import essai as es
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer
from tests.test_essai import ICI, adresse_github, attendre, faux_github, faux_telechargement, http, port_libre
from tests.test_essai import depots as _depots

depots = _depots  # la fixture des dépôts « GitHub » de test_essai


def _base_echantillon(tmp_path) -> Path:
    base = tmp_path / "vraie.db"
    cx = ouvrir(base)
    importer(cx, Export(ICI / "echantillon"))
    cx.close()
    return base


def _lignes(chemin, requete):
    cx = sqlite3.connect(chemin)
    try:
        return cx.execute(requete).fetchall()
    finally:
        cx.close()


def test_copie_legere_garde_tout_sauf_l_historique_ancien(tmp_path):
    base = _base_echantillon(tmp_path)
    avant = base.read_bytes()
    tables = [n for (n,) in _lignes(base, "SELECT name FROM sqlite_master WHERE type='table' AND sql NOT LIKE "
                                          "'CREATE VIRTUAL%' AND name NOT LIKE 'sqlite_%'")]
    total = _lignes(base, "SELECT count(*) FROM historique")[0][0]
    assert total > 10
    copie = tmp_path / "essai" / "omnipotent.db"
    es.copier_base(base, copie, historique=5)
    assert base.read_bytes() == avant  # la vraie base n'est pas touchée
    for t in tables:
        if t == "historique":  # seulement les 5 changements les plus récents
            assert _lignes(copie, "SELECT id FROM historique ORDER BY id") == _lignes(
                base, "SELECT id FROM historique ORDER BY id DESC LIMIT 5")[::-1]
        else:  # tout le reste à l'identique
            assert _lignes(copie, f'SELECT * FROM "{t}"') == _lignes(base, f'SELECT * FROM "{t}"'), t
    assert _lignes(copie, "PRAGMA integrity_check") == [("ok",)]
    assert _lignes(copie, "PRAGMA user_version") == _lignes(base, "PRAGMA user_version")
    assert _lignes(copie, "PRAGMA journal_mode") == [("wal",)]
    # même schéma (tables, index, recherche) et recherche plein texte utilisable
    schema = "SELECT type, name, sql FROM sqlite_master ORDER BY type, name"
    assert _lignes(copie, schema) == _lignes(base, schema)
    trouve = "SELECT objet_id FROM recherche WHERE recherche MATCH 'panipo' ORDER BY 1"
    assert _lignes(copie, trouve) == _lignes(base, trouve) != []
    cx = sqlite3.connect(copie)
    cx.execute("INSERT INTO recherche(recherche) VALUES ('integrity-check')")  # erreur si l'index est abîmé
    cx.close()
    # la copie s'ouvre comme une base normale
    ouvrir(copie).close()


def test_copie_legere_avec_compteurs_statistiques_et_declencheurs(tmp_path):
    source = tmp_path / "source.db"
    cx = sqlite3.connect(source)
    cx.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE historique (id INTEGER PRIMARY KEY, texte TEXT);
        CREATE TABLE objet (id INTEGER PRIMARY KEY AUTOINCREMENT, nom TEXT);
        CREATE INDEX objet_nom ON objet(nom);
        CREATE TABLE compte (n INTEGER);
        INSERT INTO compte VALUES (0);
        CREATE TRIGGER compter AFTER INSERT ON objet BEGIN UPDATE compte SET n = n + 1; END;
        CREATE VIRTUAL TABLE recherche USING fts5(nom);
        INSERT INTO objet(nom) VALUES ('Makhno'), ('France');
        DELETE FROM objet WHERE nom = 'France';
        INSERT INTO recherche VALUES ('Makhno');
        INSERT INTO historique(texte) VALUES ('a'), ('b'), ('c');
        PRAGMA user_version = 7;
        ANALYZE;
    """)
    cx.close()
    copie = tmp_path / "copie.db"
    es.copier_base(source, copie, historique=1)
    assert _lignes(copie, "SELECT texte FROM historique") == [("c",)]
    assert _lignes(copie, "SELECT n FROM compte") == [(2,)]  # le déclencheur n'a pas rejoué pendant la copie
    assert _lignes(copie, "SELECT * FROM sqlite_sequence") == [("objet", 2)]  # le compteur continue
    assert _lignes(copie, "SELECT * FROM sqlite_stat1 ORDER BY 1, 2") == _lignes(
        source, "SELECT * FROM sqlite_stat1 ORDER BY 1, 2")
    assert _lignes(copie, "PRAGMA user_version") == [(7,)]
    cx = sqlite3.connect(copie)
    cx.execute("INSERT INTO objet(nom) VALUES ('Paris')")
    cx.commit()
    assert cx.execute("SELECT id FROM objet WHERE nom = 'Paris'").fetchone() == (3,)
    assert cx.execute("SELECT n FROM compte").fetchone() == (3,)  # le déclencheur marche dans la copie
    assert cx.execute("SELECT nom FROM recherche WHERE recherche MATCH 'makhno'").fetchall() == [("Makhno",)]
    cx.close()


def test_copie_complete_sur_demande(tmp_path):
    base = _base_echantillon(tmp_path)
    copie = tmp_path / "complete.db"
    es.copier_base(base, copie, complete=True)
    assert _lignes(copie, "SELECT count(*) FROM historique") == _lignes(base, "SELECT count(*) FROM historique")


def test_l_essai_note_la_duree_de_chaque_etape(depots, tmp_path, monkeypatch, capsys):
    adresse_github(depots)
    monkeypatch.setattr(es, "jeton", lambda code: None)
    monkeypatch.setattr(es, "HISTORIQUE_ESSAI", 3)
    base = _base_echantillon(tmp_path)
    assert _lignes(base, "SELECT count(*) FROM historique")[0][0] > 3
    essais = es.Essais(depots, base, "http://127.0.0.1:8765/", port=port_libre(), api=faux_github,
                       telecharger=faux_telechargement)
    try:
        assert essais.lancer(7, "T")
        attendre(essais, "lance")
        # la copie d'essai est légère : l'historique ancien n'y est pas
        copie = depots / "essais" / "pr-7" / "omnipotent.db"
        assert _lignes(copie, "SELECT count(*) FROM historique") == [(3,)]
        assert http(essais.url + "api/chercher?q=panipo")  # les fiches, elles, y sont
    finally:
        essais.fermer()
    etapes = [texte for texte, _ in essais.durees]
    assert etapes[0] == "Arrêt d'un essai précédent" and etapes[-1] == "Lancement de la version d'essai"
    assert any(t.startswith("Copie de ta base") for t in etapes)
    assert all(d >= 0 for _, d in essais.durees)
    sortie = capsys.readouterr().out  # dans omnipotent.log de la version normale (lancée sans fenêtre)
    assert "Essai de la PR #7 (lancé) : préparé en" in sortie and "Copie de ta base" in sortie
    assert "Essai fermé et sa copie effacée en" in sortie
