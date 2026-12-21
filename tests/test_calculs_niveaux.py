"""Calculs à la main (Kothor, 21/12) : « remonter plus, pas que de 1 niveau » (un chemin d'autant d'étapes qu'on
veut), plusieurs propriétés pour Reprendre et Remonter, les tags hérités comptent, et un changement sur un modèle ne
casse pas un calcul : ce qu'il lit ne se retire pas (propriété même vide, lien qui arrive, type de lien)."""

import shutil
import subprocess

import pytest

from omnipotent import edition as ed
from omnipotent.base import ouvrir
from tests.test_calculs_remonter import _valeurs
from tests.test_lien_double import SRC
from tests.test_recettes_calculs import _preparer


@pytest.fixture
def cx():
    return _preparer(ouvrir(":memory:"))


def test_chemin_de_plusieurs_etapes_et_plusieurs_proprietes(cx):
    e = ed.Edition(cx, "Kothor")
    deux = e.creer_calcul("Faction", "Grand-parent", "reprendre", ["Élément parent › Élément parent"])
    assert _valeurs(cx, "Kupekugo", deux) == [["CON (Nomolol)"]]
    les_deux = e.creer_calcul("Faction", "Parents", "reprendre", ["Élément parent", "Élément parent › Élément parent"])
    assert _valeurs(cx, "Kupekugo", les_deux) == [["SOC"], ["CON (Nomolol)"]]
    haut = e.creer_calcul("Faction", "Haut", "remonter", ["Élément parent", "Élément parent › Élément parent"])
    assert _valeurs(cx, "Kupekugo", haut) == [["CON (Nomolol)"]]  # atteinte deux fois : une seule


def test_un_tag_herite_arrete_remonter(cx):
    # « Entité » n'est posé sur aucune fiche : il vient du modèle parent de Faction
    code = ed.Edition(cx, "Kothor").creer_calcul("Faction", "Entité", "remonter", ["Élément parent › Élément parent"],
                                                 seulement_tags=["Entité"])
    assert _valeurs(cx, "Kupekugo", code) == [["SOC"]]


def test_ce_qu_un_calcul_lit_ne_se_retire_pas(cx):
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Faction", proprietes=[{"nom": "Devise", "type": "texte"},
                                                {"nom": "Mentor", "type": "fiches", "revers": "Élève",
                                                 "tags": ["terme:modele:Faction"]}])
    e.creer_calcul("Faction", "Devise du parent", "reprendre", ["Élément parent › Devise"])
    with pytest.raises(ed.ErreurEdition, match="sert au calcul de « Devise du parent »"):
        e.enregistrer_modele("Faction", retirer=["champ:Devise"])  # vide, mais lue
    e.creer_calcul("Faction", "Élèves", "compter", ["Élève"])
    code = cx.execute("SELECT code FROM type_relation WHERE libelle = 'Mentor'").fetchone()[0]
    with pytest.raises(ed.ErreurEdition, match="sert au calcul de « Élèves »"):
        e.enregistrer_modele("Faction", regles={"~" + code: None})  # le lien qui arrive
    with pytest.raises(ed.ErreurEdition, match="sert au calcul de « Élèves »"):
        e.supprimer_type_relation(code)  # aucun lien, mais lu
    e.retirer_calcul("Faction", "Élèves")
    e.supprimer_type_relation(code)


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_ecran_chemins():
    script = """
      import { entreesCalcul, reglageDe } from "./modeles.js";
      const r = reglageDe({ reglage: { recette: "remonter", entrees: ["Naissance › Géographie › Élément parent", "Mort"], tags: [] } });
      console.log(JSON.stringify(entreesCalcul(r)));
    """
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], cwd=SRC, capture_output=True, text=True,
                            check=True).stdout.strip()
    assert sortie == '["Naissance › Géographie › Élément parent","Mort"]'
