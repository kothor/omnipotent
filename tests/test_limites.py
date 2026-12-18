"""Bornes des modèles (cardinalité) : « au plus N » (un personnage a au plus une naissance) et « au moins N »
(0 = facultative, 1 = obligatoire, 2 ou plus ; un sous-modèle peut seulement le monter).

- la limite est une donnée du modèle (catalogue « limite_propriete », synchronisé), inscrite dans l'historique
  de la fiche du modèle ;
- un lien, un classement ou une valeur de trop est refusé à l'enregistrement, des deux côtés d'un lien ;
- les fiches qui dépassent déjà la limite sont comptées en défaut et listées ;
- la limite d'un modèle vaut pour ses sous-modèles, qui peuvent seulement la baisser ;
- l'écran « ⚙ Modèles » a une colonne « Au plus », la ligne de commande une option --au-plus."""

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
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"
PANIPO = "9615309b-bd73-5e21-ba81-f7e88e2d148d"      # personnage : 1 naissance, 1 mort, 3 cultures
NAISSANCE = "12b32f4c-f777-5389-a3f7-0780017c8922"   # « Naissance de Panipo »
MORT = "750d1220-b9e6-5a6e-a45e-cd173a5fd0d6"        # « Mort de Talike Panipo »


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _prop(m, cle):
    return next(x for x in m["liens"] if x["lien"] == cle)


def test_un_lien_de_trop_est_refuse(cx):
    e = ed.Edition(cx, "Kothor")
    e.limiter("Personnage", {"Personnages:Naissance": 1})
    with pytest.raises(ed.ErreurEdition, match="« Naissance » : au plus 1 pour une fiche « Personnage » : « Talike Panipo » en a déjà 1"):
        e.lier(PANIPO, "Personnages:Naissance", MORT)
    e.delier(PANIPO, "Personnages:Naissance", NAISSANCE)  # remplacer la naissance reste possible
    e.lier(PANIPO, "Personnages:Naissance", MORT)
    # côté cible : un événement « Naissance de » une seule personne
    e.limiter("Événement", {"~Personnages:Naissance": 1})
    autre = e.creer("Personnage", "Jumeau")
    with pytest.raises(ed.ErreurEdition, match="au plus 1"):
        e.lier(autre, "Personnages:Naissance", MORT)
    e.lier(autre, "Personnages:Naissance", NAISSANCE)


def test_fiches_qui_depassent_deja_en_defaut(cx):
    ed.Edition(cx, "Kothor").limiter("Personnage", {"Personnages:Culture": 2})
    m = modeles.modele(cx, "Personnage")
    culture = _prop(m, "Personnages:Culture")
    assert (culture["maximum"], culture["maximum_propre"], culture["trop"], culture["defauts"]) == (2, 2, 1, 1)
    assert m["defauts"] == 1
    liste = modeles.fiches_en_defaut(cx, "Personnage", "Personnages:Culture")
    assert liste["fiches"] == [{"id": PANIPO, "regle": "trop", "type": "Personnage", "nom": "Talike Panipo",
                                "nombre": 3, "maximum": 2}]
    assert _prop(modeles.modele(cx, "Personnage"), "Personnages:Naissance")["maximum"] is None


def test_un_sous_modele_peut_seulement_baisser_la_limite(cx):
    e = ed.Edition(cx, "Kothor")
    e.creer_modele("Venue au monde", "Événement")
    e.limiter("Événement", {"axe:sorte": 2})
    m = _prop(modeles.modele(cx, "Venue au monde"), "axe:sorte")
    assert (m["maximum"], m["maximum_propre"], m["maximum_de"], m["maximum_impose"]) == (2, None, "Événement", 2)
    with pytest.raises(ed.ErreurEdition, match="peut seulement baisser"):
        e.limiter("Venue au monde", {"axe:sorte": 3})
    e.limiter("Venue au monde", {"axe:sorte": 2})  # égale : inutile, retirée aussitôt
    assert _prop(modeles.modele(cx, "Venue au monde"), "axe:sorte")["maximum_propre"] is None
    e.limiter("Venue au monde", {"axe:sorte": 1})
    assert _prop(modeles.modele(cx, "Venue au monde"), "axe:sorte")["maximum"] == 1
    e.limiter("Événement", {"axe:sorte": 1})  # le parent rejoint le sous-modèle : sa limite devient inutile
    assert _prop(modeles.modele(cx, "Venue au monde"), "axe:sorte")["maximum_propre"] is None
    assert "plus de limite propre" in ed.historique(cx, "type:Venue au monde")[0]["resume"]
    with pytest.raises(ed.ErreurEdition, match="1 ou plus"):
        e.limiter("Événement", {"axe:sorte": 0})


