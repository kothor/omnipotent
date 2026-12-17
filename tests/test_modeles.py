"""Modèles des types : pour chaque type de fiche, quels liens sont obligatoires, facultatifs ou interdits.

- un sous-type hérite des règles de son type (une région est un lieu) et peut les changer ;
- une règle que des fiches existantes ne respectent pas est signalée (nombre et liste des fiches) ;
- les règles sont des données (catalogue « regle_lien », synchronisé), et chaque changement s'inscrit dans
  l'historique de la fiche du type ;
- les règles de départ peuvent être déduites des fiches (lien utilisé = facultatif, jamais utilisé = interdit)."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import donnees, modeles
from omnipotent import edition as ed
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"
PARENT = "Géographie:Élément parent"


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _lien(m, lien):
    return next(x for x in m["liens"] if x["lien"] == lien)


def _defauts_liens(m):
    """Défauts hors propriétés (champs) : une propriété est toujours obligatoire (Kothor, 17/12)."""
    return sum(x["defauts"] for x in m["liens"] if x["nature"] != "champ")


def test_table_des_regles_dans_les_catalogues(cx):
    assert cx.execute("SELECT count(*) FROM regle_lien").fetchone()[0] == 0
    assert "regle_lien" in donnees.CATALOGUES


def test_sans_regle_tout_est_facultatif(cx):
    m = modeles.modele(cx, "Région")
    assert m["parent"] == "Lieu" and m["fiches"] == 4 and _defauts_liens(m) == 0
    x = _lien(m, PARENT)
    assert (x["regle"], x["propre"], x["herite_de"], x["fiches"]) == ("facultatif", None, None, 4)
    # les liens entrants ont leur propre ligne (« ~ ») : les factions qui citent la région…
    assert _lien(m, "~Factions:Géographie")["sens"] == "entrant"


def test_un_sous_type_herite_puis_change_la_regle(cx):
    e = ed.Edition(cx, "Kothor")
    e.regler_lien("Lieu", PARENT, "interdit")
    assert modeles.regle(cx, "Région", PARENT) == "interdit"
    x = _lien(modeles.modele(cx, "Région"), PARENT)
    assert (x["regle"], x["propre"], x["herite_de"], x["heritee"], x["heritee_de"]) == \
        ("interdit", None, "Lieu", "interdit", "Lieu")
    with pytest.raises(ed.ErreurEdition, match="ne peut pas l'assouplir"):  # une région est un lieu
        e.regler_lien("Région", PARENT, "facultatif")
    e.regler_lien("Lieu", PARENT, "facultatif")
    e.regler_lien("Région", PARENT, "interdit")  # durcir, oui
    assert modeles.regle(cx, "Région", PARENT) == "interdit"
    assert modeles.regle(cx, "Macro-région", PARENT) == "facultatif"
    e.regler_lien("Région", PARENT, None)  # retour à l'héritage
    assert modeles.regle(cx, "Région", PARENT) == "facultatif"


def test_regle_interdite_mais_utilisee_signalee(cx):
    ed.Edition(cx, "Kothor").regler_lien("Lieu", PARENT, "interdit")
    m = modeles.modele(cx, "Lieu")
    assert _lien(m, PARENT)["defauts"] == _defauts_liens(m) > 0
    liste = modeles.fiches_en_defaut(cx, "Lieu", PARENT)
    assert liste["total"] == _lien(m, PARENT)["defauts"]
    assert {f["type"] for f in liste["fiches"]} <= {"Région", "Macro-région"}
    assert all(f["regle"] == "interdit" for f in liste["fiches"])
    # seule la région l'interdit : seules ses fiches sont en défaut, chez elle comme chez son parent
    ed.Edition(cx, "Kothor").regler_lien("Lieu", PARENT, "facultatif")
    ed.Edition(cx, "Kothor").regler_lien("Région", PARENT, "interdit")
    assert _lien(modeles.modele(cx, "Région"), PARENT)["defauts"] == 4
    assert modeles.fiches_en_defaut(cx, "Lieu", PARENT)["total"] == 4


def test_lien_obligatoire_manquant_signale(cx):
    ed.Edition(cx, "Kothor").regler_lien("Faction", "Factions:Apparition", "obligatoire")
    m = modeles.modele(cx, "Faction")
    x = _lien(m, "Factions:Apparition")
    assert x["defauts"] == m["fiches"] - x["fiches"] > 0
    liste = modeles.fiches_en_defaut(cx, "Faction", "Factions:Apparition", limite=5)
    assert liste["total"] == x["defauts"] and len(liste["fiches"]) == 5
    assert all(f["regle"] == "obligatoire" for f in liste["fiches"])


def test_regle_inconnue_refusee(cx):
    with pytest.raises(ed.ErreurEdition, match="règle inconnue"):
        ed.Edition(cx, "Kothor").regler_lien("Lieu", PARENT, "conseillé")
    with pytest.raises(ed.ErreurEdition, match="type de lien inconnu"):
        ed.Edition(cx, "Kothor").regler_lien("Lieu", "Rien:du tout", "interdit")


def test_changement_dans_l_historique_de_la_fiche_du_type(cx):
    ed.Edition(cx, "Kothor").regler_liens("Lieu", {PARENT: "interdit", "~Histoire:Géographie": "obligatoire"})
    h = ed.historique(cx, "type:Lieu")
    assert h[0]["auteur"] == "Kothor"
    assert "règle « Élément parent » : interdit" in h[0]["resume"]
    assert "règle « Événements » : obligatoire" in h[0]["resume"]


def test_regles_gardees_par_les_fichiers_et_la_synchro(cx, tmp_path):
    ed.Edition(cx, "Kothor").regler_lien("Lieu", PARENT, "interdit")
    donnees.ecrire(cx, tmp_path)
    ligne = json.loads((tmp_path / "catalogues" / "regle_lien.jsonl").read_text(encoding="utf-8"))
    assert ligne["regle"] == "interdit" and ligne["sens"] == "sortant"
    relue = donnees.lire(tmp_path, tmp_path / "relue.db")
    assert modeles.regle(relue, "Région", PARENT) == "interdit"
    # changement venu d'ailleurs : la mise à jour partielle reprend le catalogue des règles
    ed.Edition(cx, "Claude").regler_lien("Lieu", PARENT, "obligatoire")
    donnees.ecrire(cx, tmp_path, seulement={"type:Lieu"})
    chemin = donnees.chemin_objet(tmp_path, "type:Lieu").relative_to(tmp_path).as_posix()
    donnees.mettre_a_jour(relue, tmp_path, [chemin], [], catalogues=["regle_lien"])
    assert modeles.regle(relue, "Région", PARENT) == "obligatoire"


def test_regles_de_depart_deduites_des_fiches(cx):
    proposees = modeles.deduire(cx)
    assert proposees["Faction"]["Factions:Géographie"] == "facultatif"
    assert proposees["Faction"]["Personnages:Espèce"] == "interdit"
    assert proposees["Lieu"][PARENT] == "facultatif"  # utilisé par les régions (sous-type)
    assert "Région" not in proposees  # seulement les types principaux : les sous-types héritent
    assert cx.execute("SELECT count(*) FROM regle_lien").fetchone()[0] == 0  # rien d'écrit
    ed.Edition(cx, "Claude").deduire_regles(appliquer=True)
    assert modeles.regle(cx, "Région", "Personnages:Espèce") == "interdit"
    assert all(_defauts_liens(m) == 0 for m in (modeles.modele(cx, t) for t in ("Faction", "Lieu")))
    # Événement : seuls restent les écarts aux règles de sa famille (4 événements ont une date de fin)
    ev = modeles.modele(cx, "Événement")
    assert _defauts_liens(ev) == 0 and _lien(ev, "champ:fin")["defauts"] == 4
    assert "Faction" not in modeles.deduire(cx)  # un type déjà réglé n'est pas touché


def test_liens_interdits_pour_un_type(cx):
    ed.Edition(cx, "Kothor").regler_liens("Lieu", {PARENT: "interdit", "Personnages:Espèce": "facultatif"})
    assert modeles.liens_interdits(cx, "type:Région") == {PARENT}


def test_api_des_modeles(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    client = TestClient(creer_app(base, auteur="Kothor"))
    m = client.get("/api/modeles/Événement").json()
    assert m["libelle"] == "Histoire" and "Événement ponctuel" in m["sous_types"]
    r = client.post("/api/modeles/Lieu/regles", json={"regles": {PARENT: "interdit"}})
    assert r.status_code == 200 and [x["lien"] for x in r.json()["liens"] if x["defauts"] and x["nature"] != "champ"] == [PARENT]
    d = client.get("/api/modeles/Région/defauts", params={"lien": PARENT}).json()
    assert d["total"] == 4
    r = client.post("/api/modeles/Lieu/regles", json={"regles": {PARENT: "peut-être"}})
    assert r.status_code == 400 and "règle inconnue" in r.json()["detail"]
    assert client.get("/api/modeles/Inexistant").status_code == 400


def test_ligne_de_commande(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    lancer = lambda *x: subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(base), *x],
                                       capture_output=True, text=True, check=True).stdout
    assert "Factions:Géographie" in lancer("modele", "Faction")
    sortie = lancer("modele", "Lieu", "--regle", f"{PARENT}=interdit")
    assert "règles non respectées" in sortie and "EN DÉFAUT" in sortie
    assert "rien n'est posé" in lancer("modele", "--deduire")


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_page_montre_d_abord_les_regles_en_defaut_et_cache_les_liens_inutiles():
    liens = [
        {"lien": "a", "code": "X:A", "libelle": "Apparition", "fiches": 0, "defauts": 0, "regle": "interdit", "propre": "interdit"},
        {"lien": "b", "code": "X:B", "libelle": "Biologie", "fiches": 5, "defauts": 0, "regle": "facultatif", "propre": None},
        {"lien": "c", "code": "X:C", "libelle": "Culture", "fiches": 2, "defauts": 2, "regle": "interdit", "propre": None},
        {"lien": "d", "code": "X:D", "libelle": "Dérive", "fiches": 0, "defauts": 0, "regle": "facultatif", "propre": None},
        {"lien": "e", "code": "X:E", "libelle": "Élément", "fiches": 0, "defauts": 0, "regle": "facultatif", "propre": "facultatif"},
    ]
    script = (f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              f"const L = {json.dumps(liens, ensure_ascii=False)};"
              "const r = (o) => { const v = m.lignesVisibles(L, o); return [v.lignes.map((l) => l.lien).join(''), v.caches]; };"
              "console.log(JSON.stringify([r({}), r({ tout: true }), r({ filtre: 'element' }), r({ changements: { a: 'facultatif' } })]));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(sortie.stdout) == [["cbe", 2], ["cbade", 0], ["e", 0], ["cbae", 1]]


def test_page_modele_dans_l_interface():
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    assert 'route.page === "modele" || route.page === "modeles"' in app
    assert "#/modele/" in (SRC / "Liste.svelte").read_text(encoding="utf-8")
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "enregistrerModele" in page and "defautsModele" in page  # les règles attendent « Enregistrer »


def test_fiches_qui_ont_ou_n_ont_pas_le_lien_avant_de_choisir(cx):
    """Avant de rendre un lien obligatoire (ou interdit), voir quelles fiches ne l'ont pas (ou l'ont)."""
    x = _lien(modeles.modele(cx, "Faction"), "Factions:Apparition")
    assert x["fiches"] + x["sans"] == 70 and x["sans"] > 0 and x["defauts"] == 0
    sans = modeles.fiches_lien(cx, "Faction", "Factions:Apparition", avec=False, limite=3)
    avec = modeles.fiches_lien(cx, "Faction", "Factions:Apparition", avec=True)
    assert (sans["total"], avec["total"]) == (x["sans"], x["fiches"]) and len(sans["fiches"]) == 3
    assert not {f["id"] for f in avec["fiches"]} & {f["id"] for f in sans["fiches"]}
    # ce sont exactement les fiches qui seraient en défaut si le lien devenait obligatoire
    ed.Edition(cx, "Kothor").regler_lien("Faction", "Factions:Apparition", "obligatoire")
    defaut = modeles.fiches_en_defaut(cx, "Faction", "Factions:Apparition")
    tous_sans = modeles.fiches_lien(cx, "Faction", "Factions:Apparition", avec=False)
    assert {f["id"] for f in defaut["fiches"]} == {f["id"] for f in tous_sans["fiches"]}


def test_api_fiches_sans_le_lien(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.get("/api/modeles/Faction/fiches", params={"lien": "Factions:Apparition", "avec": "false"}).json()
    sans = _lien(client.get("/api/modeles/Faction").json(), "Factions:Apparition")["sans"]
    assert r["total"] == sans > 0
