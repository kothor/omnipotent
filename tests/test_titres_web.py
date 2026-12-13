"""Sources web : un titre lisible déduit de l'adresse, au lieu de l'adresse brute."""

from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent.__main__ import main
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer
from omnipotent.titres_web import nom_illisible, titre_depuis_url

ICI = Path(__file__).parent


@pytest.mark.parametrize("url, titre", [
    ("https://fr.wikipedia.org/wiki/Nestor_Makhno", "Wikipédia (fr), « Nestor Makhno »"),
    ("https://en.wikipedia.org/wiki/Lietuvos_%C5%ABkininkas", "Wikipédia (en), « Lietuvos ūkininkas »"),
    ("https://fr.m.wikipedia.org/wiki/Makhnovchtchina#Fin", "Wikipédia (fr), « Makhnovchtchina », section « Fin »"),
    ("https://es.wikipedia.org/w/index.php?title=CNT&oldid=1", "Wikipédia (es), « CNT »"),
    ("https://fr.wikisource.org/wiki/La_Conqu%C3%AAte_du_pain", "Wikisource (fr), « La Conquête du pain »"),
    ("https://www.wikidata.org/wiki/Q312857", "Wikidata, Q312857"),
    ("https://www.wikidata.org/wiki/Special:GoToLinkedPage/enwiki/Q24511", "Wikidata, Q24511 (vers Wikipédia en)"),
    ("https://www.ericsson.com/en/about-us/history/the-triumph-of-the-telegraph",
     "ericsson.com, « The triumph of the telegraph »"),
    ("https://english.mst.gov.vn/vietnams-2g-decision-paved-way-for-digital-growth-197144990.htm",
     "english.mst.gov.vn, « Vietnams 2g decision paved way for digital growth »"),
    ("https://beltelecom.by/en/node/955182/printable/print", "beltelecom.by (page 955182)"),
    ("https://ambasadat.gov.al/bulgaria/en/?p=95", "ambasadat.gov.al, « Bulgaria »"),
    ("https://techjaja.com/?p=44897", "techjaja.com (page 44897)"),
    ("http://GlobalSecurity.org", "globalsecurity.org"),
    ("https://exemple.org/b77a83e137", "exemple.org"),
    ("https://www.nber.org/system/files/working_papers/w20829/w20829.pdf", "nber.org, « W20829 »"),
    ("pas une adresse", "pas une adresse"),
])
def test_titre_depuis_url(url, titre):
    assert titre_depuis_url(url) == titre


def test_nom_illisible():
    url = "https://en.wikipedia.org/wiki/Internet_in_Nepal"
    assert nom_illisible(url, url)
    assert nom_illisible("en.wikipedia.org", url)
    assert nom_illisible("Wikidata", "https://www.wikidata.org/wiki/Q42")
    assert not nom_illisible("Wikipédia (en), « Internet in Nepal »", url)
    assert not nom_illisible("Party Facts", "https://partyfacts.herokuapp.com/data/partycodes/42/")


@pytest.fixture
def base(tmp_path):
    chemin = tmp_path / "test.db"
    importer(ouvrir(chemin), Export(ICI / "echantillon"))
    return chemin


def _nom_source(cx, url):
    return cx.execute("SELECT n.texte FROM nom n JOIN valeur v ON v.objet_id=n.objet_id "
                      "AND v.champ_id='champ:Source:url' WHERE v.texte=?", (url,)).fetchone()[0]


def test_source_creee_par_son_adresse_a_un_titre_lisible(base):
    cx = ouvrir(base)
    url = "https://fr.wikipedia.org/wiki/Nestor_Makhno"
    ed.Edition(cx, "Claude").modifier("Talike Panipo", sources=[url])
    assert _nom_source(cx, url) == "Wikipédia (fr), « Nestor Makhno »"
    citations = ed.fiche(ouvrir(base), ed.resoudre(cx, "Talike Panipo"))["citations"]
    assert url in [c["localisation"] for c in citations]  # l'adresse reste dans la citation


def test_import_lien_sans_texte_lisible(base):
    """À l'import, une source dont le texte du lien est l'adresse ou un nom générique prend le titre déduit."""
    cx = ouvrir(base)
    assert _nom_source(cx, "https://www.wikidata.org/wiki/Q2326460") == "Wikidata, Q2326460"


def test_titrer_les_sources_existantes(base, capsys):
    cx = ouvrir(base)
    url = "https://en.wikipedia.org/wiki/Free_Territory"
    ed.Edition(cx, "Claude").modifier("Talike Panipo", sources=[url])
    sid = cx.execute("SELECT objet_id FROM valeur WHERE texte=?", (url,)).fetchone()[0]
    cx.execute("UPDATE nom SET texte=? WHERE objet_id=?", (url, sid))  # comme les sources d'avant
    cx.commit()

    assert main(["--base", str(base), "titrer-sources"]) == 0
    sortie = capsys.readouterr().out
    assert f"{url}  →  Wikipédia (en), « Free Territory »" in sortie and "--appliquer" in sortie
    assert _nom_source(ouvrir(base), url) == url  # rien changé sans --appliquer

    assert main(["--base", str(base), "titrer-sources", "--appliquer"]) == 0
    cx = ouvrir(base)
    assert _nom_source(cx, url) == "Wikipédia (en), « Free Territory »"
    assert "Free Territory" in ed.historique(cx, sid, 5)[0]["resume"]
    assert ed.Edition(cx, "Claude").titrer_sources() == []  # plus rien à faire
