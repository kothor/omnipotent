"""Page d'un tag modifiable (Kothor, 16/12, PR 4) : comme un modèle, on glisse ses lignes (autres tags, modèles)
d'un bloc à l'autre, on en retire, on en ajoute, puis « Enregistrer » écrit tout d'un bloc."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent import tags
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


def _id(cx, ref):
    return tags.tag_id(cx, ref)


def test_enregistrer_un_tag_d_un_bloc(base):
    cx = ouvrir(base)
    histoire, recit = _id(cx, "cadre:Histoire"), _id(cx, "cadre:Récit")
    client = TestClient(creer_app(base, auteur="Kothor"))
    page = client.post("/api/tag/enregistrer", params={"id": histoire},
                       json={"tags": {recit: "facultatif"}, "modeles": {"Événement": "facultatif", "Faction": "interdit"}})
    assert page.status_code == 200, page.text
    t = page.json()
    assert {m["type"]: m["regle"] for m in t["modeles"]} == {"Événement": "facultatif", "Faction": "interdit"}
    # l'interdit valait dans les deux sens : rendu facultatif, il disparaît des deux côtés
    assert {r["id"]: r["regle"] for r in t["regles"]} == {recit: "facultatif"}
    assert tags.regles_entre(ouvrir(base)).get(recit, {}).get(histoire) is None
    # retirer : plus de règle
    t = client.post("/api/tag/enregistrer", params={"id": histoire},
                    json={"tags": {recit: None}, "modeles": {"Faction": None}}).json()
    assert t["regles"] == [] and [m["type"] for m in t["modeles"]] == ["Événement"]


def test_tout_ou_rien(base):
    cx = ouvrir(base)
    histoire = _id(cx, "cadre:Histoire")
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/tag/enregistrer", params={"id": histoire},
                    json={"modeles": {"Faction": "obligatoire", "Modèle inconnu": "interdit"}})
    assert r.status_code == 400 and "Modèle inconnu" in r.text
    assert "Faction" not in [m["type"] for m in client.get("/api/tag", params={"id": histoire}).json()["modeles"]]


def test_edition_accepte_l_id_d_un_terme(base):
    cx = ouvrir(base)
    e = ed.Edition(cx, "Kothor")
    histoire = _id(cx, "cadre:Histoire")
    e.enregistrer_tag(histoire, modeles_={"Faction": "facultatif"})
    assert tags.du_modele(cx, "type:Faction")[histoire][0] == "facultatif"
    with pytest.raises(ed.ErreurEdition, match="rien à enregistrer"):
        e.enregistrer_tag(histoire)


def test_page_tag_modifiable_comme_un_modele():
    tag = (SRC / "Tag.svelte").read_text(encoding="utf-8")
    blocs = (SRC / "BlocsRegles.svelte").read_text(encoding="utf-8")
    assert "api.enregistrerTag" in tag and "{deplacer} {retirer}" in tag and "Ajouter un tag ou un modèle…" in tag
    assert "ondrop" in blocs and "draggable={modifiable && !bloquee(l)}" in blocs and "Enregistrer" in tag
    # la recherche d'ajout est le même champ à suggestions que pour ajouter un lien (Recherche.svelte)
    assert "<Recherche " in tag and "source={chercherAjout}" in tag
    assert "source = null" in (SRC / "Recherche.svelte").read_text(encoding="utf-8")


def test_ligne_imposee_par_un_modele_parent_verrouillee(base):
    # Kothor, 16/12 : on garde le blocage (un sous-modèle ne fait que durcir) mais la ligne le montre (🔒 + pourquoi)
    cx = ouvrir(base)
    histoire = _id(cx, "cadre:Histoire")
    e = ed.Edition(cx, "Kothor")
    e.regler_tags_modele("Événement ponctuel", {"cadre:Histoire": "obligatoire"})  # déjà imposé par Événement
    cx.commit()
    t = TestClient(creer_app(base, auteur="Kothor")).get("/api/tag", params={"id": histoire}).json()
    ponctuel = next(m for m in t["modeles"] if m["type"] == "Événement ponctuel")
    assert ponctuel["impose"] == {"regle": "obligatoire", "par": "Événement"}
    assert next(m for m in t["modeles"] if m["type"] == "Événement")["impose"] is None
    assert t["imposes"]["Événement ponctuel"]["par"] == "Événement" and "Faction" not in t["imposes"]  # grisés dans la recherche
    with pytest.raises(ed.ErreurEdition, match="seulement durcir"):
        e.enregistrer_tag(histoire, modeles_={"Événement ponctuel": "interdit"})
