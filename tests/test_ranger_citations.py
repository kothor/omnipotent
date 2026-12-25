"""Ranger les anciennes citations de toute la fiche (Kothor 22/12 : une source se cite sur un passage ou une
propriété) : `modifier --ranger-citations`. Les repères Notion de la note (« ¹ », « ² ») deviennent ceux de leur
citation ; une citation qui donne une date complète va sur la propriété qui a cette date."""

from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent.__main__ import main
from omnipotent.base import ouvrir
from omnipotent.edition.lecture import fiche
from omnipotent.masse import Filtre
from omnipotent.masse_ranger import ranger_citations
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
ESSAI = Filtre(nom="d'essai")  # les fiches de ce test (l'échantillon a aussi des repères Notion)


@pytest.fixture
def cx(tmp_path):
    cx = ouvrir(tmp_path / "test.db")
    importer(cx, Export(ICI / "echantillon"))
    e = ed.Edition(cx, "Claude")
    # deux citations, deux repères : placés si l'année de la phrase se retrouve dans la citation
    e.creer("Événement", "Traité d'essai", note="Signé à Bassein en 1802². Rompu en 1803¹. Il couvre 30 km².")
    e.citer("Traité d'essai", ["https://exemple.org/rupture"], "« broken in 1803 »")
    e.citer("Traité d'essai", ["https://exemple.org/signature"], "« signed in 1802 »")
    # une seule citation, un seul « ¹ » : toujours placée
    e.creer("Événement", "Congrès d'essai", note="Un congrès se réunit¹ et vote¹.")
    e.citer("Congrès d'essai", ["https://exemple.org/congres"], "« met »")
    # une date complète : sur la propriété qui l'a (une valeur, ou la date de la fiche liée)
    e.creer("Événement", "Naissance d'essai", champs={"début": "1888-11-07"})
    e.creer("Personnage", "Personne d'essai")
    e.lier("Personne d'essai", "Personnages:Naissance", "Naissance d'essai")
    e.citer("Personne d'essai", ["https://www.wikidata.org/wiki/Q1"], "date de naissance (P569) : 1888-11-07")
    e.citer("Personne d'essai", ["https://exemple.org/autre"], "né le 1890-01-01")  # date introuvable : reste
    cx.commit()
    return cx


def test_reperes_notion_et_dates_rangees(cx):
    e = ed.Edition(cx, "Claude")
    b = ranger_citations(e, ESSAI)  # aperçu : rien n'est écrit
    assert b.compte == 3 and "Citations placées sur un passage (repères Notion) : 3 ; sur une propriété (par sa date) : 1" in b.resume()
    assert "¹" in fiche(cx, ed.resoudre(cx, "Traité d'essai"))["note"]

    ranger_citations(e, ESSAI, appliquer=True)
    f = fiche(cx, ed.resoudre(cx, "Traité d'essai"))
    assert f["note"] == "Signé à Bassein en 1802[^2]. Rompu en 1803[^1]. Il couvre 30 km²."  # km² : une unité
    assert [(c["numero"], c["extrait"]) for c in f["citations"]] == [(2, "« broken in 1803 »"), (1, "« signed in 1802 »")]
    assert fiche(cx, ed.resoudre(cx, "Congrès d'essai"))["note"] == "Un congrès se réunit[^1] et vote[^1]."
    p = fiche(cx, ed.resoudre(cx, "Personne d'essai"))
    assert [(c["sur"], c["extrait"]) for c in p["citations_proprietes"]] == [
        ("Naissance", "date de naissance (P569) : 1888-11-07")]
    assert [c["extrait"] for c in p["citations"]] == ["né le 1890-01-01"]
    h = cx.execute("SELECT avant, apres FROM historique WHERE ligne_id = ? ORDER BY id DESC LIMIT 1",
                   (ed.resoudre(cx, "Personne d'essai"),)).fetchone()
    assert ed.resumer_changement(cx, "modification", h["avant"], h["apres"]) == "1 citation(s) rangée(s) sur une propriété"
    assert ranger_citations(e, ESSAI, appliquer=True).compte == 0  # relancer : rien


def test_annees_qui_ne_concordent_pas_laissees(cx):
    e = ed.Edition(cx, "Claude")
    e.creer("Événement", "Accord d'essai", note="Signé en 1900¹. Ratifié en 1901².")
    e.citer("Accord d'essai", ["https://exemple.org/a"], "« signed in 1900 »")
    e.citer("Accord d'essai", ["https://exemple.org/b"], "« sans année »")
    cx.commit()
    ranger_citations(e, appliquer=True)
    assert fiche(cx, ed.resoudre(cx, "Accord d'essai"))["note"] == "Signé en 1900[^1]. Ratifié en 1901²."


def test_commande(cx, capsys):
    base = str(cx.execute("PRAGMA database_list").fetchone()["file"])
    cx.close()
    assert main(["--base", base, "modifier", "--ranger-citations", "--nom-contient", "d'essai", "--journal", "-"]) == 0
    assert "aperçu" in capsys.readouterr().out
    assert main(["--base", base, "modifier", "--ranger-citations", "--etat", "à relire"]) != 0
    assert "se donne seul" in capsys.readouterr().err
    assert main(["--base", base, "modifier", "Traité d'essai", "--ranger-citations"]) != 0
    assert "sans fiche" in capsys.readouterr().err


def test_numeros_repetes_deviennent_uniques(cx):
    e = ed.Edition(cx, "Claude")
    e.creer("Événement", "Numéros d'essai", note="Un.[^1] Deux.[^2]")
    f = ed.resoudre(cx, "Numéros d'essai")
    for n in "abc":
        e.citer(f, [f"https://exemple.org/{n}"], f"« {n} »")
    cx.execute("UPDATE citation SET rang = 1 WHERE cible_id = ? AND rang = 3", (f,))  # comme d'anciennes fusions
    cx.commit()
    lire = lambda: [tuple(r) for r in cx.execute(
        "SELECT extrait, rang FROM citation WHERE cible_id = ? ORDER BY id", (f,))]
    ranger_citations(e, ESSAI)
    assert [r for _, r in lire()] == [1, 2, 1]  # aperçu
    ranger_citations(e, ESSAI, appliquer=True)
    assert [r for _, r in lire()] == [1, 2, 3]
    e.modifier_citation(f, 3, retirer=True)  # la citation redevient modifiable
    assert len(lire()) == 2
