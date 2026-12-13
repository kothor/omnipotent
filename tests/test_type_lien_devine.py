"""Mode Modifier : le type de lien se déduit de la fiche visée, pas seulement de son type (demande de Kothor).

Une « Naissance de … » (sorte Naissance) se lie forcément en « Naissance », une « Mort de … » en « Mort » :
on regarde ce que font déjà les fiches du même type vers des fiches de même sous-type, même sorte, et qui
portent (ou non) leur nom ; on ne demande que s'il reste vraiment plusieurs types possibles."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    base = tmp_path_factory.mktemp("type-lien-devine") / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    return TestClient(creer_app(base, auteur="Kothor"))


def _id(client, q):
    return client.get("/api/chercher", params={"q": q}).json()[0]["id"]


def _evenement(client, nom, sorte=None, type_="Événement ponctuel"):
    e = client.post("/api/objets", json={"type": type_, "nom": nom}).json()["id"]
    if sorte:
        assert client.post(f"/api/objets/{e}/enregistrer", json={"classer": [f"sorte:{sorte}"]}).status_code == 200
    return e


def _devine(client, fiche, cible):
    r = client.get(f"/api/objets/{fiche}/type-lien", params={"cible": cible})
    assert r.status_code == 200, r.text
    return r.json()


def test_naissance_et_mort_deduites_de_la_sorte(client):
    perso = _id(client, "Talike Panipo")
    naissance = _devine(client, perso, _evenement(client, "Événement test A", "Naissance"))
    assert naissance["relation"] == "Personnages:Naissance" and naissance["selon"] == "sous-type et sorte"
    mort = _devine(client, perso, _evenement(client, "Événement test B", "Mort"))
    assert mort["relation"] == "Personnages:Mort"


def test_le_titre_compte(client):
    """« Naissance de Panipo » porte le nom de la fiche : niveau le plus précis."""
    perso = _id(client, "Talike Panipo")
    r = _devine(client, perso, _id(client, "Naissance de Panipo"))
    assert r["relation"] == "Personnages:Naissance" and r["selon"] == "sous-type, sorte et nom"


def test_vraiment_plusieurs_types_possibles(client):
    """Un événement sans sorte ni sous-type connu : naissance ou mort ? Le choix reste demandé."""
    perso = _id(client, "Talike Panipo")
    r = _devine(client, perso, _evenement(client, "Événement test C", type_="Événement"))
    assert r["relation"] == "" and r["selon"] == "type"
    codes = [p["code"] for p in r["possibles"]]
    assert {"Personnages:Naissance", "Personnages:Mort"} <= set(codes)


def test_paire_en_double_de_notion_ne_fait_pas_douter(client):
    """Dans Notion, la naissance liait aussi le personnage (Histoire:Personnages) : ce doublon ne compte pas."""
    perso = _id(client, "Talike Panipo")
    r = _devine(client, perso, _id(client, "Naissance de Panipo"))
    assert [p["code"] for p in r["possibles"]] == ["Personnages:Naissance"]


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_l_interface_suit_le_serveur():
    types = [{"code": "Personnages:Naissance", "libelle": "Naissance", "cibles": [{"type": "Événement", "n": 1}]},
             {"code": "Personnages:Mort", "libelle": "Mort", "cibles": [{"type": "Événement", "n": 1}]}]
    devine = {"relation": "Personnages:Naissance", "possibles": [{"code": "Personnages:Naissance", "n": 5}]}
    doute = {"relation": "", "possibles": [{"code": "Personnages:Naissance", "n": 5},
                                           {"code": "Personnages:Mort", "n": 4}]}
    script = (f"const l = await import({json.dumps((SRC / 'liens.js').as_uri())});"
              f"const T = {json.dumps(types)}; const c = {{id: 'e', nom: 'N', racine: 'Événement'}};"
              f"const a = l.lienDevine(T, c, {json.dumps(devine)});"
              f"const b = l.lienDevine(T, c, {json.dumps(doute)});"
              "const z = l.lienDevine(T, c, {relation: '', possibles: []});"
              "console.log(JSON.stringify({a: [a.relation, a.aChoisir], b: [b.relation, b.aChoisir,"
              " b.possibles.map((p) => p.libelle)], z: z.possibles.length}));")
    r = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True,
                                  text=True, check=True).stdout)
    assert r["a"] == ["Personnages:Naissance", False]
    assert r["b"] == ["", True, ["Naissance", "Mort"]]
    assert r["z"] == 2  # le serveur n'a rien vu : tous les types, comme avant
    fiche = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert "lienDevine(saisissables, cible, await api.typeLien(id, cible.id))" in fiche


def test_un_niveau_trop_maigre_ne_fait_pas_douter(client):
    """Kothor : « Naissance de Cao Kun » sur Nestor Makhno demandait encore le type. Parmi les naissances qui ne
    portent pas le nom de la fiche, trop peu d'exemples (9 contre 6) : ce niveau ne tranche pas, mais toutes
    les naissances ensemble, si (Naissance presque toujours). Le niveau plus large décide."""
    def perso(nom):
        return client.post("/api/objets", json={"type": "Personnage", "nom": nom}).json()["id"]

    def lier(fiche, relation, cible):
        r = client.post(f"/api/objets/{fiche}/enregistrer", json={"lier": [{"relation": relation, "cible": cible}]})
        assert r.status_code == 200, r.text

    for i in range(10):  # des naissances « à leur nom », liées en Naissance
        p = perso(f"Personne Wuxo{i}")
        lier(p, "Personnages:Naissance", _evenement(client, f"Naissance de Wuxo{i}", "Naissance"))
    autre = perso("Personne Zelda")  # deux naissances d'autres gens : une Naissance, une participation
    lier(autre, "Personnages:Naissance", _evenement(client, "Événement test D", "Naissance"))
    lier(autre, "~Histoire:Personnages", _evenement(client, "Événement test E", "Naissance"))
    r = _devine(client, _id(client, "Talike Panipo"), _evenement(client, "Événement test F", "Naissance"))
    assert r["relation"] == "Personnages:Naissance" and r["selon"] == "sous-type et sorte", r
