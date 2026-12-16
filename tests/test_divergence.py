"""« Existait à la divergence » calculé par les dates, au lieu du tag « Divergence : Thanarchy »."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import divergence as dv
from omnipotent import edition as ed
from omnipotent import vues
from omnipotent.__main__ import main
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import CONFIG, importer
from omnipotent.organisation import organiser
from omnipotent.temps import Instant, Precision, analyser_date
from tests.test_organisation import _concepts

ICI = Path(__file__).parent
LISTE = ICI.parent / "interface" / "src" / "Liste.svelte"


def _preparer(c):
    importer(c, Export(ICI / "echantillon"))
    _concepts(c)
    organiser(c, CONFIG)
    # Thanarchy part des Univers réels le 11 janvier 2015 (comme dans la vraie base)
    giga, reste = Instant.gregorien(2015, 1, 11).en_paire()
    c.execute("INSERT INTO ligne_temporelle (objet_id) VALUES ('c-Univers réels')")
    c.execute("INSERT INTO ligne_temporelle (objet_id, parente_id, divergence_giga, divergence_reste, "
              "divergence_precision) VALUES ('c-Thanarchy', 'c-Univers réels', ?, ?, 'jour')", (giga, reste))
    c.commit()
    e = ed.Edition(c, "Kothor")
    e.deplacer_modele("Période", None, famille="Entité")  # une période dure : famille Entité (pas Événement)
    e.creer_type_relation("Histoire:Début", "Début", "Début de", role="debut")  # une entité est datée par eux
    e.creer_type_relation("Histoire:Fin", "Fin", "Fin de", role="fin")
    reel = ["univers:Univers réels"]
    # une faction apparue en 1990, jamais disparue
    f = e.creer("Faction", "Faction toujours là", classements=reel)
    e.lier(f, "Factions:Apparition", e.creer("Événement", "Apparition test", champs={"début": "1990"}))
    # une faction disparue en 2015 (à l'année près : touche le 11 janvier)
    g = e.creer("Faction", "Faction finie en 2015", classements=reel)
    e.lier(g, "Factions:Apparition", e.creer("Événement", "Apparition test 2", champs={"début": "1950"}))
    e.lier(g, "Factions:Disparition", e.creer("Événement", "Disparition test 2", champs={"début": "2015"}))
    e.creer("Faction", "Faction sans date", classements=reel)
    e.creer("Événement ponctuel", "Élection de 1981", champs={"début": "1981-05-10"}, classements=reel)
    p = e.creer("Période", "Période ouverte (1980–)", classements=reel)  # une entité : datée par son début
    e.lier(p, "Histoire:Début", e.creer("Événement", "Début de la période ouverte", champs={"début": "1980"}))
    e.creer("Événement ponctuel", "Naissance tardive", champs={"début": "2016"}, classements=reel)
    e.creer("Faction", "Faction hors univers réels")  # pas classée dans l'univers parent
    # Talike Panipo (échantillon) : né en 1888, mort en 1934
    e.modifier("Talike Panipo", classer=reel)
    return c


@pytest.fixture
def cx():
    return _preparer(ouvrir(":memory:"))


def _etat(cx, nom):
    return dv.etats(cx, "Thanarchy").get(ed.resoudre(cx, nom))


def test_lignes_avec_date_de_divergence(cx):
    assert [(li["libelle"], li["parente"], li["date"]) for li in dv.lignes(cx)] == [
        ("Thanarchy", "Univers réels", "2015-01-11")]


def test_existait_a_la_divergence_selon_les_dates(cx):
    assert _etat(cx, "Faction toujours là") == dv.OUI          # apparue avant, jamais disparue
    assert _etat(cx, "Faction finie en 2015") == dv.OUI        # « 2015 » couvre le 11 janvier
    assert _etat(cx, "Période ouverte (1980–)") == dv.OUI      # période sans fin : toujours en cours
    assert _etat(cx, "Talike Panipo") == dv.NON                 # mort en 1934
    assert _etat(cx, "Élection de 1981") == dv.NON              # un événement ponctuel ne dure que sa date
    assert _etat(cx, "Naissance tardive") == dv.NON             # après la divergence
    assert _etat(cx, "Faction sans date") == dv.SANS_DATE
    assert _etat(cx, "Faction hors univers réels") is None      # pas de l'univers parent : pas de réponse


def test_periode_d_une_date_imprecise():
    jour = 86_400
    debut = Instant.gregorien(2015).secondes
    assert dv.periode(debut, Precision.ANNEE.value) == (debut, Instant.gregorien(2016).secondes)
    fev = Instant.gregorien(2016, 2).secondes
    assert dv.periode(fev, Precision.MOIS.value) == (fev, fev + 29 * jour)  # 2016 bissextile
    decembre = Instant.gregorien(2014, 12).secondes
    assert dv.periode(decembre, Precision.MOIS.value)[1] == Instant.gregorien(2015).secondes
    assert dv.periode(analyser_date("2015-01-11").instant.secondes, "jour")[1] - debut == 11 * jour


def test_colonne_et_filtre_dans_les_listes(cx):
    dispo = vues.colonnes_disponibles(cx, "Faction")
    col = next(c for c in dispo if c["sorte"] == "divergence")
    assert col["code"] == "Thanarchy" and col["libelle"] == "Existait à la divergence : Thanarchy"
    colonne = {"sorte": "divergence", "code": "Thanarchy"}
    t = vues.tableau(cx, "Faction", colonnes=[colonne], recherche="Faction ", limite=50)
    valeurs = {li["nom"]: li["valeurs"][0] for li in t["lignes"]}
    assert valeurs == {"Faction toujours là": "oui", "Faction finie en 2015": "oui", "Faction sans date": "sans date",
                       "Faction hors univers réels": None}
    oui = vues.tableau(cx, "*", filtres=[{**colonne, "op": "egal", "valeur": "oui"}], limite=50)
    assert sorted(li["nom"] for li in oui["lignes"]) == ["Faction finie en 2015", "Faction toujours là",
                                                        "Période ouverte (1980–)"]
    with pytest.raises(ed.ErreurEdition):
        vues.tableau(cx, "Faction", filtres=[{**colonne, "op": "egal", "valeur": "peut-être"}])


def test_comparaison_au_tag(cx):
    e = ed.Edition(cx, "Kothor")
    cx.execute("INSERT INTO terme (id, axe_id, parent_id, libelle) SELECT 'terme:div', axe_id, id, "
               "'Divergence : Thanarchy' FROM terme WHERE libelle = 'Thanarchy'")
    cx.commit()
    for nom in ("Faction toujours là", "Talike Panipo", "Faction sans date"):
        e.modifier(nom, classer=["univers:Divergence : Thanarchy"])
    r = dv.comparer_au_tag(cx, "Thanarchy")
    assert r["tag"] == "Divergence : Thanarchy" and r["tagues"] == 3
    assert [(x["nom"], x["calcul"]) for x in r["non_reproduits"]] == [("Talike Panipo", "non"),
                                                                       ("Faction sans date", "sans date")]
    assert r["en_plus"] == {"Faction": 1, "Période": 1}


def test_ligne_inconnue_ou_sans_date(cx):
    with pytest.raises(ed.ErreurEdition, match="pas de ligne temporelle"):
        dv.etats(cx, "Altercracy")
    cx.execute("UPDATE ligne_temporelle SET divergence_giga = NULL, divergence_reste = NULL "
               "WHERE objet_id = 'c-Thanarchy'")
    with pytest.raises(ed.ErreurEdition, match="pas connue"):
        dv.etats(cx, "Thanarchy")
    # sans date connue, la colonne n'est pas proposée
    assert not any(c["sorte"] == "divergence" for c in vues.colonnes_disponibles(cx, "Faction"))


def test_commande_divergence(tmp_path, capsys):
    base = tmp_path / "o.db"
    _preparer(ouvrir(base)).close()
    assert main(["--base", str(base), "--donnees", str(tmp_path / "d"), "divergence"]) == 0
    assert "Thanarchy : part de Univers réels le 2015-01-11" in capsys.readouterr().out
    assert main(["--base", str(base), "--donnees", str(tmp_path / "d"), "divergence", "Thanarchy", "--json"]) == 0
    sortie = json.loads(capsys.readouterr().out)
    assert sortie["calcul"] == {"oui": 3, "non": 3, "sans date": 1} and sortie["tag"] is None


def test_api_colonnes_et_tableau(tmp_path):
    base = tmp_path / "o.db"
    _preparer(ouvrir(base)).close()
    client = TestClient(creer_app(base, tmp_path / "d", "Kothor"))
    dispo = client.get("/api/types/Faction/colonnes").json()
    assert {"sorte": "divergence", "code": "Thanarchy"}.items() <= next(
        c for c in dispo if c["sorte"] == "divergence").items()
    r = client.post("/api/tableau", json={"type": "Faction", "colonnes": [{"sorte": "divergence", "code": "Thanarchy"}],
                                          "filtres": [{"sorte": "divergence", "code": "Thanarchy", "op": "egal",
                                                       "valeur": "sans date"}]})
    assert [li["nom"] for li in r.json()["lignes"]] == ["Faction sans date"]


def test_interface_propose_la_colonne_et_le_filtre():
    src = LISTE.read_text(encoding="utf-8")
    assert 'divergence: [["egal", "est"]]' in src
    assert "<option>oui</option><option>non</option><option>sans date</option>" in src
    assert 'c.sorte === "divergence"' in src


# -- l'univers Thanarchy reçoit ce qui existait à la divergence (sans tag) ------------------------------

def test_univers_thanarchy_montre_les_fiches_existantes_a_la_divergence(cx):
    noms = {li["nom"] for li in vues.tableau(cx, "*", univers="Thanarchy", limite=500)["lignes"]}
    assert {"Faction toujours là", "Faction finie en 2015", "Période ouverte (1980–)"} <= noms
    assert not noms & {"Talike Panipo", "Faction sans date", "Élection de 1981", "Faction hors univers réels"}
    # même chose avec le filtre « Univers (noms) est dans l'univers Thanarchy », et son contraire
    filtre = {"sorte": "univers", "op": "a", "valeur": "Thanarchy"}
    assert {li["nom"] for li in vues.tableau(cx, "*", filtres=[filtre], limite=500)["lignes"]} == noms
    contraire = vues.tableau(cx, "Faction", filtres=[{**filtre, "op": "na_pas"}], limite=500)
    assert "Faction sans date" in {li["nom"] for li in contraire["lignes"]}
    assert "Faction toujours là" not in {li["nom"] for li in contraire["lignes"]}


def test_compte_de_l_univers_et_des_types(cx):
    univers = {u["libelle"]: u for u in ed.lister_univers(cx)}
    assert univers["Thanarchy"]["total"] == 3  # aucune fiche classée Thanarchy : les 3 « oui » reçues
    assert univers["Thanarchy"]["fiches"] == 0
    types = {t["code"]: t["objets"] for t in ed.lister_types(cx, "Thanarchy")}
    assert types["Faction"] == 2 and types["Période"] == 1


def test_recherche_dans_l_univers_thanarchy(cx):
    assert [r["nom"] for r in ed.chercher(cx, "Faction toujours", univers="Thanarchy")] == ["Faction toujours là"]
