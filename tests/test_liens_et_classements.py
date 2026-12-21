"""Mode Modifier : une seule zone « Liens et classements » (demande de Kothor, 13/12).

- les classements (termes d'axes) et les liens vers d'autres fiches sont dans la même zone, avec une seule
  recherche qui propose termes et fiches ; la page d'un terme (le concept « Altération » du champ
  « Altération ») classe la fiche au lieu de la lier ;
- le type de lien est déduit quand un type l'emporte nettement, et demandé seulement s'il y a vraiment
  plusieurs types possibles ;
- un lien qui arrive d'une autre fiche (ajouté depuis Nestor Makhno vers l'Ukraine, rangé Ukraine → Makhno)
  se retire aussi depuis cette fiche, plus seulement depuis l'autre."""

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
def base(tmp_path_factory):
    chemin = tmp_path_factory.mktemp("liens-classements") / "test.db"
    importer(ouvrir(chemin), Export(ICI / "echantillon"))
    return chemin


@pytest.fixture(scope="module")
def client(base):
    return TestClient(creer_app(base, auteur="Kothor"))


def _id(client, q, type_=None):
    return client.get("/api/chercher", params={"q": q, "type": type_ or ""}).json()[0]["id"]


def test_recherche_des_termes_tous_axes(client):
    r = client.get("/api/termes", params={"q": "rev"}).json()
    assert r, "aucun terme trouvé"
    assert all({"ref", "axe", "axe_code", "terme"} <= set(t) for t in r)
    # accents ignorés ; ceux qui commencent par le texte d'abord
    assert r[0]["terme"].lower().startswith("rév")
    assert all(t["ref"] == f"{t['axe_code']}:{t['terme']}" for t in r)
    # un axe précis
    assert client.get("/api/termes", params={"q": "rev", "axe": "univers"}).json() == []
    assert client.get("/api/termes", params={"q": "rev", "axe": "sorte"}).json() == r


def test_la_page_d_un_terme_le_dit_dans_la_recherche(base, client):
    concept = client.post("/api/objets", json={"type": "Concept", "nom": "Révolte ou mutinerie"}).json()["id"]
    cx = ouvrir(base)
    cx.execute("UPDATE terme SET objet_id=? WHERE libelle='Révolte ou mutinerie'", (concept,))
    cx.commit()
    r = next(x for x in client.get("/api/chercher", params={"q": "Révolte ou mutinerie"}).json() if x["id"] == concept)
    assert r["classement"] == "sorte:Révolte ou mutinerie" and r["axe"] == "Sorte"


def test_un_lien_entrant_se_retire_depuis_la_fiche_cible(client):
    """Le lien Histoire:Personnages part de l'événement vers le personnage : on le retire depuis le personnage."""
    perso = _id(client, "Talike Panipo")
    evt = client.post("/api/objets", json={"type": "Événement", "nom": "Événement entrant"}).json()["id"]
    # ajouté depuis le personnage, dans l'autre sens : rangé événement → personnage
    assert client.post(f"/api/objets/{perso}/enregistrer", json={
        "lier": [{"relation": "~Histoire:Personnages", "cible": evt}]}).status_code == 200
    fiche = client.get(f"/api/objets/{perso}").json()
    g = next(g for g in fiche["relations_entrantes"].values() if g["type_relation"] == "Histoire:Personnages")
    assert evt in [o["id"] for o in g["objets"]]  # affiché parmi les liens qui arrivent sur la fiche
    r = client.post(f"/api/objets/{perso}/enregistrer",
                    json={"delier": [{"relation": "~Histoire:Personnages", "cible": evt}]})
    assert r.status_code == 200, r.text
    apres = client.get(f"/api/objets/{evt}").json()["relations"]
    assert not any(perso in [o["id"] for o in g["objets"]] for g in apres.values()
                   if g["type_relation"] == "Histoire:Personnages")


