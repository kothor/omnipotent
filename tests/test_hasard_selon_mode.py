"""« Page aléatoire » suit le mode de la barre de gauche (Kothor, 18/12) : en mode « Modèles », elle ouvre un modèle
(avec toujours le choix des modèles, sous-modèles compris) ; en mode « Tags », un tag, et le choix disparaît (les
tags n'ont plus de hiérarchie). En mode « Fiches », rien ne change."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"
APP = (SRC / "App.svelte").read_text(encoding="utf-8")
TYPES = [
    {"code": "Événement", "libelle": "Histoire", "parent": None},
    {"code": "Naissance", "parent": "Événement"},
    {"code": "Mort violente", "parent": "Naissance"},
    {"code": "Faction", "parent": None},
    {"code": "Parti", "parent": "Faction"},
    {"code": "Type", "parent": None, "cache": True},
]


def _node(corps):
    script = (f"const m = await import({json.dumps((SRC / 'hasard.js').as_uri())});"
              f"const T = {json.dumps(TYPES, ensure_ascii=False)};" + corps)
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    return json.loads(sortie.stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_modeles_tirables_branches_cochees_a_toute_profondeur():
    r = _node("console.log(JSON.stringify([m.modelesDesBranches(T, ['Événement']).sort(),"
              " m.modelesDesBranches(T, ['Événement', 'Faction']).length, m.modelesDesBranches(T, []),"
              " m.modelesDesBranches(T, ['Type'])]));")
    assert r == [["Mort violente", "Naissance", "Événement"], 5, [], []]


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_au_hasard_prend_chaque_element_et_rien_dans_une_liste_vide():
    r = _node("const L = ['a', 'b', 'c'];"
              "console.log(JSON.stringify([m.auHasard(L, () => 0), m.auHasard(L, () => 0.5),"
              " m.auHasard(L, () => 0.9999), m.auHasard([], () => 0)]));")
    assert r == ["a", "b", "c", None]


def test_le_tirage_suit_le_mode():
    tirer = APP[APP.index("async function pageAleatoire()"):APP.index("async function synchroniser()")]
    assert 'if (mode === "tags")' in tirer and "auHasard(tagsDeLaBarre(await api.tags()))" in tirer
    assert 'aller("tag", t.id)' in tirer
    assert "auHasard(modelesDesBranches(types, hasardValide))" in tirer and 'aller("modele", code)' in tirer
    assert 'aller("objet", f.id)' in tirer  # mode « Fiches » : comme avant


def test_choix_garde_a_part_pour_chaque_mode_et_absent_en_mode_tags():
    assert '{ fiches: "omnipotent:au-hasard-modeles", modeles: "omnipotent:au-hasard-mode-modeles" }' in APP
    assert "localStorage.setItem(CLES_HASARD[mode]" in APP
    # en mode « Modèles », les cases montrent tous les modèles racines (vides et éléments spéciaux compris)
    assert "racinesHasard = $derived(modeModeles ? [...arbre.ordinaires, ...arbre.speciaux] : arbre.ordinaires)" in APP
    assert 'modeModeles ? "Modèles tirés parmi :" : "Fiches tirées parmi :"' in APP
    # mode « Tags » : plus de flèche de choix, et le menu ouvert se ferme
    bouton = APP[APP.index('<div class="au-hasard">'):APP.index("<!-- tout déplier")]
    i = bouton.index('<button class="choisir"')
    assert bouton.rfind('{#if mode !== "tags" && mode !== "speciales"}', 0, i) > bouton.index('class="tirer"')
    assert '$effect(() => { if (mode === "tags" || mode === "speciales") choixHasard = false; });' in APP
