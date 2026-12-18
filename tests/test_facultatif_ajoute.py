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
    assert "rien à enregistrer sans « Au plus »" in (SRC / "modeles.js").read_text(encoding="utf-8")  # origineLigne
    # une seule liste (Kothor, 18/12) : plus d'ajout de modèle lié ; « Enregistrer » oublie les lignes ajoutées
    assert "ajoutees = [];" in page


def test_glisser_en_facultatif_sans_rien_de_plus_que_le_parent():
    # ajoutée en interdit (pas encore enregistrée), puis glissée dans Facultatives : plus rien à enregistrer
    p = {"lien": "Faire:Géographie liés", "regle": "facultatif", "propre_enregistree": None, "heritee": None}
    r = _js(f"const p = {json.dumps(p)};"
            "const a = m.noterRegle(m.attenteVide(), p, 'interdit');"
            "const b = m.noterRegle(a, p, 'facultatif');"
            "const c = m.noterRegle(m.attenteVide(), {...p, heritee: 'interdit'}, 'facultatif');"
            "console.log(JSON.stringify([a.regles, b.regles, c.regles]));")
    assert r == [{"Faire:Géographie liés": "interdit"}, {}, {"Faire:Géographie liés": "facultatif"}]


def test_annuler_reste_possible():
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "disabled={(!nAttente && !ajoutees.length) || envoi} onclick={annuler}" in page
