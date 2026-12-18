"""Page Modèle : « + Ajouter ou créer un tag… » crée un tag qui n'existe pas encore, rangé sous le tag choisi, et le
pose sur le modèle, le tout à « Enregistrer » (Kothor, 18/12)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import tags
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer
from tests.test_liste_objets import _cadre

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"


@pytest.fixture
def base(tmp_path):
    b = tmp_path / "o.db"
    _cadre(_preparer(ouvrir(b))).close()
    return b


def _terme(base, libelle):
    return ouvrir(base).execute("SELECT id, axe_id, parent_id FROM terme WHERE libelle = ?", (libelle,)).fetchone()


def test_tag_nouveau_cree_sous_une_racine_et_pose_sur_le_modele(base):
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/modeles/Faction/enregistrer", json={
        "tags": {"nouveau:Clandestine": "obligatoire"}, "nouveaux_tags": [{"nom": "Clandestine", "sous": "axe:cadre"}]})
    assert r.status_code == 200, r.text
    assert [t["libelle"] for t in r.json()["tags"]] == ["Clandestine"]
    tid, axe, parent = _terme(base, "Clandestine")
    assert axe == "axe:cadre" and parent is None
    assert tid in tags.obligatoires(ouvrir(base), "type:Faction")


def test_tag_nouveau_sous_un_autre_tag(base):
    recit = tags.tag_id(ouvrir(base), "cadre:Récit")
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/modeles/Faction/enregistrer", json={
        "tags": {"nouveau:Récit secret": "obligatoire"}, "nouveaux_tags": [{"nom": "Récit secret", "sous": recit}]})
    assert r.status_code == 200, r.text
    _, axe, parent = _terme(base, "Récit secret")
    assert (axe, parent) == ("axe:cadre", recit)


def test_sans_parent_refuse_et_rien_n_est_cree(base):
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/modeles/Faction/enregistrer", json={
        "tags": {"nouveau:Clandestine": "obligatoire"}, "nouveaux_tags": [{"nom": "Clandestine", "sous": ""}]})
    assert r.status_code == 400 and "sous quel tag" in r.text
    assert _terme(base, "Clandestine") is None


def test_echec_ailleurs_rien_n_est_garde(base):
    # le tag est créé puis la suite échoue (règle refusée) : le tag créé n'est pas gardé non plus
    recit = tags.tag_id(ouvrir(base), "cadre:Récit")
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/modeles/Faction/enregistrer", json={
        "tags": {"nouveau:Clandestine": "obligatoire", recit: "interdit"},
        "nouveaux_tags": [{"nom": "Clandestine", "sous": "axe:cadre"}]})
    assert r.status_code == 400 and "seulement obligatoire" in r.text
    assert _terme(base, "Clandestine") is None
    assert tags.du_modele(ouvrir(base), "type:Faction") == {}


def _node(script):
    debut = f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
    sortie = subprocess.run(["node", "--input-type=module", "-e", debut + script], capture_output=True, text=True,
                            check=True)
    return json.loads(sortie.stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_en_attente_puis_envoye_ou_oublie():
    assert _node(
        "let a = m.noterNouveauTag(m.attenteVide(), 'Clandestine', 'axe:cadre');"
        "const corps = m.corpsEnregistrement(a);"
        "const retire = m.noterTag(a, [], 'nouveau:Clandestine', null);"
        "console.log(JSON.stringify([corps.tags, corps.nouveaux_tags, m.corpsEnregistrement(retire).nouveaux_tags ?? null,"
        " retire.tags]));") == [
        {"nouveau:Clandestine": "obligatoire"}, [{"nom": "Clandestine", "sous": "axe:cadre"}], None, {}]


def test_interface():
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    recherche = (SRC / "Recherche.svelte").read_text(encoding="utf-8")
    # le nom tapé qui n'existe pas (majuscules et accents ignorés) devient « + Créer le tag « … » », Entrée compris
    assert "+ Créer le tag « ${nom} »" in modele and 'sensitivity: "base"' in modele
    assert "onvalider={validerTag}" in modele and "if (onvalider(texte.trim()) === true) texte = \"\";" in recherche
    # on choisit sous quel tag le ranger (un tag racine ne se pose pas sur un modèle), puis il attend « Enregistrer »
    assert '<p class="creer-tag">' in modele and "disabled={!aCreer.sous}" in modele
    assert "nouveau tag, créé à l'enregistrement" in modele
