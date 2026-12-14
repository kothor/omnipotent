"""Créer un axe de classement et ses termes (« Domaine technique » : Énergie, Transports…) sans SQL."""

import subprocess
import sys
from pathlib import Path

import pytest

from omnipotent import donnees
from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
FICHE = "Fédération zerugevit"  # fiche inventée de l'échantillon


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def test_creer_un_axe_et_ses_termes(cx):
    e = ed.Edition(cx, "Claude")
    assert e.creer_terme("domaine-technique", "Énergie", nouvel_axe="Domaine technique",
                         definition="production et distribution d'énergie") == "terme:domaine-technique:Énergie"
    e.creer_terme("domaine-technique", "Électricité", parent="Énergie")
    assert cx.execute("SELECT libelle FROM axe WHERE code='domaine-technique'").fetchone()[0] == "Domaine technique"
    assert ed.lister_termes(cx, "domaine-technique") == ["Électricité", "Énergie"]
    assert cx.execute("SELECT parent_id FROM terme WHERE libelle='Électricité'").fetchone()[0] \
        == "terme:domaine-technique:Énergie"
    # le terme sert tout de suite à classer une fiche
    e.modifier(FICHE, classer=["domaine-technique:Énergie"])
    assert cx.execute("SELECT count(*) FROM classement WHERE terme_id='terme:domaine-technique:Énergie'").fetchone()[0] \
        == 1


def test_refus(cx):
    e = ed.Edition(cx, "Claude")
    with pytest.raises(ed.ErreurEdition, match="axe inconnu"):
        e.creer_terme("domaine-technique", "Énergie")
    e.creer_terme("domaine-technique", "Énergie", nouvel_axe="Domaine technique")
    with pytest.raises(ed.ErreurEdition, match="existe déjà"):
        e.creer_terme("domaine-technique", "énergie")
    with pytest.raises(ed.ErreurEdition, match="existe déjà"):
        e.creer_terme("domaine-technique", "Transports", nouvel_axe="Domaine technique")
    with pytest.raises(ed.ErreurEdition, match="parent inconnu"):
        e.creer_terme("domaine-technique", "Rail", parent="Transports")
    assert ed.lister_termes(cx, "domaine-technique") == ["Énergie"]  # rien d'écrit par les refus


def test_rangé_dans_les_donnees(cx, tmp_path):
    """L'axe et les termes partent dans les catalogues texte et reviennent à la reconstruction."""
    e = ed.Edition(cx, "Claude")
    e.creer_terme("domaine-technique", "Transports", nouvel_axe="Domaine technique")
    e.modifier(FICHE, classer=["domaine-technique:Transports"])
    d, base = tmp_path / "d", tmp_path / "b.sqlite"
    donnees.ecrire(cx, d)
    assert "Domaine technique" in (d / "catalogues" / "axe.jsonl").read_text(encoding="utf-8")
    donnees.lire(d, base)
    c2 = ouvrir(base)
    assert ed.lister_termes(c2, "domaine-technique") == ["Transports"]
    assert c2.execute("SELECT count(*) FROM classement WHERE terme_id='terme:domaine-technique:Transports'"
                      ).fetchone()[0] == 1


def test_commandes(cx, tmp_path):
    d, base = tmp_path / "d", tmp_path / "b.sqlite"
    donnees.ecrire(cx, d)
    donnees.lire(d, base)
    om = [sys.executable, "-m", "omnipotent", "--donnees", str(d), "--base", str(base)]

    def lancer(*args):
        r = subprocess.run(om + list(args), capture_output=True, text=True, encoding="utf-8", check=False)
        assert r.returncode == 0, r.stderr
        return r.stdout

    lancer("terme", "domaine-technique", "Énergie", "--creer", "--nouvel-axe", "Domaine technique")
    lancer("terme", "domaine-technique", "Transports", "--creer")
    assert lancer("termes", "domaine-technique").split("\n")[:2] == ["Transports", "Énergie"]
    assert "domaine-technique : Domaine technique" in lancer("termes")
