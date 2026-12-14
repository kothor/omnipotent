"""Catalogue regroupé : « terme --creer » (ex-nouveau-terme), « type-lien » (ex-nouveau-lien et
renommer-type-lien), « modele CIBLE --fondre » (ex-fondre-modeles)."""

import subprocess
import sys
from pathlib import Path

import pytest

from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent


@pytest.fixture
def chemin(tmp_path):
    cx = ouvrir(tmp_path / "t.db")
    importer(cx, Export(ICI / "echantillon"))
    cx.close()
    return tmp_path / "t.db"


def _cli(chemin, *args, ok=True):
    r = subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(chemin),
                        "--donnees", str(chemin.parent / "sans-donnees"), *args],
                       capture_output=True, text=True, encoding="utf-8", check=False)
    assert (r.returncode == 0) == ok, r.stderr + r.stdout
    return r.stdout + r.stderr


def test_terme_cree_puis_modifie(chemin):
    _cli(chemin, "terme", "domaine-technique", "Énergie", "--creer", "--nouvel-axe", "Domaine technique")
    _cli(chemin, "terme", "domaine-technique", "Transports", "--creer", "--parent", "Énergie")
    assert "Transports" in _cli(chemin, "termes", "domaine-technique")
    _cli(chemin, "terme", "domaine-technique", "Transports", "--renommer", "Mobilité")
    assert "Mobilité" in _cli(chemin, "termes", "domaine-technique")
    assert "seulement avec --creer" in _cli(chemin, "terme", "domaine-technique", "Mobilité", "--nouvel-axe", "X",
                                            ok=False)


def test_type_lien_cree_puis_renomme(chemin):
    _cli(chemin, "type-lien", "Essai:Métropole", "--creer", "Métropole", "--inverse", "Colonies",
         "--sans-reciproque")
    _cli(chemin, "type-lien", "Essai:Métropole", "--libelle", "Métropole de", "--inverse", "Possessions")
    cx = ouvrir(chemin)
    r = cx.execute("SELECT libelle, libelle_inverse, sans_reciproque FROM type_relation WHERE code='Essai:Métropole'")
    assert tuple(r.fetchone()) == ("Métropole de", "Possessions", 1)
    cx.close()
    assert "rien à changer" in _cli(chemin, "type-lien", "Essai:Métropole", ok=False)
    assert "seulement avec --creer" in _cli(chemin, "type-lien", "Essai:Métropole", "--symetrique", ok=False)


def test_modele_fondre_apercu_puis_appliquer(chemin):
    j = str(chemin.parent / "j")
    sortie = _cli(chemin, "modele", "Territoire", "--fondre", "Région,Macro-région", "--journal", j)
    assert "aperçu" in sortie
    assert "fait." in _cli(chemin, "modele", "Territoire", "--fondre", "Région,Macro-région", "--appliquer",
                           "--journal", j)


def test_les_anciennes_commandes_du_catalogue_ont_disparu(chemin):
    aide = _cli(chemin, "-h")
    for ancienne in ("nouveau-terme", "nouveau-lien", "renommer-type-lien", "fondre-modeles"):
        assert ancienne not in aide


def test_type_lien_supprimer_seulement_s_il_ne_sert_pas(chemin):
    _cli(chemin, "type-lien", "Essai:Vide", "--creer", "Vide de", "--inverse", "Vides")
    _cli(chemin, "modele", "Faction", "--regle", "Essai:Vide=interdit")
    sortie = _cli(chemin, "type-lien", "Essai:Vide", "--supprimer")
    assert "retiré du catalogue" in sortie and "1 règle(s)" in sortie
    cx = ouvrir(chemin)
    assert not cx.execute("SELECT 1 FROM type_relation WHERE code='Essai:Vide'").fetchone()
    assert not cx.execute("SELECT 1 FROM regle_lien WHERE type_relation_id='rel:Essai:Vide'").fetchone()
    cx.close()
    assert "sert encore à 4 lien(s)" in _cli(chemin, "type-lien", "Factions:Scission de", "--supprimer", ok=False)
    assert "inconnu" in _cli(chemin, "type-lien", "Essai:Vide", "--supprimer", ok=False)
