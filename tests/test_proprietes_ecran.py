"""Propriétés à l'écran (Kothor, 17/12) : « + Nouvelle propriété » en mode Propriétés (nom et type) ; sur la page
d'un modèle, « + Ajouter une propriété » cherche dans toutes les propriétés et peut en créer une ; une propriété
imposée par la famille est rouge (la date d'un événement, aussi chez ses héritiers), déclarée sur ce modèle verte,
sur un parent orange, même facultative."""

import json
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"


def _js(module, expression):
    script = (f"const m = await import({json.dumps((SRC / module).as_uri())});"
              f"console.log(JSON.stringify({expression}));")
    return json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True,
                                     check=True).stdout)


@pytest.fixture
def client(tmp_path):
    base = tmp_path / "o.db"
    _preparer(ouvrir(base)).close()
    return TestClient(creer_app(base, auteur="Kothor"))


def test_creer_une_propriete_par_l_api(client):
    r = client.post("/api/propriete/creer", json={"nom": "Superficie", "nature": "nombre"})
    assert r.status_code == 200 and r.json() == {"code": "Superficie"}
    assert client.get("/api/valeur", params={"code": "Superficie"}).json()["type"] == "nombre"
    assert client.post("/api/propriete/creer", json={"nom": "Superficie", "nature": "texte"}).status_code >= 400


def test_un_modele_propose_toutes_les_proprietes_et_dit_ou_elles_sont_declarees(client):
    client.post("/api/propriete/creer", json={"nom": "Superficie", "nature": "nombre"})
    lieu = {p["lien"]: p for p in client.get("/api/modeles/Lieu").json()["liens"]}
    assert lieu["champ:Superficie"]["declaree"] is None and lieu["champ:Superficie"]["valeur"] == "nombre"
    r = client.post("/api/modeles/Lieu/enregistrer", json={"regles": {"champ:Superficie": "facultatif"}})
    assert r.status_code == 200, r.text
    lieu = {p["lien"]: p for p in client.get("/api/modeles/Lieu").json()["liens"]}
    assert lieu["champ:Superficie"]["declaree"] == "ici"


def test_couleur_et_affichage_d_une_propriete_declaree():
    cas = [{"regle": "facultatif", "maximum": None, "declaree": "ici"},
           {"regle": "facultatif", "maximum": None, "declaree": "Entité"},
           {"regle": "facultatif", "maximum": None, "declaree": None}]
    assert _js("modeles.js", f"{json.dumps(cas)}.map((p) => m.provenance(p, true))") == ["propre", "heritee", "neutre"]
    famille = {"regle": "obligatoire", "verrouillee": "Événement", "propre": None}
    assert _js("modeles.js", f"[m.provenance({json.dumps(famille)}, true), m.provenance({json.dumps(famille)}, false)]") \
        == ["famille", "famille"]
    p = {"regle": "facultatif", "fiches": 0, "defauts": 0, "lien": "champ:Superficie", "declaree": "ici"}
    assert _js("modeles.js", f"[m.montree({json.dumps(p)}), m.montree({{...{json.dumps(p)}, declaree: null}})]") \
        == [True, False]


def test_couleur_juste_avant_d_enregistrer():
    """Ajoutée dans Facultatives, une propriété est verte tout de suite, pas seulement après « Enregistrer »."""
    m = {"parent": "Entité", "encart": {"lignes": []}, "liens": [
        {"lien": "champ:Superficie", "nature": "champ", "regle": "facultatif", "maximum": None, "declaree": None,
         "propre": None, "heritee": "facultatif", "fiches": 0}]}
    attente = {"regles": {"champ:Superficie": "facultatif"}}
    assert _js("modeles.js", f"(() => {{ const v = m.appliquerAttente({json.dumps(m)}, {json.dumps(attente)}); "
                             "return [v.liens[0].declaree, m.provenance(v.liens[0], true)]; })()") == ["ici", "propre"]


