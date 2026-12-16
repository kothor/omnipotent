"""Événement ponctuel (une date) ou prolongé (un événement de début et un de fin, pas de date) : dates calculées,
« en cours », écarts de forme (voir omnipotent/formes.py)."""

from pathlib import Path

import pytest

from omnipotent import divergence as dv
from omnipotent import edition as ed
from omnipotent import formes, modeles, vues
from omnipotent.__main__ import main
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer

FICHE = Path(__file__).parent.parent / "interface" / "src" / "Fiche.svelte"


def _cadre(cx):
    """Liens « Début » / « Fin » et case « en cours », comme dans la vraie base après la mise en place."""
    e = ed.Edition(cx, "Claude")
    e.creer_type_relation("Histoire:Début", "Début", "Début de", role="debut")
    e.creer_type_relation("Histoire:Fin", "Fin", "Fin de", role="fin")
    e.creer_champ("Événement", "en cours", "booléen")
    return e


@pytest.fixture
def cx():
    c = _preparer(ouvrir(":memory:"))
    _cadre(c)
    return c


def _guerre(e, nom="Guerre des Castes", debut="1847-01-15", fin="1855-03-04", **kw):
    g = e.creer("Événement prolongé", nom, classements=["univers:Univers réels"], **kw)
    e.lier(g, "Histoire:Début", e.creer("Événement ponctuel", f"Début de {nom}", champs={"début": debut}))
    if fin:
        e.lier(g, "Histoire:Fin", e.creer("Événement ponctuel", f"Fin de {nom}", champs={"début": fin}))
    return g


def test_nouveau_lien_avec_un_role_et_nouveau_champ_booleen(cx):
    assert cx.execute("SELECT role_temps FROM type_relation WHERE code='Histoire:Début'").fetchone()[0] == "debut"
    assert cx.execute("SELECT nature FROM champ WHERE id='champ:Événement:en cours'").fetchone()[0] == "booléen"
    e = ed.Edition(cx, "Claude")
    with pytest.raises(ed.ErreurEdition, match="rôle inconnu"):
        e.creer_type_relation("X:Y", "Yyy", role="milieu")
    with pytest.raises(ed.ErreurEdition, match="existe déjà"):
        e.creer_champ("Événement prolongé", "en cours", "booléen")  # hérité d'Événement
    with pytest.raises(ed.ErreurEdition, match="nature inconnue"):
        e.creer_champ("Événement", "couleur", "rouge")


def test_commandes_nouveau_lien_role_et_nouveau_champ(tmp_path):
    base = str(tmp_path / "o.db")
    _preparer(ouvrir(base)).close()
    assert main(["--base", base, "type-lien", "Histoire:Début", "--creer", "Début", "--inverse", "Début de",
                 "--role", "debut"]) == 0
    assert main(["--base", base, "nouveau-champ", "Événement prolongé", "en cours", "--nature", "booléen"]) == 0
    cx = ouvrir(base)
    assert cx.execute("SELECT role_temps FROM type_relation WHERE code='Histoire:Début'").fetchone()[0] == "debut"
    assert tuple(cx.execute("SELECT type_id, nature FROM champ WHERE code='en cours'").fetchone()) == (
        "type:Événement prolongé", "booléen")


def test_case_a_cocher(cx):
    e = ed.Edition(cx, "Kothor")
    g = _guerre(e, fin=None)
    e.modifier(g, champs={"en cours": "oui"})
    assert formes.en_cours(cx, g)
    assert {"champ": "en cours", "valeur": "oui"} in ed.fiche(cx, g)["champs"]
    e.modifier(g, champs={"en cours": "non"})
    assert not formes.en_cours(cx, g)
    with pytest.raises(ed.ErreurEdition, match="oui ou non"):
        e.modifier(g, champs={"en cours": "peut-être"})


def test_dates_d_un_evenement_prolonge_calculees(cx):
    e = ed.Edition(cx, "Kothor")
    g = _guerre(e)
    f = ed.fiche(cx, g)
    assert (f["periode"]["debut"], f["periode"]["fin"]) == ("1847-01-15", "1855-03-04")
    assert not f["periode"]["propre"]
    assert formes.forme(cx, g) == "prolongé"
    assert formes.forme(cx, ed.resoudre(cx, "Début de Guerre des Castes")) == "ponctuel"
    # une autre fiche qui la cite la voit datée (et rangée à sa date)
    bataille = e.creer("Événement ponctuel", "Siège de Valladolid", champs={"début": "1848-03-15"})
    e.lier(bataille, "Histoire:élément parent", g)
    lie = next(x for gr in ed.fiche(cx, bataille)["relations"].values() for x in gr["objets"] if x["id"] == g)
    assert lie["date"] == "1847-01-15"
    # liste simple d'un modèle : colonnes de dates
    liste = ed.lister(cx, "Événement prolongé", filtre="Guerre des Castes")
    assert liste["objets"][0]["dates"] == {"début": "1847-01-15", "fin": "1855-03-04"}


