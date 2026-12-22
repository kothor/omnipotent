"""Un calcul enregistré se change (Kothor, 21/12 : « le calcul devrait pouvoir être édité, une fois enregistré ») :
recette, entrées et tags, sans perdre sa place dans l'encart ; et il se voit dans les Propriétés de la fiche, pas
seulement dans l'encart (« je l'ai pas bien vu dans les propriétés normales »)."""

import shutil
import subprocess

import pytest

from omnipotent import edition as ed
from omnipotent import modeles
from omnipotent.base import ouvrir
from omnipotent.edition import lecture
from tests.test_calculs_remonter import _id, _valeurs
from tests.test_lien_double import SRC
from tests.test_recettes_calculs import _preparer


@pytest.fixture
def cx():
    return _preparer(ouvrir(":memory:"))


def _ligne(cx, nom):
    return next(x for x in modeles.modele(cx, "Faction")["liens"] if x["libelle"] == nom)


def test_changer_un_calcul_garde_sa_place(cx):
    e = ed.Edition(cx, "Kothor")
    e.creer_tag("Niveau intermédiaire")
    e.modifier(_id(cx, "SOC"), classer=["Niveau intermédiaire"])
    code = e.creer_calcul("Faction", "Niveau", "remonter", ["Élément parent"], seulement_tags=["Niveau intermédiaire"])
    e.regler_encart("Faction", ["sorte:" + code])
    tag = cx.execute("SELECT id FROM terme WHERE libelle = 'Niveau intermédiaire'").fetchone()[0]
    assert _ligne(cx, "Niveau")["reglage"] == {"recette": "remonter", "entrees": ["Élément parent"], "tags": [[tag]]}
    assert _valeurs(cx, "Kupekugo", code) == [["SOC"]]
    # sans tag : tout en haut ; même code, toujours dans l'encart
    e.enregistrer_modele("Faction", calculs={"sorte:" + code: {"recette": "remonter", "entrees": ["Élément parent"],
                                                                "tags_calcul": []}})
    assert _valeurs(cx, "Kupekugo", code) == [["CON (Nomolol)"]]
    assert {"sorte": code} in [{k: v for k, v in x.items() if k == "sorte"} for x in modeles.encart_propre(cx, "type:Faction")]
    assert _ligne(cx, "Niveau")["reglage"]["tags"] == [[]]
    # une autre recette
    e.modifier_calcul("Faction", "Niveau", "compter", ["Élément parent"])
    assert _valeurs(cx, "Kupekugo", code) == [["1"]]


def test_refus(cx):
    e = ed.Edition(cx, "Kothor")
    code = e.creer_calcul("Faction", "Niveau", "remonter", ["Élément parent"])
    with pytest.raises(ed.ErreurEdition, match="au moins une entrée"):
        e.enregistrer_modele("Faction", calculs={"sorte:" + code: {"recette": "remonter", "entrees": []}})
    with pytest.raises(ed.ErreurEdition, match="pas un calcul déclaré"):
        e.modifier_calcul("Faction", "Inconnu", "remonter", ["Élément parent"])
    assert _valeurs(cx, "Kupekugo", code) == [["CON (Nomolol)"]]  # rien n'a changé


def test_le_calcul_dans_les_proprietes_de_la_fiche(cx):
    e = ed.Edition(cx, "Kothor")
    e.creer_calcul("Faction", "Tout en haut", "remonter", ["Élément parent"])
    f = lecture.fiche(cx, _id(cx, "Kupekugo"))
    p = next(x for x in f["proprietes"] if x["nature"] == "calcul" and x["libelle"] == "Tout en haut")
    assert p["cle"].startswith("sorte:") and [[m["texte"] for m in v] for v in p["valeurs"]] == [["CON (Nomolol)"]]


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_ecran():
    script = """
      import { reglageDe, noterCalcul, corpsEnregistrement, nombreEnAttente, attenteVide } from "./modeles.js";
      const p = { lien: "sorte:region", reglage: { recette: "reprendre", entrees: ["Naissance › Géographie"], tags: [] } };
      const r = reglageDe(p);
      const meme = noterCalcul(attenteVide(), p, r);
      const autre = noterCalcul(attenteVide(), p, { ...r, entrees: ["Naissance › Date", "Mort › Géographie"] });
      console.log(JSON.stringify(r), nombreEnAttente(meme), JSON.stringify(corpsEnregistrement(autre).calculs));
    """
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], cwd=SRC, capture_output=True, text=True,
                            check=True).stdout.strip()
    assert sortie == ('{"recette":"reprendre","entrees":["Naissance › Géographie"],"suite":"","tags":[]} 0 '
                      '{"sorte:region":{"recette":"reprendre","entrees":["Naissance › Date","Mort › Géographie"],'
                      '"tags_calcul":[]}}')


def test_modifier_le_calcul_visible_et_proprietes_acceptees():
    # Kothor, 22/12 : « je peux toujours pas éditer le calcul » ; le clic sur « calcul de » (gris) ne se voyait pas
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert 'class="lien modifier-calcul"' in page and "✎ modifier le calcul" in page
    # le réglage ne propose que ce que le serveur accepte (déclarée, héritée, spéciale, ou que des fiches ont)
    reglage = (SRC / "CalculReglage.svelte").read_text(encoding="utf-8")
    assert "p.propre || p.herite_de || p.speciale_imposee || p.declaree || p.fiches > 0" in reglage
