"""Dates, heures et nombres écrits partout pareil (Kothor, 21/12) : une heure s'écrit « 22h02 », un moment
« 20 déc. 2026 à 22h02 », un compte « 15 407 » (espace fine dès 1 000). Une seule fonction pour chacun, dans
``format.js`` ; les écrans ne mettent plus rien en forme eux-mêmes."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).parent.parent / "interface" / "src"
FORMAT_JS = SRC / "format.js"


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_une_seule_forme():
    iso = "2026-12-20T21:02:00Z"  # 22h02 à Paris
    script = (f"import({json.dumps(FORMAT_JS.as_uri())}).then((f) => console.log(JSON.stringify(["
              f"f.heure({json.dumps(iso)}), f.heureDe({json.dumps(iso)}), f.horodatage({json.dumps(iso)}),"
              "f.heure('2026-12-20T08:05:00Z'), f.nombre(15407), f.nombre(1988), f.nombre(29), f.nombre(null)])))")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True,
                            check=True, env={**os.environ, "TZ": "Europe/Paris"}).stdout
    assert json.loads(sortie) == ["22h02", "22h02", "20 déc. 2026 à 22h02", "9h05",
                                  "15\u202f407", "1\u202f988", "29", ""]


def test_les_ecrans_passent_par_format_js():
    for page in sorted(SRC.glob("*.svelte")):
        texte = page.read_text(encoding="utf-8")
        assert "toLocaleTimeString" not in texte, page.name
        assert 'toLocaleString("fr"' not in texte, page.name
        assert not re.search(r"\} h \$\{", texte), page.name  # plus de « 21 h 05 »
