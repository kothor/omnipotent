"""Liste déroulante Fiches / Modèles / Tags / Valeurs (Kothor, 16/12) : en mode « Tags », la barre de gauche
montre les axes et leurs tags (sauf univers) ; en mode « Valeurs », les valeurs (champs, une par code) avec leur
type. Chacun a sa page, en lecture pour l'instant."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"


def _cadre(c):
    e = ed.Edition(c, "Kothor")
    e.creer_terme("cadre", "Histoire", nouvel_axe="Cadre")
    e.creer_terme("cadre", "Récit")
    e.regler_tag("cadre:Histoire", {"cadre:Récit": "interdit"})
    e.regler_tags_modele("Événement", {"cadre:Histoire": "obligatoire"})
    e.modifier("Talike Panipo", classer=["cadre:Récit"])
    return c


@pytest.fixture
def client(tmp_path):
    base = tmp_path / "o.db"
    _cadre(_preparer(ouvrir(base))).close()
    return TestClient(creer_app(base, auteur="Kothor"))


def test_tags_en_arbre_sous_leur_axe_sans_univers(client):
    tags = client.get("/api/tags").json()
    axe = next(t for t in tags if t["id"] == "axe:cadre")
    assert axe["axe"] and axe["enfants"] == 2
    recit = next(t for t in tags if t["libelle"] == "Récit")
    assert recit["parent"] == "axe:cadre" and recit["profondeur"] == 1 and recit["fiches"] == 1
    assert tags.index(axe) < tags.index(recit)
    assert not any(t["id"].startswith(("axe:univers", "terme:univers")) for t in tags)


def test_page_d_un_tag_regles_dans_les_deux_sens_et_modeles(client):
    histoire = client.get("/api/tag", params={"id": "terme:cadre:Histoire"}).json()
    assert histoire["chemin"] == [{"id": "axe:cadre", "libelle": "Cadre"}] and histoire["fiches"] > 0  # Événement
    axe = client.get("/api/tag", params={"id": "axe:cadre"}).json()  # un axe : un tag parent, avec ses tags dessous
    assert axe["axe"] and [x["libelle"] for x in axe["sous_tags"]] == ["Histoire", "Récit"] and axe["fiches"] == 1
    assert histoire["regles"] == [{"id": "terme:cadre:Récit", "libelle": "Récit", "regle": "interdit", "pose_ici": True}]
    assert histoire["modeles"] == [{"type": "Événement", "libelle": "Événement", "regle": "obligatoire", "impose": None}]
    recit = client.get("/api/tag", params={"id": "terme:cadre:Récit"}).json()  # l'interdit vaut dans l'autre sens
    assert recit["regles"][0]["libelle"] == "Histoire" and recit["regles"][0]["regle"] == "interdit"
    assert recit["fiches"] == 1
    assert client.get("/api/tag", params={"id": "terme:univers:Univers réels"}).status_code == 404


def test_valeurs_une_par_code_et_leur_page(client):
    valeurs = client.get("/api/valeurs").json()
    debut = next(v for v in valeurs if v["code"] == "début")
    assert debut["type"] == "date" and debut["modeles"] >= 1
    page = client.get("/api/valeur", params={"code": "début"}).json()
    evenement = next(m for m in page["modeles"] if m["type"] == "Événement")
    assert evenement["regle"] == "obligatoire" and evenement["verrouillee"] == "Événement"
    assert page["fiches"] >= evenement["fiches_qui_ont"] > 0
    assert client.get("/api/valeur", params={"code": "inconnue"}).status_code == 404


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_modes_tags_et_valeurs_suivent_l_adresse():
    script = (f"const m = await import({json.dumps((SRC / 'types.js').as_uri())});"
              "const b = (page, vers) => m.basculerMode({ page, param: '' }, null, vers);"
              "console.log(JSON.stringify([m.modeDe('tag'), m.modeDe('tags'), m.modeDe('valeur'), m.modeDe('valeurs'),"
              " b('type', 'tags'), b('modele', 'valeurs'), b('tag', 'fiches'), b('valeur', 'modeles'), b('tags', 'tags')]));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(sortie.stdout) == ["tags", "tags", "valeurs", "valeurs", ["tags", ""], ["valeurs", ""],
                                         ["", ""], ["modeles", ""], None]


def test_la_barre_change_selon_le_type_d_objet():
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    choix = (SRC / "ChoixObjet.svelte").read_text(encoding="utf-8")
    assert '["tags", "Tags"]' in choix and '["valeurs", "Valeurs"]' in choix
    nav = app[app.index("<nav>"):app.index("</nav>")]
    assert "<BarreTags" in nav and "<BarreValeurs" in nav
    assert "<Tag id={route.param}" in app and "<Valeur code={route.param}" in app
    tag = (SRC / "Tag.svelte").read_text(encoding="utf-8")  # un seul jeu de blocs : tags et modèles ensemble
    assert tag.count("<BlocsRegles") == 1 and 'nature: "tag"' in tag and 'nature: "modèle"' in tag
