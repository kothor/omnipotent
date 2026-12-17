"""Colonne « Origine » de l'écran d'un modèle : ce qui vient d'un parent se dit pareil, « hérité de X », un seul mot sans accord ;
plus de « famille X » ni de « 🔒 imposé par X » (Kothor, 17/12 : trois façons de dire la même chose ;
puis « un seul mot, sinon ça crée de la confusion. hérité »)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).parent.parent / "interface" / "src"


def _origines(m: dict, lignes: list[dict]) -> list[str]:
    if not shutil.which("node"):
        pytest.skip("node absent")
    script = (f"const x = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              f"const m = {json.dumps(m)};"
              f"console.log(JSON.stringify({json.dumps(lignes)}.map((p) => x.origineLigne(p, m))));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    return json.loads(sortie.stdout)


DATE = {"lien": "champ:début", "nature": "champ", "regle": "obligatoire", "verrouillee": "Événement",
        "propre": None, "herite_de": "Événement"}
IMPOSEE = {"lien": "Histoire:Géographie", "regle": "obligatoire", "imposee": "obligatoire",
           "heritee_de": "Événement", "propre": None, "maximum": None}
HERITEE = {"lien": "Histoire:Personnages", "regle": "obligatoire", "propre": None, "herite_de": "Événement",
           "maximum": None}
CHAMP = {"lien": "champ:en cours", "nature": "champ", "regle": "obligatoire", "propre": None,
         "herite_de": "Événement"}


def test_sur_un_sous_modele_tout_se_dit_herite_de():
    m = {"parent": "Événement", "ascendance": ["Naissance", "Événement"]}
    assert _origines(m, [DATE, IMPOSEE, HERITEE, CHAMP]) == [
        "hérité de Événement"] * 4


def test_sur_la_racine_rien():
    m = {"parent": None, "ascendance": ["Événement"]}
    assert _origines(m, [DATE, {**HERITEE, "herite_de": None, "propre": "obligatoire"}]) == ["", ""]
