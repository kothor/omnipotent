"""Page d'un modèle (Kothor, 17/12) : une facultative sans « au plus » ne porte aucune information, donc rien à
hériter : ni « hérité de… », ni couleur d'origine (pastille neutre). Une facultative avec un « au plus » dit d'où
vient cette limite."""

import json
import subprocess
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"


def _provenance(cas):
    script = (f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              f"console.log(JSON.stringify({json.dumps(cas)}.map(([p, a]) => m.provenance(p, a))));")
    return json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True,
                                     check=True).stdout)


def test_une_facultative_sans_plafond_ne_vient_de_nulle_part():
    cas = [
        [{"regle": "facultatif", "maximum": None, "herite_de": "Faction"}, True],     # rien à hériter
        [{"regle": "facultatif", "maximum": None, "propre": "facultatif"}, True],     # réglée ici : rien non plus
        [{"regle": "facultatif", "maximum": None}, False],                             # même sur une racine
        [{"regle": "facultatif", "maximum": 1, "maximum_de": "Faction"}, True],        # l'« au plus » est hérité
        [{"regle": "facultatif", "maximum": 1, "maximum_propre": 1}, True],            # l'« au plus » est d'ici
        [{"regle": "obligatoire", "propre": None, "herite_de": "Faction"}, True],
        [{"regle": "interdit", "propre": "interdit"}, True],
        [{"regle": "obligatoire", "propre": "obligatoire"}, False],                   # racine : réglée ici
        [{"regle": "obligatoire", "propre": None, "verrouillee": "Événement"}, True],  # imposée par la famille
    ]
    assert _provenance(cas) == ["neutre", "neutre", "neutre", "heritee", "propre", "heritee", "propre", "propre",
                                "famille"]


def test_la_page_suit_la_provenance():
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert '<div class={"ligne-propriete " + provenance(p, !!m.parent)}' in page
    assert 'if (d === "neutre") return "";' in page
    css = (SRC / "style.css").read_text(encoding="utf-8")
    assert ".ligne-propriete.neutre .nom-propriete {" in css
