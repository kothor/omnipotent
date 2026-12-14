"""Changer une citation existante (commentaire, localisation…) : commande « citation » et Edition.modifier_citation."""

from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent.__main__ import main
from omnipotent.base import ouvrir
from omnipotent.donnees import ecrire, lire
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent


@pytest.fixture
def base(tmp_path):
    chemin = tmp_path / "test.db"
    importer(ouvrir(chemin), Export(ICI / "echantillon"))
    return chemin


def citation(cx, nom: str, rang: int) -> dict:
    o = ed.resoudre(cx, nom)
    return dict(cx.execute("SELECT * FROM citation WHERE cible_table='objet' AND cible_id=? AND rang=?",
                           (o, rang)).fetchone())


def test_ajout_au_commentaire_garde_la_source_et_historise(base):
    cx = ouvrir(base)
    avant = citation(cx, "Tuta", 2)
    ed.Edition(cx, "Claude").modifier_citation("Tuta", 2, ajout_commentaire="Sections lues : Biographie.")
    apres = citation(cx, "Tuta", 2)
    assert apres["commentaire"] == avant["commentaire"] + " Sections lues : Biographie."
    assert (apres["source_id"], apres["localisation"], apres["extrait"]) == \
        (avant["source_id"], avant["localisation"], avant["extrait"])
    h = cx.execute("SELECT auteur, avant, apres FROM historique WHERE ligne_id=? ORDER BY id DESC LIMIT 1",
                   (ed.resoudre(cx, "Tuta"),)).fetchone()
    assert h["auteur"] == "Claude" and "Sections lues" in h["apres"] and "Sections lues" not in h["avant"]


def test_remplacer_et_vider_un_champ(base):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Claude")
    e.modifier_citation("Tuta", 1, localisation="https://vekemagib.exemple.org/autre", commentaire="")
    c = citation(cx, "Tuta", 1)
    assert c["localisation"] == "https://vekemagib.exemple.org/autre" and c["commentaire"] is None


def test_refus_rang_absent_rien_a_modifier_champ_inconnu(base):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Claude")
    with pytest.raises(ed.ErreurEdition, match="pas de citation n° 99"):
        e.modifier_citation("Tuta", 99, commentaire="x")
    with pytest.raises(ed.ErreurEdition, match="rien à modifier"):
        e.modifier_citation("Tuta", 1, commentaire=citation(cx, "Tuta", 1)["commentaire"])
    with pytest.raises(ed.ErreurEdition, match="inconnu"):
        e.modifier_citation("Tuta", 1, source="x")


def test_commande_citation_et_envoi_des_donnees(base, tmp_path, capsys):
    assert main(["--base", str(base), "citation", "Tuta", "3", "--ajout-commentaire", "Adresse : www.exemple.org"]) == 0
    assert "Citation n° 3 modifiée" in capsys.readouterr().out
    cx = ouvrir(base)
    assert citation(cx, "Tuta", 3)["commentaire"].endswith("Adresse : www.exemple.org")
    # la citation changée part avec les données texte et revient à l'identique
    dossier = tmp_path / "donnees"
    ecrire(cx, dossier)
    autre = lire(dossier, tmp_path / "autre.db")
    assert citation(autre, "Tuta", 3)["commentaire"].endswith("Adresse : www.exemple.org")
