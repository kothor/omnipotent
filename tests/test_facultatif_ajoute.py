"""Un modèle lié ajouté en facultatif sans « au plus » n'apprend rien (Kothor, 17/12) : il n'est pas enregistré
(PR 159) et ne reste pas à l'écran : il disparaît à l'ajout suivant, à « Enregistrer » ou « Annuler »."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).parent.parent / "interface" / "src"


def _js(corps: str):
    if not shutil.which("node"):
        pytest.skip("node absent")
    script = f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});" + corps
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    return json.loads(sortie.stdout)


def test_seules_les_lignes_qui_apprennent_quelque_chose_restent():
    liens = [
        {"lien": "a", "regle": "facultatif", "maximum_propre": None},              # rien : part
        {"lien": "b", "regle": "facultatif", "maximum_propre": 2},                 # un « au plus » : reste
        {"lien": "c", "regle": "facultatif", "maximum_propre": None, "enAttente": True},  # déplacée ici : reste
        {"lien": "d", "regle": "obligatoire", "maximum_propre": None},             # obligatoire : reste
    ]
    r = _js(f"console.log(JSON.stringify(m.garderAjoutees({json.dumps(liens)}, ['a', 'b', 'c', 'd', 'e'])));")
    assert r == ["b", "c", "d", "e"]


def test_l_ecran_le_dit_et_l_applique():
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "rien à enregistrer sans « Au plus »" in page
    assert page.count("garderAjoutees(") >= 3  # ajout suivant, ouverture d'une recherche, Enregistrer
