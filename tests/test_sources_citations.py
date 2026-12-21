"""Sources et citations (Kothor, 18/12) : une source = une référence (la même page écrite autrement retombe sur la
même source), une citation = l'endroit cité, l'extrait, la traduction, le commentaire et le sens ; elle appuie la
fiche entière ou une de ses propriétés (« --sur ») ; pas de citation en double ; fondre deux sources reporte leurs
citations ; filtre « --sans-source »."""

import subprocess
import sys
from pathlib import Path

import pytest

from omnipotent import donnees, masse, references
from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
RACINE = ICI.parent
URL = "https://en.wikipedia.org/wiki/Treaty_of_Bassein_(1802)"


@pytest.fixture
def e():
    cx = ouvrir(":memory:")
    importer(cx, Export(ICI / "echantillon"))
    e = ed.Edition(cx, "Claude")
    ev = e.creer("Événement", "Traité d'essai", champs={"début": "1802"})
    e.lier(ev, "Histoire:Personnages", "Talike Panipo")
    return e


def _sources_url(cx):
    return cx.execute("SELECT count(*) FROM valeur WHERE champ_id = 'champ:Source:url'").fetchone()[0]


def test_cle_url_meme_page_ecrite_autrement():
    autres = ["https://en.wikipedia.org/wiki/Treaty_of_Bassein_%281802%29",
              "http://www.en.wikipedia.org/wiki/Treaty_of_Bassein_(1802)/",
              "https://en.m.wikipedia.org/wiki/Treaty of Bassein (1802)#Terms"]
    assert {references.cle_url(u) for u in autres} == {references.cle_url(URL)}
    assert references.cle_url(URL) != references.cle_url("https://fr.wikipedia.org/wiki/Treaty_of_Bassein_(1802)")


def test_meme_adresse_autrement_ecrite_meme_source(e):
    a = e.creer("Personnage", "Essai A", sources=[URL])
    avant = _sources_url(e.cx)
    b = e.creer("Personnage", "Essai B", sources=["https://en.m.wikipedia.org/wiki/Treaty_of_Bassein_%281802%29"])
    assert _sources_url(e.cx) == avant
    sa, sb = (ed.fiche(e.cx, o)["citations"][0]["source_id"] for o in (a, b))
    assert sa == sb


def test_pas_de_citation_en_double(e):
    o = e.creer("Personnage", "Essai", sources=[URL], extrait="« texte »")
    assert e.citer(o, ["https://en.wikipedia.org/wiki/Treaty_of_Bassein_%281802%29"], "« texte »") == 0
    assert e.citer(o, [URL], "« autre passage »") == 1
    assert len(ed.fiche(e.cx, o)["citations"]) == 2


def test_citation_complete_et_sur_une_propriete(e):
    o = e.creer("Personnage", "Essai", sources=[])
    e.citer(o, [URL], "« passage »", localisation="p. 12", traduction="passage", commentaire="lu le 21/12",
            role="nuance")
    c = ed.fiche(e.cx, o)["citations"][0]
    assert (c["localisation"], c["traduction"], c["commentaire"], c["role"]) == ("p. 12", "passage", "lu le 21/12",
                                                                                  "nuance")
    ev = ed.resoudre(e.cx, "Traité d'essai")
    e.citer(ev, [URL], sur="début", localisation="§ Terms")
    e.citer(ev, [URL], sur="Personnages=Talike Panipo")
    f = ed.fiche(e.cx, ev)
    assert [(c["sur"], c["valeur"], c["localisation"]) for c in f["citations_proprietes"]] == [
        ("début", "1802", "§ Terms"), ("Personnages", "Talike Panipo", URL)]
    assert f["citations"] == []  # la fiche entière n'est pas citée
    assert "source ajoutée sur début (1802)" in f["historique"][1]["resume"]


def test_propriete_ambigue_ou_absente_refusee(e):
    ev = ed.resoudre(e.cx, "Traité d'essai")
    e.lier(ev, "Histoire:Personnages", "Tuta")
    with pytest.raises(ed.ErreurEdition, match="plusieurs valeurs"):
        e.citer(ev, [URL], sur="Personnages")
    with pytest.raises(ed.ErreurEdition, match="pas de propriété"):
        e.citer(ev, [URL], sur="Inexistante")


