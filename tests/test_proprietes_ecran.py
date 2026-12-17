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
