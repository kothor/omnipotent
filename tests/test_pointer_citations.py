"""Commande « pointer-citations » : chaque citation d'une source reçoit le repère de sa ligne dans le jeu de
données joint (« obsid=… »), d'après l'extrait, la date de la fiche ou une liste de correspondances."""

import subprocess
import sys
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import fichiers, masse
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
RACINE = ICI.parent
# à la façon d'Archigos : « Panipo » a deux mandats (même leadid), « Zecat » deux homonymes (leadid différents)
TAB = (b"obsid\tleadid\tleader\tstartdate\tenddate\n"
       b"AAA-1900\tL1\tTalike\t1900-01-01\t1905-03-04\n"
       b"AAA-1910\tL2\tPanipo\t1910-05-02\t1912-01-01\n"
       b"AAA-1920\tL2\tPanipo\t1920-06-03\t1921-01-01\n"
       b"BBB-1930\tL3\tZecat\t1930-01-01\t1931-01-01\n"
       b"CCC-1940\tL4\tZecat\t1940-01-01\t1941-01-01\n")


@pytest.fixture
def jeu(tmp_path):
    cx = ouvrir(":memory:")
    importer(cx, Export(ICI / "echantillon"))
    e = ed.Edition(cx, "Claude")
    source = e.creer("Page web", "Archigos (essai)", sources=[])
    dossier = tmp_path / "fichiers"
    chemin = fichiers.ranger(dossier, TAB, "archigos.tab", tableaux=True)
    e.joindre(source, chemin, "archigos.tab")

    def citer(nom, extrait, date=None):
        o = e.creer("Événement", nom, sources=[source], extrait=extrait,
                    champs={"début": date} if date else None)
        return o
    fiches = {
        "unique": citer("Arrivée de Talike", "« Talike »"),
        "date": citer("Arrivée de Panipo (1920)", "« Panipo »", "1920-06-03"),
        "repli": citer("Panipo, dirigeant", "« Panipo »"),
        "ambigu": citer("Zecat, dirigeant", "« Zecat »"),
        "vide": citer("Sans extrait", None),
        "inconnu": citer("Inconnu", "« Personne »"),
    }
    return e, source, dossier, fiches


def repere(e, o):
    return ed.fiche(e.cx, o)["citations"][0]["localisation"]


def test_apercu_puis_application(jeu):
    e, source, dossier, f = jeu
    b = masse.pointer_citations(e, source, [dossier], "leader", "obsid", ["startdate", "enddate"], "leadid")
    assert not b.applique and b.compte == 3
    assert repere(e, f["unique"]) is None  # aperçu : rien n'est écrit
    raisons = {x[1]: x[3] for x in b.refus}
    assert raisons["Zecat, dirigeant"].startswith("ambigu : 2 lignes")
    assert raisons["Sans extrait"] == "pas d'extrait" and raisons["Inconnu"] == "aucune ligne pour l'extrait"
    b = masse.pointer_citations(e, source, [dossier], "leader", "obsid", ["startdate", "enddate"], "leadid",
                                appliquer=True)
    assert b.applique and b.compte == 3
    assert repere(e, f["unique"]) == "obsid=AAA-1900"
    assert repere(e, f["date"]) == "obsid=AAA-1920"  # la date de la fiche départage les deux mandats
    assert repere(e, f["repli"]) == "leadid=L2"  # même dirigeant, deux mandats : repère sur lui
    assert repere(e, f["ambigu"]) is None
    assert ed.fiche(e.cx, f["unique"])["citations"][0]["tableau"]  # lien vers la ligne dans l'interface
    assert ed.historique(e.cx, f["unique"], 1)[0]["auteur"] == "Claude"
    # relancée : les repères posés ne bougent plus
    assert masse.pointer_citations(e, source, [dossier], "leader", "obsid", appliquer=True).compte == 0


def test_correspondances_passent_avant_l_extrait(jeu, tmp_path):
    e, source, dossier, f = jeu
    t = tmp_path / "corr.tsv"
    t.write_text(f"# réglés à la main\nZecat, dirigeant\tobsid=CCC-1940\n{f['vide']}\tligne 4\n"
                 "Inconnu\tobsid=ZZZ\n", encoding="utf-8")
    corr = masse.lire_correspondances(t)
    b = masse.pointer_citations(e, source, [dossier], "leader", "obsid", correspondances=corr, appliquer=True)
    assert repere(e, f["ambigu"]) == "obsid=CCC-1940" and repere(e, f["vide"]) == "ligne 4"
    assert any(x[1] == "Inconnu" and "aucune ligne" in x[3] for x in b.refus)
    # sans --remplacer, un repère posé reste
    masse.pointer_citations(e, source, [dossier], "leader", "obsid", appliquer=True)
    assert repere(e, f["ambigu"]) == "obsid=CCC-1940"


def test_erreurs_claires(jeu):
    e, source, dossier, _ = jeu
    with pytest.raises(ed.ErreurEdition, match="pas de colonne « pays »"):
        masse.pointer_citations(e, source, [dossier], "pays")
    autre = e.creer("Page web", "Sans jeu")
    with pytest.raises(ed.ErreurEdition, match="pas de jeu de données joint"):
        masse.pointer_citations(e, autre, [dossier], "leader")


def test_ligne_de_commande(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    (tmp_path / "archigos.tab").write_bytes(TAB)
    (tmp_path / "donnees").mkdir()
    commun = [sys.executable, "-m", "omnipotent", "--base", str(base), "--donnees", str(tmp_path / "donnees")]
    lancer = lambda *x: subprocess.run([*commun, *x], capture_output=True, text=True, cwd=RACINE, check=False)
    assert lancer("creer", "Page web", "Archigos (essai)").returncode == 0
    assert lancer("joindre", "Archigos (essai)", str(tmp_path / "archigos.tab")).returncode == 0
    r = lancer("creer", "Événement", "Arrivée de Talike", "--source", "Archigos (essai)", "--extrait", "« Talike »")
    assert r.returncode == 0, r.stderr
    r = lancer("pointer-citations", "Archigos (essai)", "--colonne", "leader", "--cle", "obsid", "--appliquer",
               "--journal", str(tmp_path / "j"))
    assert r.returncode == 0, r.stderr
    assert "1 changement(s)" in r.stdout and list((tmp_path / "j").glob("*_pointer-citations.tsv"))
    cx = ouvrir(base)
    assert ed.fiche(cx, ed.resoudre(cx, "Arrivée de Talike"))["citations"][0]["localisation"] == "obsid=AAA-1900"
