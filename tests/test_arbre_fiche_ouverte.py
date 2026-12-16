"""Fiche ouverte : la barre de gauche déplie l'arbre des modèles jusqu'au modèle de la fiche et le surligne
(« Annexion d'Awadh » ouvre « Histoire » et surligne « Conquête ou occupation »). L'arbre se déplie à toute
profondeur (Faction › Organisation spécifique › Parti)."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"
TYPES = [
    {"code": "Événement", "libelle": "Histoire", "parent": None},
    {"code": "Conquête ou occupation", "parent": "Événement"},
    {"code": "Faction", "parent": None},
    {"code": "Organisation spécifique", "parent": "Faction"},
    {"code": "Parti", "parent": "Organisation spécifique"},
    {"code": "Boucle", "parent": "Boucle"},  # donnée abîmée : pas de boucle sans fin
]


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_chemin_du_modele_de_la_racine_jusqu_a_lui():
    script = (f"const m = await import({json.dumps((SRC / 'types.js').as_uri())});"
              f"const t = {json.dumps(TYPES)};"
              "console.log(JSON.stringify(['Conquête ou occupation', 'Parti', 'Faction', 'Inconnu', 'Boucle']"
              ".map((c) => m.cheminModele(t, c))));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(sortie.stdout) == [
        ["Événement", "Conquête ou occupation"],
        ["Faction", "Organisation spécifique", "Parti"],
        ["Faction"],
        [],
        ["Boucle"],
    ]


def test_la_fiche_dit_son_modele_a_la_barre_de_gauche():
    route = (SRC / "route.svelte.js").read_text(encoding="utf-8")
    fiche = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert "export const ficheOuverte = $state(" in route
    assert "ficheOuverte.type = f?.type" in fiche  # une fois la fiche chargée
    assert "ficheOuverte.type = null" in fiche  # fiche fermée : plus rien de surligné


def test_la_barre_deplie_et_surligne_le_modele_de_la_fiche():
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    assert "cheminModele(types, modeleFiche)" in app
    assert 'route.page === "objet" ? ficheOuverte.type : modeleRegle' in app  # mode « Modèles » : le modèle réglé
    assert "ouverts[c] = true" in app  # les ascendants sont dépliés
    assert "class:modele-fiche={surligne}" in app and "scrollIntoView" in app
    # sous-modèles à toute profondeur (avant : deux niveaux seulement, « Parti » introuvable à gauche)
    assert "{@render ligneType(e, profondeur + 1)}" in app
    assert "t.enfants.filter((e) => e.objets)" not in app


def test_surlignage_aux_couleurs_de_l_identite():
    css = (SRC / "style.css").read_text(encoding="utf-8")
    regle = re.search(r"\.type\.modele-fiche \{([^}]*)\}", css)
    assert regle and "var(--accent-clair)" in regle.group(1) and "var(--accent)" in regle.group(1)
