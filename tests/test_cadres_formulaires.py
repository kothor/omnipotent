"""Cadres et formulaires (audit de l'interface, Kothor 22/12) : un seul style de titre de section (le h2
souligné, explication grise à côté), les groupes du formulaire d'une fiche sans boîte, et « Créer » d'une
nouvelle fiche dans la même barre du bas que les autres pages qu'on modifie."""

import re
from pathlib import Path

SRC = Path(__file__).parent.parent / "interface" / "src"


def _lire(nom):
    return (SRC / nom).read_text(encoding="utf-8")


def test_titres_de_section_en_h2():
    tag, modele = _lire("Tag.svelte"), _lire("Modele.svelte")
    for titre in ("Entraîne <span", "Entraîné par", "Modèles qui l'ont obligatoire"):
        assert f"<h2>{titre}" in tag, titre
    assert "<h4>" not in tag
    assert "<h2>Tags <span" in modele and "<h2>Propriétés <span" in modele
    assert "<h2>Images</h2>" in _lire("Fichiers.svelte")


def test_groupes_du_formulaire_sans_boite():
    css = _lire("style.css")
    assert re.search(r"form\.edition fieldset \{[^}]*border: none", css)
    assert re.search(r"form\.edition fieldset > legend \{[^}]*border-bottom", css)


def test_nouvelle_fiche_barre_du_bas():
    page = _lire("Nouveau.svelte")
    barre = page[page.index('class="barre-edition"'):]
    assert ">Créer</button>" in barre and ">Annuler</button>" in barre
    assert 'class="boutons"' not in page
    # hors du formulaire (sa marge du bas décalait la barre tout en bas de la page) : comme sur la fiche
    assert page.index("</form>") < page.index('class="barre-edition"') and 'form="form-nouveau"' in barre
