"""Fiche : un bloc « Propriétés » dans l'ordre du modèle, liens compris (Kothor, 18/12 : tout devient propriété).
Les fiches liées s'y montrent en pastilles, « + une fiche · tag X… » ne propose que les fiches qui ont l'un des tags ;
un lien que le modèle ne déclare pas reste à part (« Autres liens et tags »)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"
PARENT = "Géographie:Élément parent"
TERRITOIRE = "008c6949-2c87-543b-b51e-565d8c87ee91"  # une Région, dans la Macro-région « Peroro de l'est »


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    ed.Edition(c, "Claude").creer_tags_de_modeles()
    return c


def _proprietes(cx, o=TERRITOIRE):
    return ed.fiche(cx, o)["proprietes"]


def test_les_proprietes_du_modele_avec_leur_nombre_et_leur_valeur(cx):
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Lieu", regles={PARENT: "facultatif"}, limites={PARENT: 1}, cibles={PARENT: ["modele:Lieu"]},
                         proprietes=[{"nom": "Surnom", "type": "texte", "nombre": "0-1"}])
    lignes = {p["cle"]: p for p in _proprietes(cx)}
    parent = lignes[PARENT]
    assert (parent["nature"], parent["type"], parent["nombre"], parent["manque"]) == ("lien", "fiches", "0-1", False)
    assert parent["tags"] == [{"id": "terme:modele:Lieu", "libelle": "Lieu"}]
    assert [o["nom"] for o in parent["objets"]] == ["Peroro de l’est"] and parent["total"] == 1
    surnom = lignes["champ:Surnom"]
    assert (surnom["nature"], surnom["type"], surnom["nombre"], surnom["valeur"], surnom["manque"]) == \
        ("champ", "texte", "0-1", None, False)
    assert lignes["champ:Type"]["nombre"] == "1"  # déclarée sans plus : exactement 1
    assert lignes["champ:Type"]["modele"] == "Lieu"


def test_un_lien_obligatoire_vide_manque_et_un_lien_non_declare_n_y_est_pas(cx):
    e = ed.Edition(cx, "Kothor")
    assert PARENT not in {p["cle"] for p in _proprietes(cx)}  # des fiches l'ont, mais rien ne le déclare
    e.enregistrer_modele("Région", regles={"~" + PARENT: "obligatoire"})
    sous = next(p for p in _proprietes(cx) if p["cle"] == "~" + PARENT)
    assert (sous["nombre"], sous["manque"], sous["sens"]) == ("1+", True, "entrant")
    e.enregistrer_modele("Région", regles={"~" + PARENT: "interdit"})  # une ancienne interdiction n'est pas déclarée
    assert "~" + PARENT not in {p["cle"] for p in _proprietes(cx)}


def test_dans_l_ordre_du_modele(cx):
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Lieu", regles={PARENT: "facultatif"}, proprietes=[{"nom": "Surnom", "type": "texte"}])
    cles = [p["cle"] for p in _proprietes(cx)]
    assert cles.index("champ:Surnom") < cles.index(PARENT)  # obligatoires d'abord (sans ordre posé)
    e.enregistrer_modele("Lieu", ordre=[PARENT, "champ:Type", "champ:Surnom"])
    assert [p["cle"] for p in _proprietes(cx)][:3] == [PARENT, "champ:Type", "champ:Surnom"]


def test_recherche_limitee_aux_fiches_d_un_tag(cx, tmp_path):
    tous = ed.chercher(cx, "Peroro")
    assert tous
    assert ed.chercher(cx, "Peroro", tags_=["terme:modele:Lieu"])  # une Macro-région est un Lieu
    assert not ed.chercher(cx, "Peroro", tags_=["terme:modele:Personnage"])
    base = tmp_path / "b.db"
    c2 = ouvrir(str(base))
    importer(c2, Export(ICI / "echantillon"))
    ed.Edition(c2, "Claude").creer_tags_de_modeles()
    c2.commit()
    client = TestClient(creer_app(str(base)))
    assert client.get("/api/chercher", params={"q": "Peroro", "tags": "terme:modele:Lieu"}).json()
    assert client.get("/api/chercher", params={"q": "Peroro", "tags": "terme:modele:Personnage"}).json() == []


def test_ecran_de_la_fiche():
    fiche = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert "{#snippet saisieFiches(p)}" in fiche and "{@render saisieFiches(p)}" in fiche
    assert "tags={p.tags.map((t) => t.id).join(\",\")}" in fiche and "onchoisir={(r) => lierPropriete(p, r)}" in fiche
    assert '"+ une fiche"' in fiche and "NOMBRES[p.nombre]" in fiche
    assert "peutAjouter(p)" in fiche  # plus de « + » quand le nombre est atteint
    assert "<h2>Propriétés</h2>" in fiche and '"Autres liens" : "Autres liens et tags"}</h2>' in fiche
    assert "!declare(g, \"\")" in fiche  # un lien déclaré n'est plus répété dans « Autres liens »
    assert 'type="button" class="x"' in fiche  # les × du formulaire ne l'envoient pas
    recherche = (SRC / "Recherche.svelte").read_text(encoding="utf-8")
    assert "api.chercher(texte, type, parUnivers ? univers.choix : \"\", tags)" in recherche
    css = (SRC / "style.css").read_text(encoding="utf-8")
    assert ".pastille-lien" in css and "#fff" not in css.split(".pastille-lien", 1)[1].lower()