def test_classement_et_valeur_de_trop_refuses(cx):
    e = ed.Edition(cx, "Kothor")
    e.limiter("Événement", {"axe:sorte": 1, "champ:début": 1})
    with pytest.raises(modeles.ErreurModele, match="au plus 1"):
        e.modifier(NAISSANCE, classer=["sorte:Mort"])
    e.modifier(NAISSANCE, champs={"début": "1888-10-26"})  # remplacer la valeur n'en ajoute pas
    assert modeles.nombre(cx, NAISSANCE, ("#champ", "début")) == 1


def test_limites_dans_le_catalogue_et_l_historique(cx, tmp_path):
    ed.Edition(cx, "Kothor").limiter("Personnage", {"Personnages:Naissance": 1, "axe:sorte": 3})
    resume = ed.historique(cx, "type:Personnage")[0]["resume"]
    assert "« Naissance » : au plus 1" in resume
    assert "limite_propriete" in donnees.CATALOGUES
    donnees.ecrire(cx, tmp_path)
    lignes = [json.loads(x) for x in
              (tmp_path / "catalogues" / "limite_propriete.jsonl").read_text(encoding="utf-8").splitlines()]
    assert {(x["nature"], x["code"], x["sens"], x["maximum"]) for x in lignes} == {
        ("lien", "rel:Personnages:Naissance", "sortant", 1), ("axe", "sorte", "", 3)}
    relue = donnees.lire(tmp_path, tmp_path / "relue.db")
    assert _prop(modeles.modele(relue, "Personnage"), "Personnages:Naissance")["maximum"] == 1
    ed.Edition(cx, "Kothor").limiter("Personnage", {"Personnages:Naissance": None})
    assert "plus de limite propre (avant : au plus 1)" in ed.historique(cx, "type:Personnage")[0]["resume"]


def test_api_et_ligne_de_commande(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/modeles/Personnage/limites", json={"limites": {"Personnages:Culture": 1}})
    assert r.status_code == 200 and _prop(r.json(), "Personnages:Culture")["trop"] == 1
    r = client.get("/api/modeles/Personnage/defauts", params={"lien": "Personnages:Culture"})
    assert r.json()["fiches"][0]["nombre"] == 3
    assert client.post("/api/modeles/Personnage/limites", json={"limites": {"Personnages:Culture": 0}}).status_code == 400
    sortie = subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(base), "modele", "Personnage",
                             "--au-plus", "Personnages:Naissance=1"], capture_output=True, text=True, check=True).stdout
    assert "« Naissance » : facultatif" in sortie and "au plus 1" in sortie
    sortie = subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(base), "modele", "Personnage",
                             "--au-moins", "Personnages:Espèce=2"], capture_output=True, text=True, check=True).stdout
    assert "« Espèce » : obligatoire" in sortie and "au moins 2" in sortie


