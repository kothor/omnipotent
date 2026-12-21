"""L'encart se choisit dans l'écran des modèles (colonne « Encart ») : ce qui est coché va dans l'encart des
fiches, dans l'ordre choisi en glissant les lignes ; le reste va dans le corps de la page. Un sous-modèle
prend l'encart de son parent tant qu'on ne change pas le sien, et le réglage n'est plus écrasé par
``organiser``."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import donnees, modeles
from omnipotent import edition as ed
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import CONFIG, importer
from omnipotent.organisation import organiser

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"
GUERRE = "Guerre dozoni rosum"  # Événement prolongé de l'échantillon (inventé)


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _libelles(cx, nom):
    return [e["libelle"] for e in ed.fiche(cx, ed.resoudre(cx, nom))["encart"]]


def test_le_modele_donne_son_encart_et_d_ou_il_vient(cx):
    m = modeles.modele(cx, "Événement prolongé")
    assert m["encart"]["herite_de"] == "Événement" and not m["encart"]["propre"]
    cles = [x["cle"] for x in m["encart"]["lignes"]]
    assert cles[0] == "sorte:periode" and "Histoire:Géographie" in cles
    assert not [c for c in cles if c.startswith("axe:")]  # ni tags ni univers (à part, Kothor 20/12)
    assert "calculees" not in m["encart"]  # plus de « Lignes calculées » : ce sont des propriétés (PR 8)
    assert next(x for x in m["liens"] if x["lien"] == "sorte:periode")["nature"] == "calcul"
    assert modeles.modele(cx, "Événement")["encart"]["propre"]


def test_cocher_et_reordonner_change_l_encart_des_fiches(cx):
    e = ed.Edition(cx, "Kothor")
    e.regler_encart("Événement prolongé", ["Histoire:Géographie", "sorte:periode"])
    assert _libelles(cx, GUERRE) == ["Lieu", "Date"]  # libellés gardés, nouvel ordre
    # le sous-modèle a désormais le sien ; « Histoire » garde le sien, intact
    assert modeles.modele(cx, "Événement prolongé")["encart"]["propre"]
    assert modeles.modele(cx, "Événement")["encart"]["lignes"][0]["cle"] == "sorte:periode"
    # libellé changé ; puis retour à l'encart du parent
    e.regler_encart("Événement prolongé", [{"cle": "sorte:periode", "libelle": "Quand"}])
    assert _libelles(cx, GUERRE) == ["Quand"]
    e.regler_encart("Événement prolongé", None)
    assert _libelles(cx, GUERRE)[0] == "Date" and "Lieu" in _libelles(cx, GUERRE)


def test_ce_qui_n_est_plus_dans_l_encart_revient_dans_la_page(cx):
    o = ed.resoudre(cx, GUERRE)
    cache = {k for e in ed.fiche(cx, o)["encart"] for k in e["cache"].values()}
    assert "Histoire:Géographie" in cache
    ed.Edition(cx, "Kothor").regler_encart("Événement", ["sorte:periode"])
    cache = {k for e in ed.fiche(cx, o)["encart"] for k in e["cache"].values()}
    assert "Histoire:Géographie" not in cache  # le lieu s'affiche de nouveau dans le corps de la page


def test_refus_propriete_interdite_inconnue_ou_en_double(cx):
    e = ed.Edition(cx, "Kothor")
    e.regler_liens("Lieu", {"Géographie:Élément parent": "interdit"})
    for lignes, message in ((["Géographie:Élément parent"], "interdit"), (["Inconnu:Rien"], "inconnu"),
                            (["sorte:rien"], "pas une propriété calculée"), (["sorte:modele"], "pas une propriété calculée"),
                            (["Histoire:Géographie", "Histoire:Géographie"], "deux fois"),
                            (["axe:univers"], "toujours en tête"), (["axe:sorte"], "tag")):
        with pytest.raises(ed.ErreurEdition, match=message):
            e.regler_encart("Lieu", lignes)
    with pytest.raises(ed.ErreurEdition, match="racine"):
        e.regler_encart("Lieu", None)  # un modèle racine n'a pas de parent


def test_organiser_n_ecrase_plus_l_encart_regle(cx):
    ed.Edition(cx, "Kothor").regler_encart("Personnage", ["sorte:duree"])
    organiser(cx, CONFIG)
    assert modeles.modele(cx, "Personnage")["encart"]["lignes"][0]["cle"] == "sorte:duree"
    assert len(modeles.modele(cx, "Personnage")["encart"]["lignes"]) == 1


def test_historique_catalogue_et_synchro(cx, tmp_path):
    ed.Edition(cx, "Kothor").regler_encart("Personnage", ["Personnages:Mort", "sorte:duree"])
    tid = modeles._type_id(cx, "Personnage")
    assert ed.historique(cx, tid)[0]["resume"] == "encart : Mort, Âge à la mort"
    donnees.ecrire(cx, tmp_path / "d")
    ligne = next(json.loads(x) for x in (tmp_path / "d" / "catalogues" / "type.jsonl").read_text("utf-8").splitlines()
                 if json.loads(x)["code"] == "Personnage")
    assert [e.get("lien") or e.get("sorte") for e in json.loads(ligne["encart"])] == ["Personnages:Mort", "duree"]
    autre = donnees.lire(tmp_path / "d", tmp_path / "b.db")
    assert [x["cle"] for x in modeles.modele(autre, "Personnage")["encart"]["lignes"]] == \
        ["Personnages:Mort", "sorte:duree"]


def test_api_et_ligne_de_commande(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/modeles/Histoire/encart", json={"lignes": [{"cle": "sorte:periode"}]})
    assert r.status_code == 200 and [x["libelle"] for x in r.json()["encart"]["lignes"]] == ["Date"]
    r = client.post("/api/modeles/Histoire/encart", json={"lignes": ["sorte:rien"]})
    assert r.status_code == 400
    lancer = lambda *x: subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(base), *x],
                                       capture_output=True, text=True, check=True).stdout
    sortie = lancer("modele", "Événement ponctuel", "--encart", "sorte:periode")
    assert "Encart : Date [sorte:periode]" in sortie
    assert "Encart (hérité de Événement)" in lancer("modele", "Événement ponctuel", "--encart", "herite")


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_cocher_et_glisser_dans_l_interface():
    script = (f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              "let L = [{cle: 'a', libelle: 'A'}, {cle: 'b', libelle: 'B'}];"
              "const r = [];"
              "L = m.basculerEncart(L, {lien: 'c', libelle: 'C'}); r.push(L.map((l) => l.cle).join(''));"
              "L = m.deplacerEncart(L, 2, 0); r.push(L.map((l) => l.cle).join(''));"
              "L = m.basculerEncart(L, {lien: 'a'}); r.push(L.map((l) => l.cle).join(''));"
              "r.push(m.dansEncart(L, 'b')); console.log(JSON.stringify(r));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(sortie.stdout) == ["abc", "cab", "cb", 1]
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "case-encart" in page and "Lignes calculées" not in page  # des propriétés calculées (PR 8)