def test_bouton_nouvelle_propriete_et_creation_depuis_le_modele():
    assert _js("types.js", "[m.BOUTON_NOUVEAU.valeurs, m.modeDe('nouvelle-propriete')]") == \
        [["+ Nouvelle propriété", "nouvelle-propriete"], "valeurs"]
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    assert '<NouvelObjet quoi="propriete" />' in app
    nouvel = (SRC / "NouvelObjet.svelte").read_text(encoding="utf-8")
    assert "api.creerPropriete({ nom, nature })" in nouvel
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "+ Créer la propriété « {nouvelleProposee} »" in modele


def test_retirer_une_propriete_declaree_ici(client):
    """× sur une propriété déclarée sur le modèle (Kothor, 17/12) : « Enregistrer » la retire du modèle ; elle
    reste dans la liste des propriétés. Refusé si une fiche y a une valeur."""
    client.post("/api/propriete/creer", json={"nom": "Superficie", "nature": "nombre"})
    client.post("/api/modeles/Lieu/enregistrer", json={"regles": {"champ:Superficie": "obligatoire"}})
    r = client.post("/api/modeles/Lieu/enregistrer", json={"retirer": ["champ:Superficie"]})
    assert r.status_code == 200, r.text
    p = next(x for x in r.json()["liens"] if x["lien"] == "champ:Superficie")
    assert p["declaree"] is None and p["regle"] == "facultatif"
    assert client.get("/api/valeur", params={"code": "Superficie"}).json()["modeles"] == []
    client.post("/api/modeles/Faction/enregistrer", json={"regles": {"champ:Superficie": "facultatif"}})
    f = client.post("/api/objets", json={"type": "Faction", "nom": "Faction mesurée", "champs": {"Superficie": "12"}})
    assert f.status_code == 200, f.text
    r = client.post("/api/modeles/Faction/enregistrer", json={"retirer": ["champ:Superficie"]})
    assert r.status_code >= 400 and "1 fiche a une valeur" in r.text


def test_retrait_en_attente_a_l_ecran():
    p = {"lien": "champ:Superficie", "nature": "champ", "regle": "facultatif", "maximum": None, "declaree": "ici",
         "propre": None, "fiches": 0}
    m = {"parent": "Entité", "encart": {"lignes": []}, "liens": [p]}
    js = (f"(() => {{ const a = m.noterRetrait(m.attenteVide(), {json.dumps(p)}); "
          f"const v = m.appliquerAttente({json.dumps(m)}, a); "
          "return [m.montree(v.liens[0]), m.corpsEnregistrement(a).retirer, m.resumeAttente(a), m.nombreEnAttente(a)]; })()")
    assert _js("modeles.js", js) == [False, ["champ:Superficie"], ["1 propriété retirée"], 1]
    # juste ajoutée, pas encore enregistrée : le × annule l'ajout, rien à retirer
    js = ("(() => { let a = m.attenteVide(); a.regles['champ:Superficie'] = 'facultatif'; "
          f"const v = m.appliquerAttente({json.dumps({**m, 'liens': [{**p, 'declaree': None}]})}, a); "
          "a = m.noterRetrait(a, v.liens[0]); return [a.regles, a.retraits]; })()")
    assert _js("modeles.js", js) == [{}, []]


def test_origine_reglee_ici_dit_seulement_declaree_ici():
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert 'if (p.propre) return "déclarée ici";' in page and "le parent dit" not in page


def test_plus_de_bouton_revenir_a_la_regle_du_parent_sur_une_ligne():
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "Revenir à la règle de" not in page


def test_plus_de_bouton_annuler_le_changement_sur_une_ligne():
    # Kothor 17/12 : le ↶ d'une ligne laissait la propriété ajoutée hors de la recherche ; « Annuler » en bas suffit
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "Annuler ce changement (garder la règle enregistrée)" not in page