def test_au_moins_suit_la_regle_et_compte_les_fiches_en_defaut(cx):
    e = ed.Edition(cx, "Kothor")
    culture = lambda: _prop(modeles.modele(cx, "Personnage"), "Personnages:Culture")
    assert (culture()["minimum"], culture()["regle"]) == (0, "facultatif")
    e.limiter("Personnage", minimums={"Personnages:Culture": 1})  # au moins 1 = obligatoire
    assert (culture()["minimum"], culture()["regle"], culture()["minimum_propre"]) == (1, "obligatoire", None)
    e.limiter("Personnage", minimums={"Personnages:Culture": 4})
    c = culture()
    assert (c["minimum"], c["minimum_propre"], c["trop_peu"]) == (4, 4, 1)  # Talike Panipo en a 3
    assert modeles.fiches_en_defaut(cx, "Personnage", "Personnages:Culture")["fiches"][0]["minimum"] == 4
    assert "au moins 4" in ed.historique(cx, "type:Personnage")[0]["resume"]
    with pytest.raises(ed.ErreurEdition, match="au plus 2 mais au moins 4"):
        e.limiter("Personnage", {"Personnages:Culture": 2})
    e.limiter("Personnage", minimums={"Personnages:Culture": 0})  # au moins 0 = facultatif, minimum retiré
    assert (culture()["minimum"], culture()["regle"], culture()["minimum_propre"]) == (0, "facultatif", None)


def test_un_sous_modele_peut_seulement_monter_le_minimum(cx):
    e = ed.Edition(cx, "Kothor")
    e.creer_modele("Venue au monde", "Événement")
    e.limiter("Événement", minimums={"axe:sorte": 2})
    p = _prop(modeles.modele(cx, "Venue au monde"), "axe:sorte")
    assert (p["regle"], p["minimum"], p["minimum_impose"], p["minimum_de"]) == ("obligatoire", 2, 2, "Événement")
    with pytest.raises(ed.ErreurEdition, match="peut seulement"):
        e.limiter("Venue au monde", minimums={"axe:sorte": 0})
    with pytest.raises(ed.ErreurEdition, match="seulement monter"):
        e.limiter("Venue au monde", minimums={"axe:sorte": 1})
    e.limiter("Venue au monde", minimums={"axe:sorte": 3})
    assert _prop(modeles.modele(cx, "Venue au monde"), "axe:sorte")["minimum"] == 3
    e.limiter("Événement", minimums={"axe:sorte": 3})  # le parent rejoint : le minimum du sous-modèle est retiré
    assert _prop(modeles.modele(cx, "Venue au monde"), "axe:sorte")["minimum_propre"] is None


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_colonne_au_plus_dans_l_interface():
    script = (f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              "console.log(JSON.stringify([m.lireLimite(''), m.lireLimite(' 2 '), m.lireLimite('0').erreur ? 'e' : '',"
              "m.lireLimite('1.5').erreur ? 'e' : '', m.lireLimite('3', 2).erreur ? 'e' : '',"
              "m.lireLimite('-1').limite, m.lireLimite('0', null, 1).limite, m.lireLimite('1', null, 2).limite,"
              "m.lireMinimum('-3').minimum, m.lireMinimum('').minimum, m.lireMinimum('1', 2).erreur ? 'e' : '',"
              "m.limiteGrise({maximum: 2}), m.limiteGrise({maximum: null}),"
              "m.montree({fiches: 0, defauts: 0, regle: 'facultatif', maximum_propre: 1, lien: 'x'})]));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(sortie.stdout) == [{"limite": None}, {"limite": 2}, "e", "e", "e", None, None, None,
                                         0, None, "e", "2", "∞", True]
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "noterLimite(" in page and "Au plus" in page and "Au moins" in page and "en a ${f.nombre}" in page
    # les bornes attendent « Enregistrer » (#78) : {limites, minimums} partent avec le reste du modèle
    assert "noterMinimum(" in page and "corps.limites" in (SRC / "modeles.js").read_text(encoding="utf-8")
    # « Au moins » seulement pour les obligatoires ; cases texte (« ∞ », « -1 », vide), tout sélectionné au clic
    assert '{regle === "obligatoire" ? "Au moins" : ""}' in page and page.count('type="text" inputmode="numeric"') == 2
    assert "e.currentTarget.select()" in page
    css = (SRC / "style.css").read_text(encoding="utf-8")  # les colonnes restent dans le bloc, alignées
    assert ".bloc-regle { min-width: 0; overflow-x: auto; }" in css and "minmax(140px, 1fr) minmax(0, 200px)" in css
