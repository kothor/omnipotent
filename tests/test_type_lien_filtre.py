"""Mode Modifier : le type de lien est un simple filtre, facultatif.

- choisir un type de lien restreint les fiches proposées aux types de fiches qu'il relie déjà ;
- sans type, on cherche parmi toutes les fiches ; le type de lien est deviné d'après le type de la fiche
  choisie (le seul possible), sinon à choisir dans la liste « À ajouter » ;
- plus de bouton « Ajouter le lien » : choisir une fiche l'ajoute aussitôt à la liste."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    base = tmp_path_factory.mktemp("filtre") / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    return TestClient(creer_app(base, auteur="Kothor"))


def _id(client, q):
    return client.get("/api/chercher", params={"q": q}).json()[0]["id"]


def test_types_de_lien_disent_vers_quels_types_ils_menent(client):
    t = {x["code"]: x for x in client.get(f"/api/objets/{_id(client, 'Talike Panipo')}/types-relation").json()}
    assert t["Personnages:Culture"]["cibles"] == [{"type": "Culture", "n": 3}]
    # un Événement ponctuel compte comme un Événement (type racine)
    assert t["Personnages:Naissance"]["cibles"] == [{"type": "Événement", "n": 1}]


def test_recherche_restreinte_a_plusieurs_types(client):
    r = client.get("/api/chercher", params={"q": "de", "type": "Lieu,Culture"}).json()
    assert r and {x["racine"] for x in r} <= {"Lieu", "Culture"}
    assert {x["racine"] for x in r} == {"Lieu", "Culture"}
    # chaque résultat donne son type racine (sert à deviner le type de lien)
    assert any(x["type"] == "Macro-région" and x["racine"] == "Lieu" for x in r)


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_type_de_lien_deduit_ou_a_choisir():
    types = [
        {"code": "Factions:Géographie", "cibles": [{"type": "Lieu", "n": 50}]},
        {"code": "Factions:Apparition", "cibles": [{"type": "Événement", "n": 9}]},
        {"code": "Factions:Disparition", "cibles": [{"type": "Événement", "n": 4}]},
        {"code": "Factions:Neuf", "cibles": []},
    ]
    script = (f"const l = await import({json.dumps((SRC / 'liens.js').as_uri())});"
              f"const T = {json.dumps(types, ensure_ascii=False)};"
              "const r = {};"
              "r.filtre = l.typesCibles(T, 'Factions:Apparition');"
              "r.sansFiltre = l.typesCibles(T, '');"
              "r.jamaisUtilise = l.typesCibles(T, 'Factions:Neuf');"
              "const lieu = l.nouveauLien(T, '', {id: 'x', nom: 'Ukraine', type: 'Région', racine: 'Lieu'});"
              "r.lieu = [lieu.relation, lieu.aChoisir];"
              "const ev = l.nouveauLien(T, '', {id: 'y', nom: 'Fondation', type: 'Événement ponctuel', racine: 'Événement'});"
              "r.ev = [ev.relation, ev.aChoisir, ev.possibles.map((t) => t.code)];"
              "const perso = l.nouveauLien(T, '', {id: 'z', nom: 'Makhno', type: 'Personnage', racine: 'Personnage'});"
              "r.perso = [perso.relation, perso.possibles.length];"
              "const choisi = l.nouveauLien(T, 'Factions:Disparition', {id: 'y', nom: 'F', racine: 'Événement'});"
              "r.choisi = [choisi.relation, choisi.aChoisir];"
              "console.log(JSON.stringify(r));")
    r = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True,
                                  text=True, check=True).stdout)
    assert r["filtre"] == "Événement" and r["sansFiltre"] == "" and r["jamaisUtilise"] == ""
    assert r["lieu"] == ["Factions:Géographie", False]  # un seul type de lien mène à un lieu : deviné
    # deux types mènent à un événement : à choisir, le plus courant d'abord
    assert r["ev"] == ["", True, ["Factions:Apparition", "Factions:Disparition"]]
    assert r["perso"] == ["", 4]  # aucun type connu vers ce type de fiche : tous proposés
    assert r["choisi"] == ["Factions:Disparition", False]  # le type choisi dans le filtre l'emporte


def test_l_interface_ajoute_sans_bouton_et_filtre():
    fiche = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert "Ajouter le lien" not in fiche
    assert "onchoisir={choisir}" in fiche and "type={cibles}" in fiche  # recherche filtrée, ajout direct
    assert "Tout (liens et univers)" in fiche  # le type de lien n'est plus obligatoire
    assert "type-a-choisir" in fiche and "Choisir le type du lien" in fiche  # type à choisir avant Enregistrer


def test_les_messages_de_lien_s_affichent_pres_de_la_zone_d_ajout():
    """Kothor ne voyait pas « déjà dans Culture » : le message était tout en haut de la fiche, hors de l'écran."""
    fiche = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    zone = fiche.index('"Ajouter un lien vers une fiche, ou un univers…"')
    avis = fiche.index('{#if avisLien}<p class="erreur avis-lien">')
    assert 0 < avis - zone < 300  # juste sous la recherche
    assert "avisLien = `« ${cible.nom} » est déjà dans" in fiche
    assert "avisLien = `Choisir le type du lien" in fiche and 'querySelector(".avis-lien")?.scrollIntoView' in fiche


