"""Retirer un tag (terme) qui ne sert plus : « terme AXE TERME --supprimer » (Kothor, 16/12 : tags vides, doublons)."""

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


def test_retire_un_tag_vide_et_ses_regles(cx, tmp_path):
    e = ed.Edition(cx, "Claude")
    e.creer_terme("domaine-technique", "Énergie", nouvel_axe="Domaine technique")
    e.creer_terme("domaine-technique", "Transports")
    e.regler_tag("domaine-technique:Énergie", {"domaine-technique:Transports": "interdit"})
    assert e.supprimer_terme("domaine-technique", "énergie") == {"id": "terme:domaine-technique:Énergie",
                                                                 "regles": 1}
    assert ed.lister_termes(cx, "domaine-technique") == ["Transports"]
    assert cx.execute("SELECT count(*) FROM tag_regle").fetchone()[0] == 0
    d, base = tmp_path / "d", tmp_path / "b.sqlite"  # parti des catalogues texte aussi
    donnees.ecrire(cx, d)
    donnees.lire(d, base)
    assert ed.lister_termes(ouvrir(base), "domaine-technique") == ["Transports"]


def test_refuse_un_tag_qui_sert(cx):
    e = ed.Edition(cx, "Claude")
    e.creer_terme("domaine-technique", "Énergie", nouvel_axe="Domaine technique")
    e.creer_terme("domaine-technique", "Électricité", parent="Énergie")
    with pytest.raises(ed.ErreurEdition, match="regroupe encore : Électricité"):
        e.supprimer_terme("domaine-technique", "Énergie")
    e.modifier(FICHE, classer=["domaine-technique:Électricité"])
    with pytest.raises(ed.ErreurEdition, match="classe encore 1 fiche"):
        e.supprimer_terme("domaine-technique", "Électricité")
    e.regler_tags_modele("Faction", {"domaine-technique:Énergie": "obligatoire"})
    e.modifier(FICHE, declasser=["domaine-technique:Électricité"])
    e.supprimer_terme("domaine-technique", "Électricité")
    with pytest.raises(ed.ErreurEdition, match="posé sur les modèles : Faction"):
        e.supprimer_terme("domaine-technique", "Énergie")
    with pytest.raises(ed.ErreurEdition, match="terme inconnu"):
        e.supprimer_terme("domaine-technique", "Rail")
    assert ed.lister_termes(cx, "domaine-technique") == ["Énergie"]


def test_refuse_le_tag_d_un_modele(cx):
    e = ed.Edition(cx, "Claude")
    e.creer_tags_de_modeles()
    axe, nom = cx.execute("SELECT a.code, t.libelle FROM terme t JOIN axe a ON a.id = t.axe_id "
                          "WHERE t.modele_id IS NOT NULL").fetchone()
    with pytest.raises(ed.ErreurEdition, match="tag d'un modèle"):
        e.supprimer_terme(axe, nom)


def test_commande(cx, tmp_path):
    e = ed.Edition(cx, "Claude")
    e.creer_terme("domaine-technique", "Énergie", nouvel_axe="Domaine technique")
    d, base = tmp_path / "d", tmp_path / "b.sqlite"
    donnees.ecrire(cx, d)
    donnees.lire(d, base)
    r = subprocess.run([sys.executable, "-m", "omnipotent", "--donnees", str(d), "--base", str(base), "terme",
                        "domaine-technique", "Énergie", "--supprimer"],
                       capture_output=True, text=True, encoding="utf-8", check=False)
    assert r.returncode == 0, r.stderr
    assert "Terme retiré" in r.stdout
    assert ed.lister_termes(ouvrir(base), "domaine-technique") == []
