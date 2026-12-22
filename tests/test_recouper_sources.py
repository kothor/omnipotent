"""Recouper les sources (Kothor, 22/12) : des sources indépendantes en apparence peuvent servir les mêmes intérêts.
Une source dit d'où elle parle en pointant vers des fiches (factions, personnages… : toute propriété « fiches » du
modèle Source, rien en dur), et de proche en proche vers leurs éléments parents ; deux sources qui remontent à une
même fiche sont du même camp. La valeur retenue d'office est celle qu'appuient le plus de camps (fiabilité en
départage)."""

from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.edition import recoupement
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent


@pytest.fixture
def e():
    cx = ouvrir(":memory:")
    importer(cx, Export(ICI / "echantillon"))
    e = ed.Edition(cx, "Claude")
    e.creer_type_relation("Source:Liée à", "Liée à")
    e.creer_type_relation("Essai:Possédé par", "Possédé par", role="parent")  # un « Élément parent »
    for nom in ("Groupe de presse", "Journal A", "Syndicat"):
        e.creer("Faction", nom)
    e.lier("Journal A", "Essai:Possédé par", "Groupe de presse")
    e.creer("Événement", "Traité d'essai", champs={"début": "1802"})
    return e


def _source(e, url, *fiches):
    e.citer("Traité d'essai", [url])  # crée la source
    s = next(c["source_id"] for c in ed.fiche(e.cx, ed.resoudre(e.cx, "Traité d'essai"))["citations"]
             if c["localisation"] == url)
    for f in fiches:
        e.lier(s, "Source:Liée à", f)
    return s


def test_meme_fiche_meme_camp_et_remontee_par_les_parents(e):
    a = _source(e, "https://a.org/1", "Journal A")
    b = _source(e, "https://b.org/1", "Groupe de presse")
    c = _source(e, "https://c.org/1", "Syndicat")
    d = _source(e, "https://d.org/1")  # ne dit pas d'où elle parle
    assert "Groupe de presse" in {ed.nom_principal(e.cx, x) for x in recoupement.ancrages(e.cx, a)}
    assert recoupement.camps(e.cx, [a, b, c, d]) == [[a, b], [c], [d]]


def test_valeur_des_camps_les_plus_nombreux_retenue(e):
    _source(e, "https://archives.org", "Syndicat")
    e.citer("Traité d'essai", ["https://archives.org"], sur="début")  # 1802 : un camp (le syndicat)
    # deux sources du même camp (Journal A et le groupe qui le possède) disent 1803 : un seul camp
    _source(e, "https://journal-a.org", "Journal A")
    _source(e, "https://groupe.org", "Groupe de presse")
    e.citer("Traité d'essai", ["https://journal-a.org"], sur="début", valeur="1803")
    e.citer("Traité d'essai", ["https://groupe.org"], sur="début", valeur="1803")
    f = ed.fiche(e.cx, ed.resoudre(e.cx, "Traité d'essai"))
    assert [c["valeur"] for c in f["champs"] if c["champ"] == "début"] == ["1802"]  # 1 camp contre 1 : rien
    assert f["desaccords"][0]["camps"] == 1 and f["desaccords"][0]["autres"][0]["camps"] == 1
    # une source d'un camp de plus (qui ne dit pas d'où elle parle) dit aussi 1803 : 2 camps contre 1
    _source(e, "https://autre.org")
    e.citer("Traité d'essai", ["https://autre.org"], sur="début", valeur="1803")
    f = ed.fiche(e.cx, ed.resoudre(e.cx, "Traité d'essai"))
    assert [c["valeur"] for c in f["champs"] if c["champ"] == "début"] == ["1803"]
    assert [r for r in f["recoupements"] if r["sur"] == "début"] == [
        {"sur": "début", "valeur": "1803", "sources": 3, "camps": 2, "non_situees": 1}]


def test_valeur_sans_source_pas_remplacee_par_une_seule_source(e):
    _source(e, "https://seule.org", "Syndicat")
    e.citer("Traité d'essai", ["https://seule.org"], sur="début", valeur="1803")
    f = ed.fiche(e.cx, ed.resoudre(e.cx, "Traité d'essai"))
    assert [c["valeur"] for c in f["champs"] if c["champ"] == "début"] == ["1802"]


def test_fiche_dit_d_ou_parle_chaque_source(e):
    """Maquette acceptée par Kothor (22/12) : dans les Sources, « camp : … » (les fiches que la source désigne) ou
    « non située »."""
    _source(e, "https://journal-a.org", "Journal A")
    _source(e, "https://seule.org")
    e.citer("Traité d'essai", ["https://journal-a.org"], sur="début")
    e.citer("Traité d'essai", ["https://seule.org"], sur="début")
    f = ed.fiche(e.cx, ed.resoudre(e.cx, "Traité d'essai"))
    situees = {c["localisation"]: [a["nom"] for a in c["situee"]] for c in f["citations_proprietes"]}
    assert situees == {"https://journal-a.org": ["Journal A"], "https://seule.org": []}
    assert all("situee" in c for c in f["citations"])
