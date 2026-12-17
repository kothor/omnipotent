"""Une fiche peut déclarer sa propre propriété (un nom, un type) et la remplir ; aucune autre fiche ne l'a, et le
modèle ne la voit pas (Kothor, 17/12). Sur l'écran de la fiche, la partie « Propriétés de la fiche »."""

import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import donnees, modeles
from omnipotent import edition as ed
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.edition.objets import lister_valeurs
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
FICHE = ICI.parent / "interface" / "src" / "Fiche.svelte"
TUTA = "01977613-e9b7-5c34-b4df-1621f59997ee"  # une faction de l'échantillon


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _autre_faction(cx):
    return cx.execute("SELECT o.id FROM objet o JOIN type t ON t.objet_id = o.type_id WHERE t.code = 'Faction' "
                      "AND o.id != ? AND o.supprime_le IS NULL LIMIT 1", (TUTA,)).fetchone()[0]


def test_une_fiche_declare_et_remplit_sa_propriete(cx):
    e = ed.Edition(cx, "Kothor")
    e.modifier(TUTA, proprietes=[{"nom": "Effectifs", "type": "nombre"}], champs={"Effectifs": "1200"})
    f = ed.fiche(cx, TUTA)
    assert f["proprietes_fiche"] == [{"code": "Effectifs", "nature": "nombre"}]
    assert {"champ": "Effectifs", "valeur": "1200"} in f["champs"]
    # le modèle ne la voit pas : ni dans ses lignes, ni dans ses champs, ni dans les valeurs
    assert not any(x["lien"] == "champ:Effectifs" for x in modeles.modele(cx, "Faction")["liens"])
    assert all(c["code"] != "Effectifs" for c in ed.lister_champs(cx, "Faction"))
    assert all(v["code"] != "Effectifs" for v in lister_valeurs(cx))
    # ni règle ni défaut pour le modèle : les autres factions n'ont pas à la remplir
    assert "champ:Effectifs" not in modeles.regles_propres(cx, "type:Faction")
    assert all("Effectifs" not in d["propriete"] for d in modeles.defauts_fiche(cx, _autre_faction(cx)))
    assert all("Effectifs" not in d["propriete"] for d in modeles.defauts_fiche(cx, TUTA))
    with pytest.raises(ed.ErreurEdition, match="pas de champ"):  # une autre fiche ne l'a pas
        e.modifier(_autre_faction(cx), champs={"Effectifs": "3"})
    assert cx.execute("SELECT 1 FROM historique WHERE ligne_id = ? AND apres LIKE '%Effectifs%'", (TUTA,)).fetchone()


def test_refus(cx):
    e = ed.Edition(cx, "Kothor")
    region = cx.execute("SELECT o.id FROM objet o JOIN type t ON t.objet_id = o.type_id WHERE t.code = 'Région' "
                        "LIMIT 1").fetchone()[0]
    with pytest.raises(ed.ErreurEdition, match="le modèle a déjà"):  # « Type » : déclarée par Lieu
        e.modifier(region, proprietes=[{"nom": "type", "type": "texte"}])
    with pytest.raises(ed.ErreurEdition, match="donner un nom"):
        e.modifier(TUTA, proprietes=[{"nom": " ", "type": "texte"}])
    with pytest.raises(ed.ErreurEdition, match="type inconnu"):
        e.modifier(TUTA, proprietes=[{"nom": "X", "type": "couleur"}])
    with pytest.raises(ed.ErreurEdition, match="famille"):  # une faction (Entité) n'a pas de date « début »
        e.modifier(TUTA, proprietes=[{"nom": "début", "type": "date"}])
    e.modifier(TUTA, proprietes=[{"nom": "Météo", "type": "texte"}], champs={"Météo": "pluie"})
    with pytest.raises(ed.ErreurEdition, match="déjà la propriété"):
        e.modifier(TUTA, proprietes=[{"nom": "météo", "type": "texte"}])
    with pytest.raises(ed.ErreurEdition, match="propre propriété"):  # le modèle ne la reprend pas sous la fiche
        e.creer_champ("Faction", "Météo")


def test_retirer_avec_sa_valeur(cx):
    e = ed.Edition(cx, "Kothor")
    e.modifier(TUTA, proprietes=[{"nom": "Météo", "type": "texte"}], champs={"Météo": "pluie"})
    e.modifier(TUTA, retirer_proprietes=["Météo"])
    f = ed.fiche(cx, TUTA)
    assert f["proprietes_fiche"] == [] and all(c["champ"] != "Météo" for c in f["champs"])
    assert not cx.execute("SELECT 1 FROM champ WHERE code = 'Météo'").fetchone()
    with pytest.raises(ed.ErreurEdition, match="pas de propriété propre"):
        e.modifier(TUTA, retirer_proprietes=["Météo"])


def test_suit_le_type_de_la_fiche_et_la_synchronisation(cx, tmp_path):
    e = ed.Edition(cx, "Kothor")
    e.modifier(TUTA, proprietes=[{"nom": "Fondée le", "type": "date"}], champs={"Fondée le": "1917-11-07"})
    e.modifier(TUTA, type_code="Personnage")
    assert cx.execute("SELECT t.code FROM champ c JOIN type t ON t.objet_id = c.type_id WHERE c.objet_id = ?",
                      (TUTA,)).fetchone()[0] == "Personnage"
    donnees.ecrire(cx, tmp_path)
    relue = donnees.lire(tmp_path)
    f = ed.fiche(relue, TUTA)
    assert f["proprietes_fiche"] == [{"code": "Fondée le", "nature": "date"}]
    assert any(c["champ"] == "Fondée le" and c["valeur"].startswith("1917-11-07") for c in f["champs"])


def test_api_enregistrer(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post(f"/api/objets/{TUTA}/enregistrer", json={
        "proprietes": [{"nom": "Effectifs", "type": "nombre"}], "champs": {"Effectifs": "40"}})
    assert r.status_code == 200, r.text
    f = client.get(f"/api/objets/{TUTA}").json()
    assert f["proprietes_fiche"] == [{"code": "Effectifs", "nature": "nombre"}]
    r = client.post(f"/api/objets/{TUTA}/enregistrer", json={"retirer_proprietes": ["Effectifs"]})
    assert r.status_code == 200, r.text
    assert client.get(f"/api/objets/{TUTA}").json()["proprietes_fiche"] == []


def test_ligne_de_commande(cx, tmp_path):
    base = tmp_path / "b.db"
    c = ouvrir(base)
    importer(c, Export(ICI / "echantillon"))
    c.close()
    lancer = [sys.executable, "-m", "omnipotent", "--base", str(base), "--donnees", str(tmp_path / "d")]
    r = subprocess.run([*lancer, "modifier", TUTA, "--propriete", "Météo=texte", "--champ", "Météo=pluie"],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr
    r = subprocess.run([*lancer, "modifier", TUTA, "--retirer-propriete", "Météo"], capture_output=True, text=True,
                       check=False)
    assert r.returncode == 0, r.stderr
    assert ed.fiche(ouvrir(base), TUTA)["proprietes_fiche"] == []


def test_ecran_de_la_fiche_en_deux_parties():
    s = FICHE.read_text(encoding="utf-8")
    for texte in ("Propriétés du modèle", "Propriétés de la fiche", "+ Ajouter une propriété à cette fiche",
                  "Propres à cette fiche : aucune autre fiche ne les a."):
        assert texte in s
