"""Ordre des lignes dans les blocs d'un modèle : on glisse une ligne sur une autre du même bloc pour changer sa
place (une ligne verrouillée par la famille aussi), l'ordre est gardé par modèle (``type.ordre``) et repris par
les sous-modèles tant qu'ils n'ont pas le leur."""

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
from omnipotent.edition.changements import historique
from tests.test_divergence import _preparer

SRC = Path(__file__).parent.parent / "interface" / "src"


@pytest.fixture
def cx():
    return _preparer(ouvrir(":memory:"))


def test_ordre_garde_herite_et_remis(cx):
    e = ed.Edition(cx, "Kothor")
    e.regler_ordre("Événement", ["champ:fin", "champ:début"])
    assert modeles.modele(cx, "Événement")["ordre"] == {"cles": ["champ:fin", "champ:début"], "propre": True,
                                                        "herite_de": None}
    sous = modeles.modele(cx, "Événement ponctuel")["ordre"]  # le sous-modèle prend celui du parent
    assert sous == {"cles": ["champ:fin", "champ:début"], "propre": False, "herite_de": "Événement"}
    e.regler_ordre("Événement ponctuel", ["champ:début"])
    assert modeles.modele(cx, "Événement ponctuel")["ordre"]["propre"] is True
    e.regler_ordre("Événement ponctuel", None)  # reprendre celui du parent
    assert modeles.modele(cx, "Événement ponctuel")["ordre"]["herite_de"] == "Événement"
    assert "ordre des propriétés" in historique(cx, "type:Événement")[0]["resume"]
    with pytest.raises(ed.ErreurEdition, match="deux fois"):
        e.regler_ordre("Événement", ["champ:début", "champ:début"])


def test_enregistrer_avec_ordre_par_l_api(tmp_path):
    base = tmp_path / "o.db"
    _preparer(ouvrir(base)).close()
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/modeles/Événement/enregistrer", json={"ordre": ["champ:fin", "champ:début"]})
    assert r.status_code == 200, r.text
    assert r.json()["ordre"]["cles"] == ["champ:fin", "champ:début"]
    r = client.post("/api/modeles/Événement/enregistrer", json={"regles": {}})  # ordre absent : inchangé
    assert client.get("/api/modeles/Événement").json()["ordre"]["cles"] == ["champ:fin", "champ:début"]


def test_ligne_glissee_dans_son_bloc_dans_l_ecran():
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "ranger(de, i)" in page and "reordonnerListe(lignes, de, vers, vue.ordre.cles)" in page  # une seule liste
    assert "vue.ordre.cles" in page


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_blocs_suivent_l_ordre_et_reordonner():
    script = (f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              "const L = (lien, regle, fiches, extra = {}) => ({ lien, regle, libelle: lien, fiches, defauts: 0, ...extra });"
              "const liens = [L('a', 'obligatoire', 9), L('verrou', 'obligatoire', 5, { verrouillee: 'Événement' }),"
              " L('c', 'obligatoire', 1), L('x', 'interdit', 3)];"
              "const g = m.blocs(liens, [], ['c', 'verrou']);"
              "const cles = m.reordonner(g, 'obligatoire', 2, 0, ['c', 'verrou', 'cachee']);"
              "let att = m.noterOrdre(m.attenteVide(), { cles: [], propre: false }, cles);"
              "console.log(JSON.stringify([g.obligatoire.map((p) => p.lien), cles, m.corpsEnregistrement(att).ordre,"
              " m.nombreEnAttente(att), m.resumeAttente(att), m.reordonner(g, 'obligatoire', 1, 1),"
              " m.noterOrdre(att, { cles, propre: true }, cles).ordre ?? null]));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(sortie.stdout) == [
        ["c", "verrou", "a"],                       # l'ordre choisi d'abord, puis l'ordre par défaut
        ["a", "c", "verrou", "x", "cachee"],        # « a » glissé en tête ; la clé non montrée est gardée
        ["a", "c", "verrou", "x", "cachee"], 1, ["l'ordre des lignes"], None, None]
