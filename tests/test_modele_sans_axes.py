"""Page Modèle : les anciennes lignes « classement » par axe (sans règle) ne sont plus montrées, leurs termes sont
des tags (Kothor, 16/12). Restent Univers et un axe qui a une règle (obligatoire, posé ici)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_ancien_axe():
    lignes = [
        {"nature": "classement", "code": "sorte", "regle": "facultatif", "propre": False},
        {"nature": "classement", "code": "univers", "regle": "facultatif", "propre": False},
        {"nature": "classement", "code": "champ", "regle": "obligatoire", "propre": True},
        {"nature": "classement", "code": "champ", "regle": "facultatif", "propre": True},
        {"nature": "lien", "code": "Factions:Géographie", "regle": "facultatif", "propre": False},
        {"nature": "champ", "code": "début", "regle": "facultatif", "propre": False},
    ]
    script = (f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              f"console.log(JSON.stringify({json.dumps(lignes)}.map(m.ancienAxe)));")
    r = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True,
                                  text=True, check=True).stdout)
    assert r == [True, False, False, False, False, False]


def test_blocs_et_ajout_sans_anciens_axes():
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "vue.liens.filter((p) => !ancienAxe(p))" in modele
    assert "blocs(proprietes," in modele and "aAjouter(proprietes," in modele
