"""Page Modèle : elle montre ses tags (seulement obligatoires), en lecture, avec leur origine (Kothor, 16/12)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer
from tests.test_liste_objets import _cadre

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"


@pytest.fixture
def base(tmp_path):
    b = tmp_path / "o.db"
    _cadre(_preparer(ouvrir(b))).close()
    return b


def test_api_modele_donne_ses_tags_et_d_ou_ils_viennent(base):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Kothor")
    e.creer_terme("cadre", "Datation")
    e.regler_tag("cadre:Histoire", {"cadre:Datation": "obligatoire"})  # Histoire entraîne Datation
    cx.commit()
    client = TestClient(creer_app(base, auteur="Kothor"))
    par_nom = {t["libelle"]: t for t in client.get("/api/modeles/Événement ponctuel").json()["tags"]}
    assert par_nom["Histoire"]["herite_de"] == "Événement" and not par_nom["Histoire"]["propre"]
    assert par_nom["Datation"]["entraine_par"] == "Histoire"
    assert par_nom["Histoire"]["chemin"] == "Cadre"
    assert next(t for t in client.get("/api/modeles/Événement").json()["tags"] if t["libelle"] == "Histoire")["propre"]
    assert client.get("/api/modeles/Faction").json()["tags"] == []


def test_tags_dans_un_bloc_a_part_en_lecture():
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    bloc = modele[modele.index('<section class="tags-modele">'):]
    bloc = bloc[:bloc.index("</section>")]
    assert "{#each lignesTags as x" in bloc and "origineTag(x)" in bloc and ">Tags <" in bloc
    # en lecture : ni retrait, ni glisser ; et plus aucune ligne de tag dans les blocs de propriétés
    assert "onclick" not in bloc and "draggable" not in bloc
    assert modele.count("lignesTags as x") == 1 and modele.index('class="tags-modele"') < modele.index("{#each CHOIX")
