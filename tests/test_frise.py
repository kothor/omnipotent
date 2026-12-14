"""Frise du temps en bas de l'écran : l'histoire de la fiche ouverte (lignée par les liens de rôle « precedent »
et « interlude », durées, événements), son API, la commande qui pose le rôle d'un type de lien existant, et sa
place dans l'interface (voir omnipotent/edition/frise.py)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent.__main__ import main
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer

SRC = Path(__file__).parent.parent / "interface" / "src"
REEL = ["univers:Univers réels"]


def _regime(e, nom, debut, fin=None):
    f = e.creer("Faction", nom, classements=REEL)
    e.lier(f, "Factions:Apparition", e.creer("Événement", f"Début de {nom}", champs={"début": debut}))
    if fin:
        e.lier(f, "Factions:Disparition", e.creer("Événement", f"Fin de {nom}", champs={"début": fin}))
    return f


def _pays(cx):
    """Trois régimes qui se suivent, un interlude, une branche (scission) ; une guerre et une bataille (non liées)."""
    e = ed.Edition(cx, "Claude")
    e.creer_type_relation("Lignée:Hérite de", "Hérite de (essai)", "Héritage (essai)", role="precedent")
    e.creer_type_relation("Lignée:Scission de", "Scission de (essai)", "Scissions (essai)", role="precedent")
    e.creer_type_relation("Lignée:Interlude", "Interlude (essai)", "Interlude de (essai)", role="interlude")
    royaume = _regime(e, "Royaume d'essai", "1600", "1789-07-14")
    republique = _regime(e, "République d'essai", "1789-07-14", "1851-12-02")
    empire = _regime(e, "Empire d'essai", "1851-12-02")
    terreur = _regime(e, "Terreur d'essai", "1793-05-31", "1794-07-27")
    commune = _regime(e, "Commune d'essai", "1800-03-18", "1800-05-21")
    e.lier(republique, "Lignée:Hérite de", royaume)
    e.lier(empire, "Lignée:Hérite de", republique)
    e.lier(republique, "Lignée:Interlude", terreur)
    e.lier(commune, "Lignée:Scission de", republique)
    guerre = e.creer("Événement", "Guerre d'essai", champs={"début": "1800", "fin": "1815"}, classements=REEL)
    bataille = e.creer("Événement", "Bataille d'essai", champs={"début": "1805-12-02"}, classements=REEL)
    return {"royaume": royaume, "republique": republique, "empire": empire, "terreur": terreur, "commune": commune,
            "guerre": guerre, "bataille": bataille}


@pytest.fixture
def cx():
    return _preparer(ouvrir(":memory:"))


def test_lignee_des_regimes_avec_interlude_et_branche(cx):
    p = _pays(cx)
    f = ed.frise(cx, p["republique"])
    blocs = {b["nom"]: b for b in f["blocs"]}
    assert set(blocs) == {"Royaume d'essai", "République d'essai", "Empire d'essai", "Terreur d'essai",
                          "Commune d'essai"}
    assert blocs["République d'essai"]["ouverte"] and not blocs["Royaume d'essai"]["ouverte"]
    assert blocs["Terreur d'essai"]["interlude"] and not blocs["Commune d'essai"]["interlude"]
    assert (blocs["République d'essai"]["debut"], blocs["République d'essai"]["fin"]) == ("1789-07-14", "1851-12-02")
    # les régimes qui se suivent sur la même ligne ; l'interlude et la branche en dessous
    assert {blocs[n]["voie"] for n in ("Royaume d'essai", "République d'essai", "Empire d'essai")} == {0}
    assert blocs["Terreur d'essai"]["voie"] > 0
    # le dernier n'a pas de fin : jusqu'à aujourd'hui, marqué « fin inconnue »
    assert blocs["Empire d'essai"]["fin_inconnue"] and blocs["Empire d'essai"]["a1"] > 2000
    # depuis n'importe quel régime, la même lignée
    assert {b["nom"] for b in ed.frise(cx, p["empire"])["blocs"]} == set(blocs)
    # changements de régime : les événements d'apparition et de disparition, marqués « passage »
    passages = {e["nom"] for e in f["evenements"] if e["passage"]}
    assert {"Fin de Royaume d'essai", "Début de Empire d'essai"} <= passages


def test_durees_et_evenements_lies(cx):
    p = _pays(cx)
    e = ed.Edition(cx, "Claude")
    e.creer_type_relation("Essai:Concerne", "Concerne (essai)", "Concernée par (essai)")
    e.lier(p["guerre"], "Essai:Concerne", p["republique"])
    e.lier(p["bataille"], "Essai:Concerne", p["republique"])
    f = ed.frise(cx, p["republique"])
    assert [d["nom"] for d in f["durees"]] == ["Guerre d'essai"]
    assert "Bataille d'essai" in {x["nom"] for x in f["evenements"] if not x["passage"]}
    # depuis la guerre (un événement) : la faction qu'elle touche est sur la frise
    g = ed.frise(cx, p["guerre"])
    assert "République d'essai" in {d["nom"] for d in g["durees"]}


def test_fiche_sans_lignee_seule_sur_sa_ligne(cx):
    f = ed.frise(cx, ed.resoudre(cx, "Talike Panipo"))  # personnage de l'échantillon : né en 1888, mort en 1934
    assert [(b["nom"], b["debut"][:4], b["fin"][:4]) for b in f["blocs"]] == [("Talike Panipo", "1888", "1934")]
    assert f["durees"] == [] and f["axe"]["de"] < 1888.9 and f["axe"]["a"] > 1934
    vide = ed.frise(cx, ed.resoudre(cx, "Faction sans date"))
    assert vide["blocs"] == [] and vide["axe"] is None


def test_un_tres_long_premier_regime_est_coupe(cx):
    e = ed.Edition(cx, "Claude")
    e.creer_type_relation("Lignée:Hérite de", "Hérite de (essai)", "Héritage (essai)", role="precedent")
    ancien = _regime(e, "Ancien régime d'essai", "481", "1789")
    suivant = _regime(e, "Suivant d'essai", "1789", "1850")
    e.lier(suivant, "Lignée:Hérite de", ancien)
    f = ed.frise(cx, suivant)
    premier = next(b for b in f["blocs"] if b["nom"] == "Ancien régime d'essai")
    assert premier.get("coupe") and 1700 < f["axe"]["de"] < 1789


def test_poser_le_role_d_un_type_de_lien_existant(tmp_path):
    base = str(tmp_path / "o.db")
    _preparer(ouvrir(base)).close()
    donnees = str(tmp_path / "donnees")
    role = "SELECT role_temps FROM type_relation WHERE code='Factions:Membres'"
    assert main(["--base", base, "--donnees", donnees, "type-lien", "Factions:Membres", "--role", "precedent"]) == 0
    assert ouvrir(base).execute(role).fetchone()[0] == "precedent"
    assert main(["--base", base, "--donnees", donnees, "type-lien", "Factions:Membres", "--role", "aucun"]) == 0
    assert ouvrir(base).execute(role).fetchone()[0] is None
    e = ed.Edition(ouvrir(base), "Claude")
    with pytest.raises(ed.ErreurEdition, match="rôle inconnu"):
        e.role_type_relation("Factions:Membres", "milieu")
    with pytest.raises(ed.ErreurEdition, match="inconnu"):
        e.role_type_relation("Pas un lien", "precedent")


def test_api_frise(tmp_path):
    base = tmp_path / "o.db"
    cx = _preparer(ouvrir(base))
    p = _pays(cx)
    cx.close()
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.get(f"/api/objets/{p['empire']}/frise")
    assert r.status_code == 200
    assert {b["nom"] for b in r.json()["blocs"]} >= {"Royaume d'essai", "Empire d'essai"}


def test_frise_en_bas_de_l_interface():
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    assert 'import Frise from "./Frise.svelte"' in app and "<Frise id={ficheFrise}" in app
    assert app.index("</main>") < app.index("<Frise id={ficheFrise}")  # sous la page, dans la colonne principale
    assert "frise: (id) =>" in (SRC / "api.js").read_text(encoding="utf-8")
    frise = (SRC / "Frise.svelte").read_text(encoding="utf-8")
    assert "api.frise(" in frise and 'aller("objet"' in frise
