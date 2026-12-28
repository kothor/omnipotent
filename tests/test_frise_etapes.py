"""Frise d'une fiche à étapes (une entité et ses régimes) : les lignes viennent des rôles de lien « etape » et
« statut », jamais d'un nom de modèle ou de lien (ici, tout est inventé : un cirque, ses spectacles, ses tutelles)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent.__main__ import main
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer
from tests.test_frise import REEL, _duree, _regime

RACINE = Path(__file__).parent.parent
SRC = RACINE / "interface" / "src"


@pytest.fixture
def cx():
    return _preparer(ouvrir(":memory:"))


def _cirque(cx):
    e = ed.Edition(cx, "Claude")
    e.creer_type_relation("Essai:Spectacles", "Spectacles (essai)", "Spectacle de (essai)", role="etape")
    e.creer_type_relation("Essai:État de", "État de (essai)", "États (essai)", role="statut")
    e.creer_type_relation("Essai:Tenu par", "Tenu par (essai)", "Tient (essai)")
    e.creer_type_relation("Essai:Concerne", "Concerne (essai)", "Concernée par (essai)")
    cirque = _regime(e, "Cirque d'essai", "1500")
    spectacles = [_regime(e, f"Cirque ({nom})", a, b) for nom, a, b in (
        ("ancien", "1500", "1900"), ("moderne", "1900", "1950"), ("intermède", "1910", "1912"), ("actuel", "1950", None))]
    for s in spectacles:
        e.lier(cirque, "Essai:Spectacles", s)
    guerre = _duree(e, "Période", "Tournée d'essai", "1920", "1922")
    incident = e.creer("Événement", "Incident d'essai", champs={"début": "1930"}, classements=REEL)
    e.lier(incident, "Essai:Concerne", spectacles[1])
    return e, cirque, spectacles, guerre, incident


def test_les_etapes_et_leurs_evenements_sont_sur_la_frise(cx):
    _, cirque, spectacles, _, _ = _cirque(cx)
    f = ed.frise(cx, cirque)
    assert [s["nom"] for s in f["suites"]] == ["Spectacles (essai)"]
    voies = {b["nom"]: b["voie"] for b in f["suites"][0]["barres"]}
    # bout à bout sur une ligne ; celle qui en chevauche une autre passe au-dessus
    assert voies == {"Cirque (ancien)": 0, "Cirque (moderne)": 0, "Cirque (intermède)": 1, "Cirque (actuel)": 0}
    noms = {e["nom"]: e["passage"] for e in f["evenements"]}
    assert noms["Incident d'essai"] is False and noms["Début de Cirque (moderne)"] is True
    assert [b["nom"] for b in f["blocs"]] == ["Cirque d'essai"]  # la lignée reste celle de la fiche ouverte
    # la frise d'une étape n'a pas ces lignes : elle ne change pas
    assert ed.frise(cx, spectacles[1])["suites"] == []


def test_la_vue_de_depart_passe_une_tres_longue_premiere_etape(cx):
    _, cirque, _, _, _ = _cirque(cx)
    f = ed.frise(cx, cirque)
    assert 1870 < f["axe"]["de"] < 1900 and f["etendue"]["de"] < 1500


def test_un_etat_date_dit_son_choix_et_ce_qu_il_relie(cx):
    e, cirque, _, _, _ = _cirque(cx)
    e.creer_modele("Statut d'essai", "Période")
    e.enregistrer_modele("Statut d'essai", proprietes=[
        {"nom": "Degré", "type": "choix", "nombre": "0-1", "options": ["Libre", "Aidé", "Tenu"]}])
    etat = _duree(e, "Statut d'essai", "Cirque tenu (1930-1940)", "1930", "1940")
    e.modifier(etat, champs={"Degré": "Tenu"})
    e.lier(etat, "Essai:État de", cirque)
    e.lier(etat, "Essai:Tenu par", _regime(e, "Mécène (essai)", "1900"))
    ligne = next(s for s in ed.frise(cx, cirque)["suites"] if s["nom"] == "Statut d'essai")
    barre = ligne["barres"][0]
    assert (barre["nom"], barre["dit"], barre["rang"]) == ("Cirque tenu (1930-1940)", "Tenu · Mécène", 1)


def test_poser_les_deux_roles_par_la_commande(tmp_path):
    base = str(tmp_path / "o.db")
    _preparer(ouvrir(base)).close()
    for role in ("etape", "statut"):
        assert main(["--base", base, "--donnees", str(tmp_path / "d"), "type-lien", "Factions:Membres", "--role", role]) == 0
        assert ouvrir(base).execute("SELECT role_temps FROM type_relation WHERE code='Factions:Membres'").fetchone()[0] == role


def test_aucun_nom_de_modele_ni_de_lien_en_dur():
    for fichier in (RACINE / "omnipotent" / "edition" / "frise.py", SRC / "frise.js", SRC / "Frise.svelte"):
        lignes = fichier.read_text(encoding="utf-8").splitlines()
        code = "\n".join(x for x in lignes if not x.strip().startswith(("#", "//", "- **", "régimes")))
        for nom in ('"Régimes', '"Niveau', "Souveraine", "Sous tutelle\"", "Territoire concerné", "Puissance qui"):
            assert nom not in code, (fichier.name, nom)


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_noms_places_sans_se_recouvrir_et_sans_repetition():
    barres = [{"id": str(i), "nom": f"Cirque (époque {i} du spectacle)", "a0": 1900 + 6 * i, "a1": 1906 + 6 * i, "voie": 0}
              for i in range(12)]
    barres.append({"id": "court", "nom": "Cirque (intermède)", "a0": 1930, "a1": 1931, "voie": 1})
    script = (f"import({json.dumps((SRC / 'frise.js').as_uri())}).then((F) => {{ const D = {json.dumps(barres)};"
              " const noms = F.nomsSansRepetition(D), l = D.map((b) => ({ ...b, nom: noms.get(b.id) }));"
              " const p = F.placerSuite(l, { x: (a) => (a - 1900) * 10, largeur: 1000, mesurer: (n) => n.length * 6 });"
              " console.log(JSON.stringify(p)); })")
    p = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True,
                                  encoding="utf-8", check=True).stdout)
    assert p["barres"][0]["b"]["nom"] == "Époque 0 du spectacle"
    textes = [b["texte"] for b in p["barres"] if b["texte"]]
    assert len(textes) >= 8
    for i, t in enumerate(textes):
        assert -p["dessus"] <= t["y"] - 8 and t["y"] + 8 <= p["dessous"]
        for u in textes[:i]:
            assert abs(t["y"] - u["y"]) >= 16 or t["x"] + t["l"] <= u["x"] or u["x"] + u["l"] <= t["x"]
