"""⚙ Modèles : on peut glisser une ligne de propriété d'un bloc (Obligatoires, Facultatives…) dans le panneau
Encart, comme on la cocherait dans la colonne « Encart ». Déposée sur une ligne de l'encart, elle entre avant
elle ; ailleurs dans le panneau, à la fin. Refusée si elle y est déjà, si une autre ligne la montre déjà, ou si
elle est interdite. Dans l'autre sens, une ligne de l'encart glissée vers un bloc sort de l'encart (sa règle ne change pas).
Comme le reste, le changement attend « Enregistrer »."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SRC = Path(__file__).parent.parent / "interface" / "src"


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_entree_dans_l_encart():
    script = (f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              "const L = [{cle: 'a', libelle: 'A'}, {cle: 'b', libelle: 'B'}];"
              "const p = {lien: 'c', libelle: 'C', nature: 'lien'};"
              "console.log(JSON.stringify(["
              "m.entreeEncart(L, p, 1).map((l) => l.cle).join(''),"   # déposée sur la 2e ligne : avant elle
              "m.entreeEncart(L, p).map((l) => l.cle).join(''),"      # ailleurs dans le panneau : à la fin
              "m.entreeEncart(L, p, 9).map((l) => l.cle).join(''),"
              "m.entreeEncart(L, {lien: 'a'}, 0) === L,"              # déjà dans l'encart : rien ne change
              "m.entreeEncart(L, p, 0)[0], L.length,"
              "m.sortieEncart(L, 0).map((l) => l.cle).join(''), m.sortieEncart(L, 5) === L]));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(sortie.stdout) == ["acb", "abc", "abc", True, {"cle": "c", "libelle": "C", "lien": True}, 2, "b", True]


def test_le_panneau_encart_recoit_les_lignes_glissees():
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    debut = page.index('<aside class="encart-modele"')
    aside = page[debut:page.index(">", page.index("ondrop", debut))]
    assert "ondragover" in aside and "peutEntrer(glisse)" in aside and "ondrop={deposerDansEncart}" in aside
    # mêmes refus que la case « Encart » : déjà dedans, montrée par une autre ligne, interdite
    assert 'const peutEntrer = (p) => !!p && !p.nouvelle && !horsEncart(p) && dansEncart(encart, p.lien) < 0 && !couvert(p) && p.regle !== "interdit"' in page
    assert "reglerEncart(entreeEncart(encart, p, rang))" in page  # en attente, comme le reste


def test_une_ligne_de_l_encart_glissee_vers_un_bloc_en_sort():
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    debut = page.index('<section class="bloc-regle proprietes-modele"')  # une seule liste (Kothor, 18/12)
    bloc = page[debut:page.index('role="list">', debut)]
    assert "glisseEncart >= 0" in bloc and "reglerEncart(sortieEncart(encart, de))" in bloc
