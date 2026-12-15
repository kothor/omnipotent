"""Une ligne de lien de l'encart (« Naissance ») montre, de chaque fiche liée, ce qu'on choisit en la dépliant
dans l'écran des modèles : les propriétés du modèle des fiches liées (obligatoires d'abord, jamais les
interdites). Un lien calculé déjà montré par une ligne (« Lieu de naissance » = le lieu de la naissance) est
signalé pour ne pas être coché deux fois."""

import json
import shutil
import subprocess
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


def _ligne(cx, libelle):
    f = ed.fiche(cx, ed.resoudre(cx, PERSO))
    return next(e for e in f["encart"] if e["libelle"] == libelle)


def test_par_defaut_date_et_lieu_comme_avant(cx):
    d = modeles.details_ligne(cx, "Personnage", NAISSANCE)
    assert d["par_defaut"] and d["choisis"][:2] == ["champ:début", "Histoire:Géographie"]
    assert d["proprietes"][0]["cle"] == "nom"
    cles = [p["cle"] for p in d["proprietes"]]
    assert "champ:début" in cles and "Histoire:Géographie" in cles
    assert d["modele"]  # le modèle des fiches liées, sous son nom affiché


def test_choisir_ce_que_montre_la_ligne(cx):
    e = ed.Edition(cx, "Kothor")
    avant = _ligne(cx, "Naissance")["valeurs"][0]
    e.regler_encart("Personnage", [{"cle": NAISSANCE, "details": ["Histoire:Géographie", "champ:début"]}])
    v = _ligne(cx, "Naissance")["valeurs"][0]
    assert [x["texte"] for x in v] == [avant[1]["texte"], avant[0]["texte"]]  # lieu puis date
    assert v[1]["date"] and v[0]["id"] == avant[1]["id"]
    e.regler_encart("Personnage", [{"cle": NAISSANCE, "details": ["nom"]}])
    assert _ligne(cx, "Naissance")["valeurs"][0][0]["id"] == avant[0]["id"]  # le nom mène à l'événement
    # réordonner l'encart sans « details » garde le réglage ; None revient à l'affichage par défaut
    e.regler_encart("Personnage", [NAISSANCE, "Personnages:Mort"])
    assert modeles.details_ligne(cx, "Personnage", NAISSANCE)["choisis"] == ["nom"]
    e.regler_encart("Personnage", [{"cle": NAISSANCE, "details": None}])
    assert _ligne(cx, "Naissance")["valeurs"][0] == avant


def test_lien_calcule_deja_montre_signale(cx):
    e = ed.Edition(cx, "Kothor")
    assert modeles.modele(cx, "Personnage")["encart"]["couverts"]["Personnages:Lieu de naissance"] == "Naissance"
    e.regler_encart("Personnage", [{"cle": NAISSANCE, "details": ["champ:début"]}])
    assert "Personnages:Lieu de naissance" not in modeles.modele(cx, "Personnage")["encart"]["couverts"]


def test_refus(cx):
    e = ed.Edition(cx, "Kothor")
    with pytest.raises(ed.ErreurEdition, match="inconnu"):
        e.regler_encart("Personnage", [{"cle": NAISSANCE, "details": ["Rien:Du tout"]}])
    with pytest.raises(ed.ErreurEdition, match="pas un lien"):
        e.regler_encart("Personnage", [{"cle": "sorte:duree", "details": ["nom"]}])


def test_api(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    client = TestClient(creer_app(base, auteur="Kothor"))
    d = client.get("/api/modeles/Personnage/encart/details", params={"cle": NAISSANCE}).json()
    assert d["choisis"][0] == "champ:début"
    r = client.post("/api/modeles/Personnage/encart", json={"lignes": [{"cle": NAISSANCE, "details": ["nom"]}]})
    assert r.status_code == 200
    d = client.get("/api/modeles/Personnage/encart/details", params={"cle": NAISSANCE}).json()
    assert d["choisis"] == ["nom"] and not d["par_defaut"]


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_le_depliage_est_remplace_par_les_valeurs_calculees():
    """Le dépliage ▸ de l'écran Modèle laisse la place au réglage ƒ (valeur calculée) ; l'ancien réglage
    « details » reste lu (fiches inchangées) mais l'écran ne le propose plus."""
    script = (f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              "console.log(JSON.stringify([typeof m.basculerDetail, typeof m.estCalculee]));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(sortie.stdout) == ["undefined", "function"]
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "details-encart" not in page and "<Calcul" in page and "couverts" in page
