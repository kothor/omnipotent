"""Écran des modèles : comme pour les fiches, chaque changement (règle glissée d'un bloc à l'autre, encart coché,
réordonné, renommé) reste EN ATTENTE à l'écran, sans appel au serveur, jusqu'à « Enregistrer » : la barre du bas
envoie tout d'un bloc (/api/modeles/{code}/enregistrer), tout passe ou rien, une seule ligne d'historique.
Avant, chaque geste écrivait aussitôt et recalculait tout le modèle (≈1 s sur la vraie base : le « minifreeze »)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent import modeles
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"


@pytest.fixture
def client(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    return TestClient(creer_app(base, auteur="Kothor"))


def _regle(m, lien):
    return next(p for p in m["liens"] if p["lien"] == lien)


def test_regles_et_encart_d_un_bloc_une_ligne_d_historique(client):
    avant = len(client.get("/api/objets/type:Personnage/historique").json())
    r = client.post("/api/modeles/Personnage/enregistrer", json={
        "regles": {"Personnages:Culture": "obligatoire", "Personnages:Mort": "interdit"},
        "encart": [{"cle": "Personnages:Culture", "libelle": "Peuple"}]})
    assert r.status_code == 200, r.text
    m = r.json()
    assert _regle(m, "Personnages:Culture")["regle"] == "obligatoire"
    assert _regle(m, "Personnages:Mort")["regle"] == "interdit"
    assert [(x["cle"], x["libelle"]) for x in m["encart"]["lignes"]] == [("Personnages:Culture", "Peuple")]
    h = client.get("/api/objets/type:Personnage/historique").json()
    assert len(h) == avant + 1 and h[0]["auteur"] == "Kothor"  # un seul « Enregistrer » = une seule ligne


def test_rien_n_est_garde_si_une_partie_echoue(client):
    encart_avant = client.get("/api/modeles/Personnage").json()["encart"]["lignes"]
    r = client.post("/api/modeles/Personnage/enregistrer", json={
        "regles": {"Personnages:Culture": "obligatoire"}, "encart": ["sorte:inconnue"]})
    assert r.status_code == 400
    m = client.get("/api/modeles/Personnage").json()
    assert _regle(m, "Personnages:Culture")["regle"] == "facultatif"  # la règle n'a pas été gardée
    assert m["encart"]["lignes"] == encart_avant


def test_regles_puis_encart_une_propriete_autorisee_peut_entrer_dans_l_encart(client):
    # interdite au départ : l'autoriser et la cocher dans le même « Enregistrer » passe
    assert client.post("/api/modeles/Personnage/enregistrer", json={"regles": {"Personnages:Culture": "interdit"}}).status_code == 200
    r = client.post("/api/modeles/Personnage/enregistrer", json={
        "regles": {"Personnages:Culture": None}, "encart": ["Personnages:Culture"]})
    assert r.status_code == 200, r.text
    assert [x["cle"] for x in r.json()["encart"]["lignes"]] == ["Personnages:Culture"]


def test_encart_absent_inchange_null_reprend_le_parent(client):
    propre = ["Histoire:Géographie", "sorte:periode"]
    assert client.post("/api/modeles/Événement ponctuel/enregistrer", json={"encart": propre}).status_code == 200
    m = client.post("/api/modeles/Événement ponctuel/enregistrer", json={"regles": {"Histoire:Géographie": "obligatoire"}}).json()
    assert [x["cle"] for x in m["encart"]["lignes"]] == propre  # pas d'« encart » : on n'y touche pas
    # le modèle donne aussi l'encart du parent, pour le montrer avant « Enregistrer »
    parent = client.get("/api/modeles/Événement").json()["encart"]["lignes"]
    assert m["encart"]["du_parent"]["lignes"] == parent and m["encart"]["du_parent"]["herite_de"] == "Événement"
    m = client.post("/api/modeles/Événement ponctuel/enregistrer", json={"encart": None}).json()
    assert m["encart"]["herite_de"] == "Événement" and m["encart"]["lignes"] == parent


def test_rien_a_enregistrer(client):
    r = client.post("/api/modeles/Personnage/enregistrer", json={})
    assert r.status_code == 400 and "rien à enregistrer" in r.json()["detail"]


def test_edition_enregistrer_modele_en_python(tmp_path):
    cx = ouvrir(":memory:")
    importer(cx, Export(ICI / "echantillon"))
    ed.Edition(cx, "Claude").enregistrer_modele("Personnage", {"Personnages:Culture": "obligatoire"}, ["Personnages:Culture"])
    assert modeles.regle(cx, "Personnage", "Personnages:Culture") == "obligatoire"
    assert [x["cle"] for x in modeles.modele(cx, "Personnage")["encart"]["lignes"]] == ["Personnages:Culture"]


def _node(script):
    debut = f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
    sortie = subprocess.run(["node", "--input-type=module", "-e", debut + script], capture_output=True, text=True,
                            check=True)
    return json.loads(sortie.stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_l_ecran_montre_l_attente_sans_appel():
    # un modèle reçu du serveur (sous-modèle) : deux propriétés et un encart propre
    modele = {"parent": "Événement", "liens": [
        {"lien": "a", "regle": "facultatif", "propre": None, "heritee": "facultatif", "fiches": 3, "sans": 7, "defauts": 0},
        {"lien": "b", "regle": "obligatoire", "propre": "obligatoire", "heritee": "facultatif", "fiches": 9, "sans": 1, "defauts": 1}],
        "encart": {"lignes": [{"cle": "a", "libelle": "A"}], "propre": True, "herite_de": None,
                   "du_parent": {"lignes": [{"cle": "b", "libelle": "B"}], "herite_de": "Événement"}}}
    r = _node(f"""
      const M = {json.dumps(modele)};
      let att = m.attenteVide();
      const vu = (a) => m.appliquerAttente(M, a);
      const p = (a, l) => vu(a).liens.find((x) => x.lien === l);
      const r = [];
      att = m.noterRegle(att, p(att, "a"), "interdit");               // glisser « a » dans Interdites
      r.push([p(att, "a").regle, p(att, "a").enAttente, p(att, "a").defauts]);  // 3 fiches l'ont : ~3 en défaut
      att = m.noterRegle(att, p(att, "b"), null);                     // « b » reprend la règle du parent
      r.push([p(att, "b").regle, p(att, "b").propre]);
      r.push(m.resumeAttente(att));
      att = m.noterRegle(att, p(att, "a"), null);                     // « a » revient à l'enregistré : plus rien
      r.push(Object.keys(att.regles));
      att = m.noterEncart(att, M.encart, null);                       // reprendre l'encart du parent
      r.push([vu(att).encart.lignes.map((l) => l.cle), vu(att).encart.herite_de, m.nombreEnAttente(att)]);
      r.push(m.corpsEnregistrement(att));
      att = m.noterEncart(att, M.encart, [{{cle: "a", libelle: "A"}}]);  // de nouveau comme l'enregistré
      r.push(att.encart === undefined);
      r.push(M.liens[0].regle);                                       // le modèle reçu n'est pas touché
      console.log(JSON.stringify(r));""")
    assert r == [["interdit", True, 3], ["facultatif", None], ["2 propriétés changées"], ["b"],
                 [["b"], "Événement", 2], {"regles": {"b": None}, "encart": None}, True, "facultatif"]


def test_la_page_attend_enregistrer():
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    # plus aucun envoi immédiat : un seul appel, celui d'« Enregistrer »
    assert "reglerModele(" not in page and "encartModele(" not in page
    assert "enregistrerModele(" in page and "barre-edition" in page and ">Enregistrer<" in page and ">Annuler<" in page
    assert "garder(" in page and "beforeunload" in page  # quitter avec des changements : on demande
    assert "export function garder" in (SRC / "route.svelte.js").read_text(encoding="utf-8")


NAISSANCE = "Personnages:Naissance"


def test_details_des_lignes_de_l_encart_attendent_aussi_enregistrer(client):
    """Ce qu'une ligne de lien montre de chaque fiche liée (#76) part avec le reste, d'un bloc."""
    m = client.get("/api/modeles/Personnage").json()
    ligne = next(x for x in m["encart"]["lignes"] if x["cle"] == NAISSANCE)
    assert ligne["lien"] and ligne["details"] is None  # l'écran sait ce qui est enregistré
    d = client.get("/api/modeles/Personnage/encart/details", params={"cle": NAISSANCE}).json()
    assert d["par_defaut"] and d["defaut"] == d["choisis"]  # pour « ↺ Affichage par défaut » sans appel
    lignes = [{**x, "details": ["nom"]} if x["cle"] == NAISSANCE else x for x in m["encart"]["lignes"]]
    corps = {"regles": {"Personnages:Culture": "obligatoire"},
             "encart": [{k: v for k, v in x.items() if k in ("cle", "libelle", "details")} for x in lignes]}
    r = client.post("/api/modeles/Personnage/enregistrer", json=corps)
    assert r.status_code == 200, r.text
    assert next(x for x in r.json()["encart"]["lignes"] if x["cle"] == NAISSANCE)["details"] == ["nom"]
    assert client.get("/api/modeles/Personnage/encart/details", params={"cle": NAISSANCE}).json()["choisis"] == ["nom"]


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_details_en_attente_dans_l_ecran():
    enregistre = {"propre": True, "lignes": [{"cle": "n", "libelle": "Naissance", "details": None}]}
    r = _node(f"""
      const E = {json.dumps(enregistre)};
      let att = m.attenteVide();
      att = m.noterEncart(att, E, [{{cle: "n", libelle: "Naissance", details: ["nom"]}}]);
      const r = [m.resumeAttente(att), m.corpsEnregistrement(att).encart];
      att = m.noterEncart(att, E, [{{cle: "n", libelle: "Naissance", details: null}}]);  // ↺ par défaut
      r.push(att.encart === undefined);
      console.log(JSON.stringify(r));""")
    assert r == [["l'encart"], [{"cle": "n", "libelle": "Naissance", "details": ["nom"]}], True]
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    debut = page.index("function reglerDetails")
    assert "api." not in page[debut:page.index("\n  }\n", debut)]  # pas d'envoi au clic


def test_au_moins_et_au_plus_attendent_aussi_enregistrer(client):
    """Les colonnes « Au moins » / « Au plus » (#77) partent avec le reste, d'un bloc, une ligne d'historique."""
    avant = len(client.get("/api/objets/type:Personnage/historique").json())
    r = client.post("/api/modeles/Personnage/enregistrer", json={
        "regles": {"Personnages:Culture": "obligatoire"},
        "limites": {NAISSANCE: 1}, "minimums": {"Personnages:Espèce": 1}})
    assert r.status_code == 200, r.text
    m = r.json()
    assert _regle(m, NAISSANCE)["maximum"] == 1
    assert _regle(m, "Personnages:Espèce")["regle"] == "obligatoire"  # au moins 1 : obligatoire
    assert _regle(m, "Personnages:Culture")["regle"] == "obligatoire"
    assert len(client.get("/api/objets/type:Personnage/historique").json()) == avant + 1
    # tout ou rien : une borne refusée n'enregistre pas la règle envoyée avec
    r = client.post("/api/modeles/Personnage/enregistrer", json={
        "regles": {"Personnages:Culture": None}, "limites": {NAISSANCE: 0}})
    assert r.status_code == 400
    assert _regle(client.get("/api/modeles/Personnage").json(), "Personnages:Culture")["regle"] == "obligatoire"


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_bornes_en_attente_dans_l_ecran():
    modele = {"parent": None, "encart": {"lignes": [], "propre": True}, "liens": [
        {"lien": "a", "regle": "facultatif", "propre": None, "fiches": 3, "sans": 7, "defauts": 0,
         "minimum": 0, "minimum_propre": None, "maximum": None, "maximum_propre": None}]}
    r = _node(f"""
      const M = {json.dumps(modele)};
      let att = m.attenteVide();
      const p = (a) => m.appliquerAttente(M, a).liens[0];
      const r = [];
      att = m.noterLimite(att, p(att), 2);
      r.push([p(att).maximum, p(att).enAttente, m.resumeAttente(att)]);
      att = m.noterMinimum(att, p(att), 1);                   // au moins 1 : la ligne passe dans Obligatoires
      r.push([p(att).regle, p(att).minimum, p(att).defauts, m.nombreEnAttente(att)]);
      att = m.noterRegle(att, p(att), "interdit");            // glisser ensuite remplace le minimum en attente
      r.push([p(att).regle, Object.keys(att.minimums)]);
      att = m.noterLimite(att, p(att), null);                 // retour à l'enregistré
      r.push(m.corpsEnregistrement(att));
      console.log(JSON.stringify(r));""")
    assert r == [[2, True, ["1 propriété changée"]], ["obligatoire", 1, 7, 1],
                 ["interdit", []], {"regles": {"a": "interdit"}}]
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "limiterModele(" not in page  # « Au plus » / « Au moins » : plus d'envoi à la touche Entrée