def test_changer_et_retirer_une_citation_de_propriete(e):
    ev = ed.resoudre(e.cx, "Traité d'essai")
    e.citer(ev, [URL], sur="début")
    e.modifier_citation(ev, 1, sur="début", role="contredit", localisation="p. 3")
    c = ed.fiche(e.cx, ev)["citations_proprietes"][0]
    assert (c["role"], c["localisation"]) == ("contredit", "p. 3")
    e.modifier_citation(ev, 1, sur="début", retirer=True)
    assert ed.fiche(e.cx, ev)["citations_proprietes"] == []


def test_citations_de_proprietes_gardees_dans_les_fichiers(e, tmp_path):
    ev = ed.resoudre(e.cx, "Traité d'essai")
    e.citer(ev, [URL], sur="début", extrait="« 1802 »")
    e.citer(ev, [URL], sur="Personnages")
    donnees.ecrire(e.cx, tmp_path)
    cx2 = donnees.lire(tmp_path)
    assert [(c["sur"], c["extrait"]) for c in ed.fiche(cx2, ev)["citations_proprietes"]] == [
        ("début", "« 1802 »"), ("Personnages", None)]


def test_valeur_retiree_emporte_ses_citations(e):
    ev = ed.resoudre(e.cx, "Traité d'essai")
    e.citer(ev, [URL], sur="début")
    e.modifier(ev, retirer_champs=["début"])
    assert e.cx.execute("SELECT count(*) FROM citation WHERE cible_table = 'valeur'").fetchone()[0] == 0


def test_fusionner_deux_sources_reporte_les_citations(e):
    a = e.creer("Personnage", "Essai A", sources=[URL])
    sa = ed.fiche(e.cx, a)["citations"][0]["source_id"]
    sb = e.creer("Page web", "Doublon de la source", sources=[])
    b = e.creer("Personnage", "Essai B", sources=[sb])
    e.citer(a, [sb])  # A cite les deux : après fusion, une seule citation (même endroit)
    masse.fusionner(e, [(sa, sb)], appliquer=True)
    assert [c["source_id"] for c in ed.fiche(e.cx, b)["citations"]] == [sa]
    assert len([c for c in ed.fiche(e.cx, a)["citations"] if c["source_id"] == sa]) == 1
    assert e.cx.execute("SELECT count(*) FROM citation WHERE source_id = ?", (sb,)).fetchone()[0] == 0


def test_filtre_sans_source(e):
    cite = e.creer("Personnage", "Essai cité", sources=[URL])
    nu = e.creer("Personnage", "Essai nu", sources=[])
    ids = masse.Filtre(nom="Essai", sans_source=True).fiches(e.cx, e)
    assert nu in ids and cite not in ids


def test_commande_citation(tmp_path):
    base = tmp_path / "b.db"
    cx = ouvrir(base)
    importer(cx, Export(ICI / "echantillon"))
    ed.Edition(cx, "Claude").creer("Événement", "Traité d'essai", champs={"début": "1802"})
    cx.commit()
    cx.close()

    def lancer(*args):
        return subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(base), "--donnees",
                               str(tmp_path / "d"), *args], capture_output=True, text=True, cwd=RACINE, check=False)
    r = lancer("citation", "Traité d'essai", "--source", URL, "--sur", "début", "--identifiant", "p. 4",
               "--sens", "contredit")
    assert r.returncode == 0, r.stderr
    assert "1 citation(s) ajoutée(s)" in r.stdout
    r = lancer("lire", "Traité d'essai")
    assert "## Sources des propriétés" in r.stdout and "début (1802)" in r.stdout and "[contredit]" in r.stdout
    r = lancer("citation", "Traité d'essai", "1", "--sur", "début", "--retirer")
    assert r.returncode == 0, r.stderr
    assert "Sources des propriétés" not in lancer("lire", "Traité d'essai").stdout


def test_citer_par_adresse_ou_par_nom_de_source_meme_citation(e):
    o = e.creer("Personnage", "Essai", sources=[URL])
    source = ed.fiche(e.cx, o)["citations"][0]["source_id"]
    assert e.citer(o, [source]) == 0  # même source, sans endroit : déjà citée