def test_le_filtre_d_une_autre_fiche_ne_reste_pas():
    """Kothor : sur Nestor Makhno, une culture s'ajoutait en « Factions:Apparition », filtre resté choisi
    sur la fiche précédente (une faction) ; l'interface garde la même page d'une fiche à l'autre."""
    fiche = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    debut = fiche.index("edition = true;")
    assert 'filtreLien = "";' in fiche[debut:debut + 300]  # remis à zéro en passant en mode Modifier
    # un filtre qui n'est pas un type de lien de cette fiche n'est jamais utilisé
    assert "saisissables.some((t) => t.code === filtreLien) ? filtreLien" in fiche


def test_liens_dans_l_autre_sens_proposes_et_enregistres(client):
    """Kothor : sur une faction, seuls Apparition et Disparition étaient proposés pour un événement ; les
    événements d'une faction se rattachent d'habitude depuis l'événement (Histoire:Factions). Ces liens sont
    maintenant proposés aussi, dans l'autre sens (« ~code »), et s'enregistrent depuis la faction."""
    faction = client.get("/api/chercher", params={"q": "a", "type": "Faction"}).json()[0]["id"]
    t = {x["code"]: x for x in client.get(f"/api/objets/{faction}/types-relation").json()}
    entrants = [x for x in t.values() if x.get("inverse")]
    assert entrants and all(x["code"].startswith("~") for x in entrants)
    vers_evenements = {x["code"] for x in t.values() if any(c["type"] == "Événement" for c in x["cibles"])}
    assert any(c.startswith("~Histoire:") for c in vers_evenements), vers_evenements
    code = next(c for c in sorted(vers_evenements) if c.startswith("~Histoire:"))
    assert t[code]["libelle"] and t[code]["libelle"] != code[1:]  # libellé inverse lisible, pas le code
    evt = client.post("/api/objets", json={"type": "Événement", "nom": "Événement test"}).json()["id"]
    r = client.post(f"/api/objets/{faction}/enregistrer", json={"lier": [{"relation": code, "cible": evt}]})
    assert r.status_code == 200, r.text
    # le lien part de l'événement vers la faction
    sortants = client.get(f"/api/objets/{evt}").json()["relations"]
    assert any(g["type_relation"] == code[1:] and faction in [o["id"] for o in g["objets"]]
               for g in sortants.values())


def test_type_choisi_pour_un_lien_qui_existe_deja():
    """Choisir dans « À ajouter » un type qui relie déjà les deux fiches : le lien est retiré, avec le message
    (sinon « Enregistrer » échouait sur « ce lien existe déjà », message tout en haut)."""
    fiche = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert "onchange={() => typeChoisi(x)}" in fiche and "if (dejaLie(x.relation, x.cible)) retirerLienAjoute(x)" in fiche
    assert "inverse ? f.relations_entrantes : f.relations" in fiche
