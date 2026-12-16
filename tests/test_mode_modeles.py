"""Barre de gauche en deux modes (Kothor, 15/12), au lieu d'un écran « Modèles » avec sa propre colonne : en mode
« Fiches », un clic sur un modèle ouvre la liste de ses fiches ; en mode « Modèles », il ouvre son réglage, sur
toute la largeur. Basculer garde le même modèle. En mode « Modèles », la barre fait ce que faisait l'écran :
modèles vides montrés, « + » pour un sous-modèle, « + Nouveau modèle », glisser pour ranger."""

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
    {"code": "Faction", "parent": None},
    {"code": "Parti", "parent": "Faction"},
]


def _node(corps):
    script = (f"const m = await import({json.dumps((SRC / 'types.js').as_uri())});"
              f"const T = {json.dumps(TYPES, ensure_ascii=False)};" + corps)
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    return json.loads(sortie.stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_le_mode_suit_l_adresse_et_change_le_lien_des_modeles():
    assert _node("console.log(JSON.stringify([m.modeDe('modele'), m.modeDe('modeles'), m.modeDe('type'),"
                 " m.modeDe('objet'), m.modeDe(''), m.adresseModele('Événement', 'fiches'),"
                 " m.adresseModele('Événement', 'modeles')]));") == [
        "modeles", "modeles", "fiches", "fiches", "fiches", "#/type/%C3%89v%C3%A9nement",
        "#/modele/%C3%89v%C3%A9nement"]


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_basculer_garde_le_meme_modele():
    r = _node("const b = (page, param, fiche, vers) => m.basculerMode({ page, param }, fiche, vers);"
              "console.log(JSON.stringify([b('type', 'Personnage', null, 'modeles'),"
              " b('objet', 'id-1', 'Naissance', 'modeles'), b('', '', null, 'modeles'),"
              " b('modele', 'Personnage', null, 'fiches'), b('modeles', '', null, 'fiches'),"
              " b('type', 'Personnage', null, 'fiches'), b('modele', 'X', null, 'modeles')]));")
    assert r == [["modele", "Personnage"], ["modele", "Naissance"], ["modeles", ""], ["type", "Personnage"],
                 ["", ""], None, None]


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_nom_affiche_dans_l_adresse_et_rangement_permis():
    r = _node("console.log(JSON.stringify([m.codeModele(T, 'Histoire'), m.codeModele(T, 'Faction'),"
              " m.codeModele(T, 'Inconnu'), m.rangeable(T, 'Parti', 'Événement'), m.rangeable(T, 'Parti', 'Faction'),"
              " m.rangeable(T, 'Faction', 'Parti'), m.rangeable(T, 'Faction', 'Faction'), m.rangeable(T, 'Parti', ''),"
              " m.rangeable(T, 'Faction', '')]));")
    assert r == ["Événement", "Faction", "Inconnu", True, False, False, False, True, False]


def test_interrupteur_sous_page_aleatoire_et_plus_de_lien_modeles_en_bas():
    tete = APP[APP.index('<div class="tete-barre"'):APP.index("<nav>")]
    # un seul bouton qui bascule, au-dessus de « Page aléatoire » (Kothor, 16/12), sans engrenage ni dé
    assert tete.index('class="mode-barre"') < tete.index('class="au-hasard"') < tete.index('class="plis"')
    assert tete.count('class="mode-barre"') == 1 and '{modeModeles ? "Modèles" : "Fiches"}</button>' in tete
    assert "class:modeles={modeModeles}" in tete and "⚙" not in tete and "🎲" not in tete
    assert 'href="#/modeles"' not in APP and not (SRC / "Modeles.svelte").exists()


def test_en_mode_modeles_la_barre_cree_range_et_montre_les_modeles_vides():
    assert "adresseModele(t.code, mode)" in APP
    assert "const garde = (t) => modeModeles || t.total > 0;" in APP
    assert "commencerCreation(t.code)" in APP and "+ Nouveau modèle</button>" in APP
    assert "rangeable(types, glisse, t.code)" in APP and 'deposerModele("")' in APP
    # Univers et éléments spéciaux restent dans la barre, dans les deux modes
    nav = APP[APP.index("<nav>"):APP.index("</nav>")]
    assert 'ouverts["*univers"]' in nav and "arbre.speciaux as t" in nav
