"""L'encart montre chaque propriété telle quelle (Kothor, 21/12) : une propriété « fiches » montre le nom des
fiches liées (plus de « date · lieu » ni de ▸ pour choisir ce qu'on montre de chaque fiche liée) ; une
propriété calculée montre ce qu'elle calcule. Les dates restent alors sous le titre de la fiche."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent import modeles
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"
PERSO = "Talike Panipo"  # personnage inventé de l'échantillon
NAISSANCE = "Personnages:Naissance"


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _encart(cx):
    return {e["libelle"]: e for e in ed.fiche(cx, ed.resoudre(cx, PERSO))["encart"]}


def _naissance(cx):
    o = ed.resoudre(cx, PERSO)
    r = cx.execute("SELECT r.cible_id FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
                   "WHERE r.source_id = ? AND t.code = ?", (o, NAISSANCE)).fetchone()
    return r[0]


def test_lien_montre_le_nom_de_la_fiche_liee(cx):
    ligne = _encart(cx)["Naissance"]
    x = _naissance(cx)
    assert ligne["valeurs"] == [[{"texte": ed.nom_principal(cx, x), "id": x}]]  # ni date ni lieu ajoutés


def test_ancien_reglage_de_details_ignore(cx):
    tid = cx.execute("SELECT objet_id FROM type WHERE code = 'Personnage'").fetchone()[0]
    entrees = modeles.encart_effectif(cx, tid)[0]
    entrees = [{**e, "details": ["Histoire:Géographie"]} if e.get("lien") == NAISSANCE else e for e in entrees]
    cx.execute("UPDATE type SET encart = ? WHERE objet_id = ?", (json.dumps(entrees), tid))
    x = _naissance(cx)
    assert _encart(cx)["Naissance"]["valeurs"] == [[{"texte": ed.nom_principal(cx, x), "id": x}]]
    # réenregistrer l'encart efface l'ancien réglage
    ed.Edition(cx, "Kothor").regler_encart("Personnage", [NAISSANCE])
    assert all("details" not in e for e in json.loads(cx.execute(
        "SELECT encart FROM type WHERE objet_id = ?", (tid,)).fetchone()[0]))


def test_ecran_des_modeles_sans_details(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    client = TestClient(creer_app(base, auteur="Kothor"))
    encart = client.get("/api/modeles/Personnage").json()["encart"]
    assert "couverts" not in encart and all("details" not in x for x in encart["lignes"])
    assert client.get("/api/modeles/Personnage/encart/details", params={"cle": NAISSANCE}).status_code in (404, 405)


def test_interface_sans_deplier():
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "deplier" not in page and "details-encart" not in page and "couverts" not in page
    assert "detailsEncart" not in (SRC / "api.js").read_text(encoding="utf-8")
    fiche = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert 'let datesDansEncart = $derived(cache.sorte.has("periode"));' in fiche
