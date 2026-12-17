"""Barre de gauche en mode « Tags » (Kothor, 17/12) : la hiérarchie des tags n'existe plus, donc les tags sont à
plat, sans les axes, les plus utilisés d'abord puis par ordre alphabétique ; leur nombre de fiches est celui de
leur page (un tag de modèle compte les fiches du modèle). La page d'un tag ne montre plus de chemin."""

import json
import subprocess

from tests.test_liste_objets import SRC, client  # noqa: F401  (fixture)


def test_le_nombre_de_la_barre_est_celui_de_la_page(client):  # noqa: F811
    tags = client.get("/api/tags").json()
    histoire = next(t for t in tags if t["id"] == "terme:cadre:Histoire")  # obligatoire sur Événement
    page = client.get("/api/tag", params={"id": "terme:cadre:Histoire"}).json()
    assert histoire["fiches"] == page["fiches"] > 0


def test_tags_a_plat_les_plus_utilises_d_abord():
    script = (f"const m = await import({json.dumps((SRC / 'tags.js').as_uri())});"
              "const t = [{id: 'axe:a', libelle: 'Axe', axe: true, fiches: 0}, {id: 'b', libelle: 'Béton', fiches: 3},"
              " {id: 'z', libelle: 'Zèbre', fiches: 9}, {id: 'a', libelle: 'âge', fiches: 3}, {id: 'v', libelle: 'Vide', fiches: 0}];"
              "console.log(JSON.stringify(m.tagsDeLaBarre(t).map((x) => x.id)));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(sortie.stdout) == ["z", "a", "b", "v"]
    barre = (SRC / "BarreTags.svelte").read_text(encoding="utf-8")
    assert "tagsDeLaBarre" in barre and "profondeur" not in barre and "ouverts" not in barre


def test_la_page_d_un_tag_n_affiche_plus_de_chemin():
    page = (SRC / "Tag.svelte").read_text(encoding="utf-8")
    assert "t.chemin" not in page
