"""Calculs à la main (Kothor, 21/12) : « remonter plus, pas que de 1 niveau » (un chemin d'autant d'étapes qu'on
veut), plusieurs propriétés pour Reprendre et Remonter, les tags hérités comptent, et un changement sur un modèle ne
casse pas un calcul : ce qu'il lit ne se retire pas (propriété même vide, lien qui arrive, type de lien)."""

import shutil
import subprocess

import pytest

from omnipotent import edition as ed
from omnipotent import modeles
from omnipotent.base import ouvrir
from tests.test_calculs_remonter import _id, _valeurs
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


def test_un_jusqu_au_tag_par_entree(cx):
    # Kothor, 22/12 : « il faut un "jusqu'au tag" pour chaque élément » : Kupekugo → SOC (tag) et → CON (en haut)
    e = ed.Edition(cx, "Kothor")
    e.creer_tag("Niveau intermédiaire")
    e.modifier(_id(cx, "SOC"), classer=["Niveau intermédiaire"])
    code = e.creer_calcul("Faction", "Niveaux", "remonter", ["Élément parent", "Élément parent"],
                          seulement_tags=[["Niveau intermédiaire"], []])
    assert _valeurs(cx, "Kupekugo", code) == [["SOC"], ["CON (Nomolol)"]]
    tag = cx.execute("SELECT id FROM terme WHERE libelle = 'Niveau intermédiaire'").fetchone()[0]
    ligne = next(x for x in modeles.modele(cx, "Faction")["liens"] if x["libelle"] == "Niveaux")
    assert ligne["reglage"]["tags"] == [[tag], []]
    assert ligne["calcul"] == "remonter Élément parent jusqu'au tag « Niveau intermédiaire » + Élément parent"
    e.creer_tag("Arrêt")  # posé sur aucune fiche, seulement dans le « jusqu'au tag » d'une entrée
    e.modifier_calcul("Faction", "Niveaux", "remonter", ["Élément parent", "Élément parent"], [[], ["Arrêt"]])
    with pytest.raises(ed.ErreurEdition, match="Niveaux"):
        e.supprimer_terme("tags", "Arrêt")


def test_api_un_tag_par_entree(tmp_path):
    from fastapi.testclient import TestClient

    from omnipotent.api import creer_app
    base = tmp_path / "o.db"
    _preparer(ouvrir(base)).commit()
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/modeles/Faction/calcul/apercu",
                    json={"recette": "remonter", "entrees": ["Élément parent", "Élément parent"], "tags": [[], []]})
    assert r.status_code == 200, r.text
    r = client.post("/api/modeles/Faction/enregistrer", json={"regles": {}, "proprietes": [
        {"nom": "Niveaux", "type": "calcul", "recette": "remonter", "entrees": ["Élément parent"],
         "tags_calcul": [["terme:modele:Faction"]]}]})
    assert r.status_code == 200, r.text


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_ecran_un_tag_par_entree():
    script = """
      import { reglageDe, noterCalcul, attenteVide } from "./modeles.js";
      const p = { lien: "sorte:niveaux", reglage: { recette: "remonter", entrees: ["Élément parent", "Élément parent"],
        tags: [["t-macro"], ["t-astre"]] } };
      const r = reglageDe(p);
      const meme = noterCalcul(attenteVide(), p, r);
      const echange = noterCalcul(attenteVide(), p, { ...r, tags: [["t-astre"], ["t-macro"]] });
      console.log(JSON.stringify(r.tags), Object.keys(meme.calculs).length, JSON.stringify(echange.calculs["sorte:niveaux"].tags_calcul));
    """
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], cwd=SRC, capture_output=True, text=True,
                            check=True).stdout.strip()
    assert sortie == '[["t-macro"],["t-astre"]] 0 [["t-astre"],["t-macro"]]'
    reglage = (SRC / "CalculReglage.svelte").read_text(encoding="utf-8")
    assert 'class="jusqu-au-tag"' in reglage


def test_ecran_long_chemin_passe_a_la_ligne():
    """Un chemin de plusieurs « › » passe à la ligne au lieu de sortir du cadre du réglage."""
    reglage = (SRC / "CalculReglage.svelte").read_text(encoding="utf-8")
    style = reglage[reglage.index("<style>"):]
    entree = next(ligne for ligne in style.splitlines() if ligne.strip().startswith(".entree {"))
    assert "flex-wrap: wrap" in entree and "max-width: 100%" in entree


def test_ecran_meme_tag_sur_deux_lignes():
    """Un tag déjà pris par une ligne de Remonter reste proposé aux autres lignes (ex. Naissance et Mort
    jusqu'au tag Macro-région) : la recherche n'écarte que les tags de la même ligne."""
    reglage = (SRC / "CalculReglage.svelte").read_text(encoding="utf-8")
    assert "source={(t) => chercherTag(t, liste)}" in reglage