def test_tableaux_dates_tri_et_filtres(cx):
    e = ed.Edition(cx, "Kothor")
    _guerre(e, "Conflit A", "1900-01-01", "1905-01-01")
    _guerre(e, "Conflit B", "1850-01-01", "1860-01-01")
    e.creer("Événement prolongé", "Conflit C", champs={"début": "1870"})  # encore datée à l'ancienne
    cols = [{"sorte": "champ", "code": "début"}, {"sorte": "champ", "code": "fin"}]
    t = vues.tableau(cx, "Événement prolongé", colonnes=cols, recherche="Conflit ",
                     tri={"colonne": cols[0], "sens": "asc"})
    assert [(li["nom"], li["valeurs"]) for li in t["lignes"]] == [
        ("Conflit B", ["1850-01-01", "1860-01-01"]), ("Conflit C", ["1870", None]),
        ("Conflit A", ["1900-01-01", "1905-01-01"])]
    avant = vues.tableau(cx, "Événement prolongé", colonnes=cols, recherche="Conflit ",
                         filtres=[{**cols[0], "op": "avant", "valeur": "1880"}])
    assert sorted(li["nom"] for li in avant["lignes"]) == ["Conflit B", "Conflit C"]
    sans_fin = vues.tableau(cx, "Événement prolongé", colonnes=cols, recherche="Conflit ",
                            filtres=[{**cols[1], "op": "vide"}])
    assert [li["nom"] for li in sans_fin["lignes"]] == ["Conflit C"]


def test_en_cours(cx):
    e = ed.Edition(cx, "Kothor")
    g = _guerre(e, "Guerre sans fin", "2010-05-01", None)
    e.modifier(g, champs={"en cours": "oui"})
    f = ed.fiche(cx, g)
    assert f["periode"]["fin"] == "en cours" and f["periode"]["en_cours"]
    t = vues.tableau(cx, "Événement prolongé", colonnes=[{"sorte": "champ", "code": "fin"}], recherche="sans fin")
    assert t["lignes"][0]["valeurs"] == ["en cours"]
    # elle existait au moment de la divergence de Thanarchy (11/01/2015)
    assert dv.etats(cx, "Thanarchy")[g] == dv.OUI
    # un événement ponctuel « en cours » (période ouverte…) dure aussi
    p = e.creer("Événement ponctuel", "Régime en place", champs={"début": "2000", "en cours": "oui"},
                classements=["univers:Univers réels"])
    assert dv.etats(cx, "Thanarchy")[p] == dv.OUI


def _ecarts(cx, o):
    return {d["propriete"]: d for d in modeles.defauts_fiche(cx, o)}


def test_ecarts_de_forme(cx):
    e = ed.Edition(cx, "Kothor")
    e.deplacer_modele("Événement prolongé", None, famille="Entité")  # un prolongé est une entité
    assert not _ecarts(cx, _guerre(e))                                      # début et fin : rien à redire
    assert "forme:fin" in _ecarts(cx, _guerre(e, "Guerre ouverte", fin=None))  # ni fin, ni « en cours »
    g = _guerre(e, "Guerre continue", fin=None)
    e.modifier(g, champs={"en cours": "oui"})
    assert not _ecarts(cx, g)
    double = _guerre(e, "Guerre datée deux fois")
    e.modifier(double, champs={"début": "1847"})
    d = _ecarts(cx, double)["forme:date"]
    assert d["regle"] == "interdit" and "n'a pas de date" in d["message"]
    vide = e.creer("Événement prolongé", "Guerre sans rien")
    assert "Pas d'événement de début" in _ecarts(cx, vide)["forme:debut"]["message"]
    assert not _ecarts(cx, e.creer("Événement ponctuel", "Élection", champs={"début": "1981-05-10"}))
    assert not [k for k in _ecarts(cx, e.creer("Faction", "Parti sans date")) if k.startswith(("forme:", "champ:"))]


def test_pas_de_double_ecart_avec_la_regle_du_modele(cx):
    e = ed.Edition(cx, "Kothor")
    e.regler_lien("Événement", "champ:début", "obligatoire")
    vide = e.creer("Événement prolongé", "Guerre sans rien")
    ecarts = modeles.defauts_fiche(cx, vide)
    assert [d["propriete"] for d in ecarts].count("champ:début") == 1
    # la règle du modèle n'empêche pas un événement prolongé d'être daté par son événement de début
    assert "forme:fin" not in _ecarts(cx, _guerre(e, "Guerre bornée"))


def test_case_a_cocher_dans_l_ecran_de_modification():
    texte = FICHE.read_text(encoding="utf-8")
    assert 'c.nature === "booléen"' in texte and 'type="checkbox"' in texte
