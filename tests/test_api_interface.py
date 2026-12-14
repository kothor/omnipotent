"""L'objet ``api`` de l'interface (interface/src/api.js) : deux fonctions du même nom, la seconde écrase la
première sans aucune erreur. C'est arrivé avec ``tableau`` (PR #95) : toutes les listes affichaient
« 0 fiches » et « jeu de données introuvable »."""

import re
from collections import Counter
from pathlib import Path

API = Path(__file__).resolve().parent.parent / "interface" / "src" / "api.js"


def _cles_api() -> list[str]:
    texte = API.read_text(encoding="utf-8")
    corps = texte[texte.index("export const api = {"):]
    corps = corps[: corps.index("\n};")]
    return re.findall(r"^  (\w+)\s*:", corps, re.MULTILINE)


def test_api_sans_fonction_en_double():
    cles = _cles_api()
    assert len(cles) > 20
    doubles = sorted(c for c, n in Counter(cles).items() if n > 1)
    assert not doubles, f"fonctions en double dans api.js (la seconde écrase la première) : {doubles}"


def test_liste_et_jeu_de_donnees_ont_chacun_leur_fonction():
    texte = API.read_text(encoding="utf-8")
    assert re.search(r'^  tableau: \(d\) => appel\("POST", "/api/tableau", d\)', texte, re.MULTILINE)
    assert re.search(r'^  jeuDeDonnees: .*"/api/tableaux/|^  jeuDeDonnees: .*`/api/tableaux/', texte, re.MULTILINE)
