"""Calculs définis à la main, PR 1 (Kothor, 21/12, fil « Définir ses propres calculs ») : une propriété calculée suit
une recette du menu (« Écart en années », « De … à … », « Reprendre ») et lit des entrées désignées par leur nom ;
les calculs d'avant (Âge à la mort, Durée, Date) deviennent des recettes, avec le même affichage."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import modeles, proprietes_calculees
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent


def _preparer(c):
    importer(c, Export(ICI / "echantillon"))
    e = ed.Edition(c, "Claude")
    e.creer_tags_de_modeles()
    e.creer_modele("Entité", famille="entite")
    e.regler_regroupe("Entité", True)
    for m in ("Faction", "Lieu", "Personnage"):
        e.deplacer_modele(m, "Entité")
    c.execute("DELETE FROM propriete_calculee")  # comme la vraie base : seulement des lignes dans l'encart
    e.convertir_liens(appliquer=True)
    return c


@pytest.fixture
def cx():
    return _preparer(ouvrir(":memory:"))


def _talike(cx):
    return cx.execute("SELECT objet_id FROM nom WHERE texte = 'Talike Panipo'").fetchone()[0]


def _encart(cx, o, libelle):
    return next((x["valeurs"] for x in ed.fiche(cx, o)["encart"] if x["libelle"] == libelle), None)


def _ligne(cx, modele, libelle):
    return next(x for x in modeles.modele(cx, modele)["liens"] if x["libelle"] == libelle and x["nature"] == "calcul")


def test_un_calcul_peut_avoir_n_importe_quel_code(cx):
    # avant : CHECK (calcul IN ('duree', 'periode'))
    cx.execute("INSERT INTO propriete_calculee (type_id, calcul, libelle, recette, entrees) VALUES "
               "('type:Personnage', 'age-au-deces', 'Âge au décès', 'ecart', '[[\"role:debut\"], [\"role:fin\"]]')")


def test_la_conversion_ecrit_la_recette_des_calculs_d_avant(cx):
    rangs = {(r[0], r[1]): (r[2], json.loads(r[3])) for r in cx.execute(
        "SELECT type_id, calcul, recette, entrees FROM propriete_calculee")}
    debut_fin = [["role:debut"], ["role:fin"]]
    assert rangs[("type:Personnage", "duree")] == ("ecart", debut_fin)
    assert rangs[("type:Événement", "periode")] == ("de-a", debut_fin)
    assert not ed.Edition(cx, "Claude").convertir_liens()["recettes"]  # relancer ne refait rien


def test_une_ligne_sans_recette_garde_celle_d_avant(cx):
    cx.execute("UPDATE propriete_calculee SET recette = NULL, entrees = NULL")
    d = proprietes_calculees.definition(cx, "type:Personnage", "duree")
    assert (d["recette"], d["entrees"]) == ("ecart", [["role:debut"], ["role:fin"]])
    assert _encart(cx, _talike(cx), "Âge à la mort") == [[{"texte": "45 ou 46 ans"}]]


def test_les_calculs_d_avant_s_affichent_pareil(cx):
    o = _talike(cx)
    assert _encart(cx, o, "Âge à la mort") == [[{"texte": "45 ou 46 ans"}]]
    x = _ligne(cx, "Personnage", "Âge à la mort")
    assert (x["recette"], x["calcul"], x["entrees"]) == ("ecart", "durée de Naissance à Mort", ["Naissance", "Mort"])
    lien = next(x for x in modeles.modele(cx, "Personnage")["liens"] if x["lien"] == "Personnages:Lieu de naissance")
    assert lien["recette"] == "reprendre"


def test_creer_un_ecart_par_les_noms(cx):
    e = ed.Edition(cx, "Kothor")
    code = e.creer_calcul("Personnage", "Âge au décès", "ecart", ["Naissance", "Mort"])
    assert code == "age-au-deces"
    assert proprietes_calculees.definition(cx, "type:Personnage", code)["entrees"] == [["role:debut"], ["role:fin"]]
    e.regler_encart("Personnage", ["sorte:duree", "sorte:" + code])
    assert _encart(cx, _talike(cx), "Âge au décès") == [[{"texte": "45 ou 46 ans"}]]
    assert _ligne(cx, "Personnage", "Âge au décès")["formule"] == "le nombre d'années entre « Naissance » et « Mort »"


def test_reprendre_une_valeur_ou_des_fiches_d_une_fiche_liee(cx):
    from omnipotent.edition import recettes
    e = ed.Edition(cx, "Kothor")
    date = e.creer_calcul("Personnage", "Jour de naissance", "reprendre", ["Naissance › Date"])
    lieu = e.creer_calcul("Personnage", "Lieu natal", "reprendre", ["Naissance > Géographie"])
    assert proprietes_calculees.definition(cx, "type:Personnage", lieu)["entrees"] == [
        ["Personnages:Naissance", "Histoire:Géographie"]]
    d = proprietes_calculees.definition(cx, "type:Personnage", date)
    o = _talike(cx)
    f = ed.fiche(cx, o)
    assert recettes.calculer(cx, o, d, f["periode"]) == [[{"texte": "1888-11-07", "date": True}]]
    lieux = recettes.calculer(cx, o, proprietes_calculees.definition(cx, "type:Personnage", lieu), f["periode"])
    assert [v[0]["texte"] for v in lieux] == ["Peroro de l’est"] and lieux[0][0]["id"]
    assert _ligne(cx, "Personnage", "Lieu natal")["calcul"] == "Naissance › Géographie"
    # le lien lu ne se retire plus : un calcul s'en sert
    assert "Lieu natal" in proprietes_calculees.qui_lisent(cx, "Personnages:Naissance")


def test_de_a_et_plusieurs_valeurs(cx):
    from omnipotent.edition import recettes
    e = ed.Edition(cx, "Kothor")
    code = e.creer_calcul("Personnage", "Vie", "de-a", ["Début", "Fin"])
    o = _talike(cx)
    d = proprietes_calculees.definition(cx, "type:Personnage", code)
    assert recettes.calculer(cx, o, d, ed.fiche(cx, o)["periode"]) == [
        [{"texte": "1888-11-07", "date": True}, {"texte": "1934", "date": True}]]
    # plusieurs dates : la plus ancienne pour le début, la plus récente pour la fin (Kothor, 21/12)
    debuts = [{"texte": "1900", "date": True}, {"texte": "-50", "date": True}]
    fins = [{"texte": "1950-02", "date": True}, {"texte": "1950-01-31", "date": True}]
    assert recettes._bornes(cx, debuts, fins) == ("-50", "1950-02", True)
    assert recettes._bornes(cx, debuts, [{"texte": "en cours", "date": False}]) == ("-50", "en cours", False)


def test_refus(cx):
    e = ed.Edition(cx, "Kothor")
    with pytest.raises(ed.ErreurEdition, match="recette inconnue"):
        e.creer_calcul("Personnage", "X", "moyenne", ["Naissance"])
    with pytest.raises(ed.ErreurEdition, match="lit 2 entrées"):
        e.creer_calcul("Personnage", "X", "ecart", ["Naissance"])
    with pytest.raises(ed.ErreurEdition, match="déjà une propriété « Culture »"):
        e.creer_calcul("Personnage", "Culture", "reprendre", ["Naissance › Date"])
    with pytest.raises(ed.ErreurEdition, match="« Date » est une valeur"):
        e.creer_calcul("Personnage", "X", "reprendre", ["Naissance › Date › Géographie"])
    with pytest.raises(ed.ErreurEdition, match="« Truc » n'est pas une propriété de Personnage"):
        e.creer_calcul("Personnage", "X", "reprendre", ["Truc"])


def test_retirer_un_calcul(cx):
    e = ed.Edition(cx, "Kothor")
    code = e.creer_calcul("Personnage", "Âge au décès", "ecart", ["Naissance", "Mort"])
    e.regler_encart("Personnage", ["sorte:duree", "sorte:" + code])
    with pytest.raises(ed.ErreurEdition, match="pas un calcul déclaré sur ce modèle"):
        e.retirer_calcul("Faction", "Âge au décès")
    e.retirer_calcul("Personnage", "Âge au décès")
    assert code not in proprietes_calculees.propres(cx, "type:Personnage")
    assert [x.get("sorte") for x in modeles.encart_propre(cx, "type:Personnage")] == ["duree"]
    apres = json.loads(cx.execute("SELECT apres FROM historique WHERE ligne_id = 'type:Personnage' "
                                  "ORDER BY id DESC LIMIT 1").fetchone()[0])
    assert code not in apres.get("calculs", {})


def test_commande(tmp_path):
    chemin = tmp_path / "t.db"
    _preparer(ouvrir(chemin)).close()

    def cli(*args):
        r = subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(chemin), "--donnees",
                            str(tmp_path / "sans-donnees"), "modele", "Personnage", *args],
                           capture_output=True, text=True, encoding="utf-8", check=False)
        assert r.returncode == 0, r.stderr + r.stdout
    cli("--calcul", "Âge au décès=ecart", "--entree", "Naissance", "--entree", "Mort")
    cx = ouvrir(chemin)
    assert proprietes_calculees.propres(cx, "type:Personnage")["age-au-deces"] == "Âge au décès"
    cx.close()
    cli("--retirer-calcul", "Âge au décès")
    cx = ouvrir(chemin)
    assert "age-au-deces" not in proprietes_calculees.propres(cx, "type:Personnage")
