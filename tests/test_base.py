import sqlite3

import pytest

from omnipotent.base import migrations, ouvrir

TABLES_ATTENDUES = {
    "objet", "nom", "note", "piece_jointe", "type", "champ", "valeur", "axe", "terme", "synonyme",
    "axe_type", "classement", "type_relation", "type_relation_admis", "relation", "relation_qualificatif",
    "perception", "perception_qualificatif", "ligne_temporelle", "appartenance_ligne", "citation",
    "application_article", "verdict", "historique", "proposition", "proposition_changement", "recherche",
}


def test_migrations_numerotees_sans_trou():
    numeros = [n for n, _ in migrations()]
    assert numeros == list(range(1, len(numeros) + 1))


def test_schema_complet():
    cx = ouvrir()
    tables = {r[0] for r in cx.execute("SELECT name FROM sqlite_master WHERE type IN ('table')")}
    assert TABLES_ATTENDUES <= tables
    assert cx.execute("PRAGMA user_version").fetchone()[0] == len(migrations())


def test_reouverture_sans_rejouer(tmp_path):
    chemin = tmp_path / "base.db"
    ouvrir(chemin).close()
    cx = ouvrir(chemin)
    assert cx.execute("PRAGMA user_version").fetchone()[0] == len(migrations())


def test_cles_etrangeres_actives():
    cx = ouvrir()
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        cx.execute("INSERT INTO nom (objet_id, texte) VALUES ('inexistant', 'x')")


def test_type_et_objet_s_amorcent():
    """Le type « Type » est lui-même un objet de type « Type » (contrainte différée)."""
    cx = ouvrir()
    cx.execute("BEGIN")
    cx.execute("INSERT INTO type (objet_id, code) VALUES ('t-type', 'Type')")
    cx.execute("INSERT INTO objet (id, type_id) VALUES ('t-type', 't-type')")
    cx.execute("COMMIT")
    assert cx.execute("SELECT count(*) FROM objet").fetchone()[0] == 1


def test_recherche_sans_accents():
    cx = ouvrir()
    cx.execute("INSERT INTO recherche (objet_id, noms, note) VALUES ('o1', 'Fédération arabe', '')")
    assert cx.execute("SELECT objet_id FROM recherche WHERE recherche MATCH 'federation'").fetchone()[0] == "o1"
