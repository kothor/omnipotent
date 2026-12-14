"""Plusieurs jeux de données joints à une même source (ex. les quatre fichiers de guerres de Correlates of
War) : le repère nomme le fichier entre crochets, « [Intra.csv] WarNum=500 »."""

from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import fichiers, masse, tableaux
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
INTER = b"WarNum,WarName\n1,Guerre de Talike\n2,Guerre de Panipo\n"
INTRA = b"WarNum,WarName\n500,Revolte de Zecat\n501,Guerre de Panipo\n"


def test_repere_avec_fichier_entre_crochets():
    assert tableaux.separer("[Intra.csv] WarNum=500") == ("Intra.csv", "WarNum=500")
    assert tableaux.separer("WarNum=500") == (None, "WarNum=500")
    assert tableaux.est_repere("[Intra.csv] WarNum=500") and tableaux.est_repere("[Intra.csv] ligne 2")
    e, lignes = tableaux.analyser(INTRA, "intra.csv")
    assert tableaux.trouver(e, lignes, "[Intra.csv] WarNum=501") == [2]


@pytest.fixture
def source(tmp_path):
    cx = ouvrir(":memory:")
    importer(cx, Export(ICI / "echantillon"))
    e = ed.Edition(cx, "Claude")
    s = e.creer("Page web", "Guerres COW (essai)")
    dossier = tmp_path / "fichiers"
    for nom, contenu in (("Inter.csv", INTER), ("Intra.csv", INTRA)):
        e.joindre(s, fichiers.ranger(dossier, contenu, nom, tableaux=True), nom)
    return e, s, dossier


def test_citation_ouvre_le_fichier_nomme(source):
    e, s, _ = source
    inter = ed.jeu_de_donnees(e.cx, s, "inter.csv")
    assert inter and inter != ed.jeu_de_donnees(e.cx, s)  # sans nom : le dernier joint (Intra)
    o = e.creer("Événement", "Guerre de Talike", sources=[s])
    e.modifier_citation(o, 1, localisation="[Inter.csv] WarNum=1")
    assert ed.fiche(e.cx, o)["citations"][0]["tableau"] == inter


def test_pointer_citations_par_fichier(source):
    e, s, dossier = source
    a = e.creer("Événement", "Révolte", sources=[s], extrait="« Revolte de Zecat »")
    b = e.creer("Événement", "Panipo", sources=[s], extrait="« Guerre de Panipo »")
    with pytest.raises(ed.ErreurEdition, match="plusieurs jeux de données"):
        masse.pointer_citations(e, s, [dossier], "WarName", "WarNum")
    r = masse.pointer_citations(e, s, [dossier], "WarName", "WarNum", fichier="Intra.csv", appliquer=True)
    assert r.compte == 2
    assert ed.fiche(e.cx, a)["citations"][0]["localisation"] == "[Intra.csv] WarNum=500"
    # déjà pointée : la passe sur l'autre fichier n'y touche pas
    assert masse.pointer_citations(e, s, [dossier], "WarName", "WarNum", fichier="Inter.csv",
                                   appliquer=True).compte == 0
    assert ed.fiche(e.cx, b)["citations"][0]["localisation"] == "[Intra.csv] WarNum=501"


def test_correspondances_qui_nomment_le_fichier(source):
    e, s, dossier = source
    a = e.creer("Événement", "Révolte", sources=[s])
    corr = {a: "[Intra.csv] WarNum=500"}
    r = masse.pointer_citations(e, s, [dossier], "WarName", "WarNum", correspondances=corr, fichier="Inter.csv",
                                appliquer=True)
    assert r.compte == 0  # correspondance pour l'autre fichier : laissée pour sa passe
    r = masse.pointer_citations(e, s, [dossier], "WarName", "WarNum", correspondances=corr, fichier="Intra.csv",
                                appliquer=True)
    assert r.compte == 1
    assert ed.fiche(e.cx, a)["citations"][0]["localisation"] == "[Intra.csv] WarNum=500"
