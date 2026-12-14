"""Date de création des pages Notion, lue dans leur identifiant et écrite sur la provenance de chaque fiche
(`modifier --dater-pages-notion`, sans fiche)."""

from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent import masse
from omnipotent.__main__ import main
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
PROVENANCE = "SELECT commentaire FROM citation WHERE cible_id=? AND role='provenance'"


@pytest.fixture
def base(tmp_path):
    chemin = tmp_path / "test.db"
    importer(ouvrir(chemin), Export(ICI / "echantillon"))
    return chemin


def une_fiche(cx):
    return cx.execute("SELECT id, notion_id, cree_le FROM objet WHERE notion_id LIKE '2__20a9fc3ca8%' "
                      "ORDER BY id LIMIT 1").fetchone()


def test_jour_lu_dans_l_identifiant_notion():
    # repères vérifiés sur de vraies pages Notion (createdTime) : 102 → 15/9/2024, 126 → 21/10/2024, 247 → 6/8/2025
    assert masse.date_notion("10220a9fc3ca80bcb6dc000b1632be04") == date(2024, 9, 15)
    assert masse.date_notion("12620a9fc3ca803ebe1fc709d6525d8f") == date(2024, 10, 21)
    assert masse.date_notion("24720a9fc3ca80b098c3dd0aa30f8b28") == date(2025, 8, 6)
    assert masse.date_notion("2db20a9fc3ca8080a1cfeb12189afa18") == date(2026, 1, 1)
    # identifiant ancien (tiré au hasard) ou absent : pas de date
    assert masse.date_notion("d7dea984aaa34990a265e5986a3f2917") is None
    assert masse.date_notion(None) is None


def test_apercu_puis_application_sur_la_provenance(base):
    cx = ouvrir(base)
    o, notion_id, cree_le = une_fiche(cx)
    jour = masse.date_notion(notion_id)
    texte = f"page créée le {jour.day} {masse.MOIS[jour.month - 1]} {jour.year}"
    b = masse.dater_pages_notion(ed.Edition(cx, "Claude"), appliquer=False)
    assert b.compte > 0 and not b.applique
    assert cx.execute(PROVENANCE, (o,)).fetchone()[0] is None  # aperçu : rien d'écrit
    masse.dater_pages_notion(ed.Edition(cx, "Claude"), appliquer=True)
    assert cx.execute(PROVENANCE, (o,)).fetchone()[0] == texte
    assert cx.execute("SELECT cree_le FROM objet WHERE id=?", (o,)).fetchone()[0] == cree_le  # date de la fiche gardée
    h = cx.execute("SELECT avant, apres FROM historique WHERE ligne_id=? ORDER BY id DESC LIMIT 1", (o,)).fetchone()
    assert ed.resumer_changement(cx, "modification", h["avant"], h["apres"]) == f"provenance : {texte}"
    assert masse.dater_pages_notion(ed.Edition(cx, "Claude"), appliquer=True).compte == 0  # relancer : rien


def test_commentaire_deja_ecrit_garde(base):
    cx = ouvrir(base)
    o = une_fiche(cx)[0]
    cx.execute("UPDATE citation SET commentaire='écrit à la main' WHERE cible_id=? AND role='provenance'", (o,))
    cx.commit()
    b = masse.dater_pages_notion(ed.Edition(cx, "Claude"), appliquer=True)
    assert o in {x[0] for x in b.refus}
    assert cx.execute(PROVENANCE, (o,)).fetchone()[0] == "écrit à la main"


def test_commande_et_provenance_dans_la_fiche(base, tmp_path, capsys):
    assert main(["--base", str(base), "modifier", "--dater-pages-notion", "--appliquer", "--journal", str(tmp_path / "j")]) == 0
    assert "date de création des pages Notion" in capsys.readouterr().out
    o = une_fiche(ouvrir(base))[0]
    f = TestClient(creer_app(base)).get(f"/api/objets/{o}").json()
    prov = [c for c in f["citations"] if c["role"] == "provenance"]
    assert prov and prov[0]["commentaire"].startswith("page créée le ")


def test_option_seule_et_sans_fiche_nommee(base, capsys):
    assert main(["--base", str(base), "modifier", "--dater-pages-notion", "--etat", "à relire"]) != 0
    assert "se donne seul" in capsys.readouterr().err
    o = une_fiche(ouvrir(base))[0]
    assert main(["--base", str(base), "modifier", o, "--dater-pages-notion"]) != 0
    assert "sans fiche" in capsys.readouterr().err
