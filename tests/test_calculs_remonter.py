"""Calculs définis à la main, PR 4 (Kothor, 21/12) : « Remonter » suit une propriété encore et encore (Élément
parent) jusqu'en haut, ou jusqu'à la première fiche qui a l'un des tags choisis (le tag d'un modèle : Macro-région).
Rien n'est codé pour la géographie : la propriété et le tag se choisissent."""

import shutil
import subprocess

import pytest

from omnipotent import edition as ed
from omnipotent import modeles, proprietes_calculees
from omnipotent.base import ouvrir
from tests.test_lien_double import SRC
from tests.test_recettes_calculs import _preparer


@pytest.fixture
def cx():
    return _preparer(ouvrir(":memory:"))


def _id(cx, nom):
    return cx.execute("SELECT objet_id FROM nom WHERE texte = ?", (nom,)).fetchone()[0]


def _valeurs(cx, nom, code):
    from omnipotent.edition import recettes
    return [[m["texte"] for m in v] for v in recettes.calculer(
        cx, _id(cx, nom), proprietes_calculees.definition(cx, "type:Faction", code), {})]


def test_remonter_jusqu_en_haut(cx):
    # Kupekugo → SOC → CON (Nomolol)
    code = ed.Edition(cx, "Kothor").creer_calcul("Faction", "Tout en haut", "remonter", ["Élément parent"])
    assert _valeurs(cx, "Kupekugo", code) == [["CON (Nomolol)"]]
    assert _valeurs(cx, "CON (Nomolol)", code) == [["CON (Nomolol)"]]  # déjà en haut : elle-même


def test_remonter_jusqu_au_tag(cx):
    e = ed.Edition(cx, "Kothor")
    e.creer_tag("Niveau intermédiaire")
    e.modifier(_id(cx, "SOC"), classer=["Niveau intermédiaire"])
    code = e.creer_calcul("Faction", "Niveau", "remonter", ["Élément parent"], seulement_tags=["Niveau intermédiaire"])
    assert _valeurs(cx, "Kupekugo", code) == [["SOC"]]
    assert _valeurs(cx, "SOC", code) == [["SOC"]]
    assert _valeurs(cx, "CON (Nomolol)", code) == []  # rien au-dessus n'a le tag
    ligne = next(x for x in modeles.modele(cx, "Faction")["liens"] if x["libelle"] == "Niveau")
    assert ligne["calcul"] == "remonter Élément parent · jusqu'au tag « Niveau intermédiaire »"


def test_une_boucle_ne_bloque_pas(cx):
    from omnipotent.edition import recettes
    cle = "Factions:élément parent"
    kup, soc = _id(cx, "Kupekugo"), _id(cx, "SOC")
    # SOC → Kupekugo → SOC… (posé directement : une boucle dans les données)
    tr = cx.execute("SELECT id FROM type_relation WHERE code = ?", (cle,)).fetchone()[0]
    cx.execute("INSERT INTO relation (source_id, cible_id, type_relation_id) VALUES (?, ?, ?)",
               (_id(cx, "CON (Nomolol)"), kup, tr))
    definition = {"recette": "remonter", "entrees": [[cle]], "tags": []}
    assert recettes.calculer(cx, soc, definition, {}) == []  # pas de haut : rien, et la boucle s'arrête
    e = ed.Edition(cx, "Kothor")
    e.creer_tag("Repère")
    e.modifier(kup, classer=["Repère"])
    tag = cx.execute("SELECT id FROM terme WHERE libelle = 'Repère'").fetchone()[0]
    # SOC → CON (Nomolol) → Kupekugo (le tag)
    assert recettes.calculer(cx, soc, {**definition, "tags": [tag]}, {}) == [[{"texte": "Kupekugo", "id": kup}]]


def test_refus(cx):
    e = ed.Edition(cx, "Kothor")
    with pytest.raises(ed.ErreurEdition, match="1 entrée"):
        e.creer_calcul("Faction", "X", "remonter", ["Élément parent", "Élément parent"])
    with pytest.raises(ed.ErreurEdition, match="pas des fiches"):
        e.creer_calcul("Faction", "X", "remonter", ["Début"])


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_ecran():
    script = """
      import { noterNouvelle, RECETTES } from "./modeles.js";
      const r = noterNouvelle({ proprietes: [] }, [], "Région", "calcul", null, [], "", [],
        { recette: "remonter", entrees: ["Géographie"], suite: "Élément parent", tags: ["terme:modele:Macro-région"] });
      console.log(JSON.stringify(r.attente.proprietes[0]), RECETTES.remonter.nom);
    """
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], cwd=SRC, capture_output=True, text=True,
                            check=True).stdout.strip()
    assert sortie == ('{"nom":"Région","type":"calcul","recette":"remonter","entrees":["Géographie › Élément parent"],'
                      '"tags_calcul":["terme:modele:Macro-région"]} Remonter')