def _node(script: str):
    return json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True,
                                     text=True, check=True).stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_type_de_lien_deduit_quand_un_type_l_emporte():
    types = [
        {"code": "Personnages:Culture", "cibles": [{"type": "Culture", "n": 95}]},
        {"code": "Personnages:Parallèles", "cibles": [{"type": "Culture", "n": 2}, {"type": "Personnage", "n": 9}]},
        {"code": "Personnages:Naissance", "cibles": [{"type": "Événement", "n": 30}]},
        {"code": "~Histoire:Personnages", "cibles": [{"type": "Événement", "n": 100}]},
    ]
    script = (f"const l = await import({json.dumps((SRC / 'liens.js').as_uri())});"
              f"const T = {json.dumps(types, ensure_ascii=False)};"
              "const c = l.nouveauLien(T, '', {id: 'x', nom: 'Ukrainiens', racine: 'Culture'});"
              "const e = l.nouveauLien(T, '', {id: 'y', nom: 'Naissance de Makhno', racine: 'Événement'});"
              "console.log(JSON.stringify({c: [c.relation, c.aChoisir, c.possibles.length],"
              " e: [e.relation, e.aChoisir]}));")
    r = _node(script)
    # 95 sur 97 : « Culture » choisi, l'autre reste proposé dans la liste (modifiable)
    assert r["c"] == ["Personnages:Culture", False, 2]
    assert r["e"] == ["", True]  # 100 contre 30 : vraiment deux types possibles, on demande


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_termes_et_fiches_dans_la_meme_recherche():
    termes = [{"ref": "champ:Altération", "axe": "Champ", "axe_code": "champ", "terme": "Altération"}]
    fiches = [{"id": "a1", "nom": "Altération", "type": "Concept", "classement": "champ:Altération", "axe": "Champ"},
              {"id": "u1", "nom": "Ukraine", "type": "Faction"},
              {"id": "v1", "nom": "Volonté", "type": "Concept", "classement": "champ:Volonté", "axe": "Champ"}]
    script = (f"const l = await import({json.dumps((SRC / 'liens.js').as_uri())});"
              f"console.log(JSON.stringify(l.fusionnerResultats({json.dumps(termes)}, {json.dumps(fiches)})));")
    r = _node(script)
    assert [(x["cle"], x["nom"]) for x in r] == [
        ("terme:champ:Altération", "Altération"),  # le terme, une seule fois (sa page n'est pas répétée)
        ("u1", "Ukraine"),
        ("terme:champ:Volonté", "Volonté"),  # page d'un terme trouvée par la recherche : devient le terme
    ]
    assert r[0]["quoi"] == "tag" and r[2]["terme"] == "Volonté" and r[2]["axe_code"] == "champ"


def test_une_seule_zone_dans_la_fiche():
    fiche = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert fiche.count('"Autres liens" : "Autres liens et tags"}</h2>') == 1
    assert "<h2>Classements</h2>" not in fiche and "<h2>Relations entrantes</h2>" not in fiche
    assert "<h2>Relations</h2>" not in fiche
    assert "<button onclick={classer}>Classer</button>" not in fiche  # plus de seconde zone d'ajout
    # classements présentés comme les liens (« Axe : terme, terme »), en lecture comme en mode Modifier
    zone = fiche[fiche.index('"Autres liens" : "Autres liens et tags"}</h2>'):]
    assert zone.index('<li class="classement">') < zone.index("{#each sortantesPage")
    assert '<dl class="champs">' not in zone[:zone.index("{#each sortantesPage")]
    # les liens entrants sont retirables en mode Modifier (« ~code »)
    assert "{@render liens(g, edition, INVERSE)}" in fiche
    assert "const relation = sens + g.type_relation;" in fiche
    # une seule recherche : termes et fiches
    assert "onchoisir={choisir}" in fiche and "termes={" in fiche
    recherche = (SRC / "Recherche.svelte").read_text(encoding="utf-8")
    assert "api.chercherTermes" in recherche and "fusionnerResultats" in recherche
