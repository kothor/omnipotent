"""Statut canonique modifiable : réel (arrivé dans notre monde), canon (inventé, vrai dans son univers),
hypothèse (canon incertain), prédiction. Par fiche (CLI, API, mode Modifier) et en masse (`modifier` sans fiche, qui pose
aussi l'état de rédaction : anciens projets en brouillon)."""

import json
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
FICHE = "Talike Panipo"  # personnage inventé de l'échantillon
FICHE_SVELTE = ICI.parent / "interface" / "src" / "Fiche.svelte"


def _base(chemin):
    cx = ouvrir(chemin)
    importer(cx, Export(ICI / "echantillon"))
    return cx


@pytest.fixture
def cx(tmp_path):
    return _base(tmp_path / "t.db")


def _statut(cx, nom):
    return tuple(cx.execute("SELECT statut_canonique, etat_redaction FROM objet WHERE id=?",
                            (ed.resoudre(cx, nom),)).fetchone())


def test_modifier_le_statut_d_une_fiche(cx):
    e = ed.Edition(cx, "Kothor")
    o = e.modifier(FICHE, statut="canon")
    assert _statut(cx, FICHE)[0] == "canon"
    avant, apres = cx.execute("SELECT avant, apres FROM historique WHERE ligne_id=? ORDER BY id DESC",
                              (o,)).fetchone()
    assert "statut" not in json.loads(avant) and json.loads(apres)["statut"] == "canon"
    with pytest.raises(ed.ErreurEdition, match="rien à modifier"):
        e.modifier(FICHE, statut="canon")
    with pytest.raises(ed.ErreurEdition, match="statut inconnu"):
        e.modifier(FICHE, statut="fictif")
    e.modifier(FICHE, statut="réel")
    assert "statut" not in json.loads(cx.execute(
        "SELECT apres FROM historique WHERE ligne_id=? ORDER BY id DESC", (o,)).fetchone()[0])


def test_statut_en_masse(cx, tmp_path):
    e = ed.Edition(cx, "Claude")
    personnages = [r[0] for r in cx.execute("SELECT o.id FROM objet o JOIN type t ON t.objet_id = o.type_id "
                                            "WHERE t.code = 'Personnage'")]
    assert personnages
    f = masse.Filtre(types=["Personnage"])
    b = masse.modifier(e, f, statut="canon")
    assert b.compte == len(personnages) and not b.applique
    assert _statut(cx, FICHE)[0] == "réel"  # aperçu : rien n'est écrit
    b = masse.modifier(e, f, statut="canon", etat="brouillon", appliquer=True)
    assert b.fiches == len(personnages)
    assert _statut(cx, FICHE) == ("canon", "brouillon")
    assert "statut « réel » → « canon »" in b.tsv()
    assert masse.modifier(e, f, statut="canon").compte == 0  # déjà posé : rien ne change
    with pytest.raises(ed.ErreurEdition, match="au moins un critère"):
        masse.modifier(e, masse.Filtre(), statut="canon")
    with pytest.raises(ed.ErreurEdition, match="rien à modifier"):
        masse.modifier(e, f)


def test_commande_modifier_statut_une_fiche_ou_un_filtre(tmp_path, capsys):
    base = tmp_path / "b.db"
    _base(base).close()
    args = ["--base", str(base), "--donnees", str(tmp_path / "d")]
    assert main([*args, "modifier", "--statut", "hypothèse", "--nom-contient", "Panipo", "--journal", "-"]) == 0
    assert "aperçu" in capsys.readouterr().out.lower()
    assert main([*args, "modifier", "--statut", "hypothèse", "--nom-contient", "Panipo", "--journal", "-",
                 "--appliquer"]) == 0
    capsys.readouterr()
    assert _statut(ouvrir(base), FICHE)[0] == "hypothèse"
    assert main([*args, "modifier", FICHE, "--statut", "canon"]) == 0
    assert _statut(ouvrir(base), FICHE)[0] == "canon"


def test_api_et_mode_modifier(tmp_path):
    base = tmp_path / "t.db"
    _base(base).close()
    client = TestClient(creer_app(base, auteur="Kothor"))
    o = client.get("/api/chercher", params={"q": "panipo"}).json()[0]["id"]
    assert client.post(f"/api/objets/{o}/enregistrer", json={"statut": "canon"}).status_code == 200
    assert client.get(f"/api/objets/{o}").json()["statut_canonique"] == "canon"
    assert client.patch(f"/api/objets/{o}", json={"statut": "réel"}).status_code == 200
    assert client.get(f"/api/objets/{o}").json()["statut_canonique"] == "réel"
    source = FICHE_SVELTE.read_text(encoding="utf-8")
    assert "bind:value={form.statut}" in source and "d.statut = form.statut" in source
