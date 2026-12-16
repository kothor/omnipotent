"""Éléments spéciaux (Univers, Calendrier, Ligne temporelle, Source) : ils servent
à décrire le monde sans en être des fiches. La barre de gauche et l'écran « Modèles » les montrent à part, sous
les modèles ordinaires, dans le même ordre ; les modèles ordinaires sont rangés aux deux endroits par nom
affiché (« Histoire » à la lettre H, pas à « Événement »). « Type » (la fiche de chaque modèle) est caché partout."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import CONFIG, importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def test_ordre_des_elements_speciaux_dans_la_configuration():
    assert CONFIG["types_speciaux"] == ["Calendrier", "Ligne temporelle", "Source"]
    assert CONFIG["types_caches"] == ["Type"]


def test_lister_types_marque_les_racines_speciales(cx):
    types = {t["code"]: t for t in ed.lister_types(cx)}
    assert types["Source"]["special"] == 2 and types["Type"]["cache"] and not types["Source"]["cache"]
    assert types["Ligne temporelle"]["special"] == 1
    assert types["Personnage"]["special"] is None and types["Événement"]["special"] is None
    sous_source = [t for t in types.values() if t["parent"] == "Source"]
    assert sous_source and all(t["special"] is None for t in sous_source)  # un sous-modèle suit sa racine


def test_api_types_donne_special(cx, tmp_path):
    base = tmp_path / "base.sqlite"
    ouvrir(base).close()
    c = ouvrir(base)
    importer(c, Export(ICI / "echantillon"))
    c.commit()
    c.close()
    r = TestClient(creer_app(base)).get("/api/types").json()
    assert {t["code"]: t["special"] for t in r}["Source"] == 2


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_racines_separees_et_dans_le_meme_ordre():
    types = [
        {"code": "Type", "libelle": "Type", "parent": None, "special": None, "cache": True},
        {"code": "Événement", "libelle": "Histoire", "parent": None, "special": None},
        {"code": "Source", "libelle": "Source", "parent": None, "special": 2},
        {"code": "Faction", "libelle": "Faction", "parent": None, "special": None},
        {"code": "Calendrier", "libelle": "Calendrier", "parent": None, "special": 0},
        {"code": "Personnage", "libelle": "Personnage", "parent": None, "special": None},
        {"code": "Page web", "libelle": "Page web", "parent": "Source", "special": None},
    ]
    script = (f"const m = await import({json.dumps((SRC / 'types.js').as_uri())});"
              f"const r = m.racines({json.dumps(types)});"
              "console.log(JSON.stringify([r.ordinaires.map(t => t.libelle), r.speciaux.map(t => t.code),"
              f" m.enfantsParParent({json.dumps(types)})['Source'].map(t => t.code)]));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    ordinaires, speciaux, sous = json.loads(sortie.stdout)
    assert ordinaires == ["Faction", "Histoire", "Personnage"]  # par nom affiché
    assert speciaux == ["Calendrier", "Source"]  # Type caché
    assert sous == ["Page web"]


def test_barre_de_gauche_et_modeles_utilisent_le_meme_rangement():
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    # plus d'écran « Modèles » à part : la barre de gauche, en mode « Modèles », en tient lieu (Kothor, 15/12)
    assert not (SRC / "Modeles.svelte").exists()
    assert 'from "./types.js"' in app and "racines(types)" in app and "Éléments spéciaux" in app
    # à gauche : les univers ouvrent les éléments spéciaux, avant Calendrier, Ligne temporelle, Source
    assert app.index("Éléments spéciaux") < app.index('ouverts["*univers"]') < app.index("arbre.speciaux as t")
    assert "arbre.ordinaires as t" in app
    assert 'code !== "Type"' not in app  # plus rien de codé en dur : « types_caches »
