"""Une propriété (champ) appartient au modèle qui la déclare et vaut pour ses sous-modèles ; elle est toujours
obligatoire (ni facultative ni interdite : Kothor, 17/12). Une case à cocher vide veut dire « non » : jamais en
défaut. On la crée et on la retire depuis l'écran du modèle (« Enregistrer ») ou la ligne de commande."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent import masse, modeles
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _ligne(cx, modele, cle):
    return next(x for x in modeles.modele(cx, modele)["liens"] if x["lien"] == cle)


def test_une_propriete_declaree_est_obligatoire_et_heritee(cx):
    lieu = _ligne(cx, "Lieu", "champ:Type")
    assert (lieu["regle"], lieu["propre"], lieu["herite_de"]) == ("obligatoire", "obligatoire", None)
    sans = modeles.modele(cx, "Lieu")["fiches"] - lieu["fiches"]
    assert lieu["defauts"] == sans > 0  # les lieux sans Type sont en défaut
    region = _ligne(cx, "Région", "champ:Type")
    assert (region["regle"], region["propre"], region["herite_de"]) == ("obligatoire", None, "Lieu")
    o = cx.execute("SELECT o.id FROM objet o JOIN type t ON t.objet_id = o.type_id WHERE t.code = 'Région' "
                   "AND o.supprime_le IS NULL LIMIT 1").fetchone()[0]
    assert any(d["propriete"] == "champ:Type" and d["regle"] == "obligatoire" for d in modeles.defauts_fiche(cx, o))


def test_une_ancienne_regle_interdite_ne_compte_plus(cx):
    cx.execute("INSERT INTO regle_propriete (type_id, nature, code, regle) VALUES ('type:Lieu', 'champ', 'Type', "
               "'interdit')")
    assert modeles.regle(cx, "Lieu", "champ:Type") == "obligatoire"


def test_jamais_interdite(cx):
    """Une propriété est « exactement 1 » ou « 0 ou 1 » (Kothor, 18/12), jamais interdite."""
    e = ed.Edition(cx, "Kothor")
    with pytest.raises(ed.ErreurEdition, match="jamais interdite"):
        e.regler_liens("Lieu", {"champ:Type": "interdit"})
    e.regler_liens("Lieu", {"champ:Type": "obligatoire"})  # rien ne change
    assert modeles.regle(cx, "Lieu", "champ:Type") == "obligatoire"
    e.limiter("Lieu", minimums={"champ:Type": 0})  # « 0 ou 1 »
    assert modeles.regle(cx, "Lieu", "champ:Type") == "facultatif"


def test_une_case_a_cocher_vide_n_est_jamais_en_defaut(cx):
    e = ed.Edition(cx, "Kothor")
    e.creer_champ("Lieu", "habité", "booléen")
    x = _ligne(cx, "Lieu", "champ:habité")
    assert x["regle"] == "obligatoire" and x["defauts"] == 0
    o = e.creer("Région", "Région déserte")
    assert not [d for d in modeles.defauts_fiche(cx, o) if d["propriete"] == "champ:habité"]
    assert modeles.fiches_en_defaut(cx, "Lieu", "champ:habité")["total"] == 0


def test_creer_et_retirer_depuis_enregistrer(cx):
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Lieu", proprietes=[{"nom": "Superficie", "type": "nombre"}])
    x = _ligne(cx, "Lieu", "champ:Superficie")
    assert (x["regle"], x["propre"], x["valeur"]) == ("obligatoire", "obligatoire", "nombre")
    assert _ligne(cx, "Région", "champ:Superficie")["herite_de"] == "Lieu"
    e.enregistrer_modele("Lieu", retirer=["champ:Superficie"])
    assert not [x for x in modeles.modele(cx, "Lieu")["liens"] if x["lien"] == "champ:Superficie"]
    with pytest.raises(ed.ErreurEdition, match="une valeur pour « Type »"):  # des régions ont un Type
        e.enregistrer_modele("Lieu", retirer=["champ:Type"])
    with pytest.raises(ed.ErreurEdition, match="ne déclare pas lui-même"):  # déclarée sur Lieu
        e.enregistrer_modele("Région", retirer=["champ:Type"])
    with pytest.raises(ed.ErreurEdition, match="seule une propriété"):
        e.enregistrer_modele("Lieu", retirer=["Géographie:Élément parent"])


def test_une_famille_garde_ses_dates(cx):
    e = ed.Edition(cx, "Kothor")
    with pytest.raises(ed.ErreurEdition, match="famille Entité"):  # une entité est datée par ses événements
        e.creer_champ("Faction", "début", "date")
    with pytest.raises(ed.ErreurEdition, match="famille Événement"):  # un événement n'a qu'une date
        e.creer_champ("Événement", "fin", "date")


def test_fondre_garde_les_proprietes(cx):
    e = ed.Edition(cx, "Claude")
    e.creer_champ("Région", "superficie", "nombre")
    b = masse.fondre_modeles(e, ["Région", "Macro-région"], "Territoire", appliquer=True)
    assert not b.refus and "Territoire" in {t["code"] for t in modeles._types(cx).values()}
    assert _ligne(cx, "Territoire", "champ:superficie")["regle"] == "obligatoire"


def test_api_et_ligne_de_commande(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/modeles/Lieu/enregistrer", json={"proprietes": [{"nom": "Altitude", "type": "nombre"}]})
    assert r.status_code == 200 and any(x["lien"] == "champ:Altitude" and x["regle"] == "obligatoire"
                                        for x in r.json()["liens"])
    r = client.post("/api/modeles/Lieu/enregistrer", json={"retirer": ["champ:Altitude"]})
    assert r.status_code == 200 and not any(x["lien"] == "champ:Altitude" for x in r.json()["liens"])
    client.post("/api/modeles/Lieu/enregistrer", json={"proprietes": [{"nom": "Climat", "type": "texte"}]})
    lancer = lambda *x: subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(base), *x],
                                       capture_output=True, text=True, check=False)
    assert lancer("modele", "Lieu", "--retirer-propriete", "Climat").returncode == 0
    assert "champ:Climat" not in lancer("modele", "Lieu").stdout
    r = lancer("modele", "Lieu", "--retirer-propriete", "Type")
    assert r.returncode != 0 and "une valeur pour « Type »" in r.stderr


SRC = ICI.parent / "interface" / "src"


def _js(corps: str):
    import shutil
    if not shutil.which("node"):
        pytest.skip("node absent")
    script = f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});" + corps
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    return json.loads(sortie.stdout)


def test_ecran_couleurs_et_blocs_d_une_propriete():
    champ = {"lien": "champ:Type", "nature": "champ", "code": "Type", "libelle": "Type", "regle": "obligatoire"}
    r = _js(f"const p = {json.dumps(champ)};"
            "console.log(JSON.stringify([m.provenance({...p, propre: 'obligatoire'}, true),"
            " m.provenance({...p, propre: 'obligatoire'}, false), m.provenance({...p, propre: null}, true),"
            " m.provenance({...p, verrouillee: 'Événement'}, false), m.provenance({...p, verrouillee: 'Événement'}, true),"
            " m.deposable({...p, propre: 'obligatoire'}, 'facultatif'),"
            " m.aAjouter([{...p, fiches: 0, defauts: 0, regle: 'facultatif', propre: null}], [], '', 'obligatoire').length]));")
    assert r == ["propre", "propre", "heritee", "famille", "heritee", False, 0]


def test_ecran_nouvelle_propriete_et_retrait_en_attente():
    m_ = {"fiches": 741, "parent": "Entité", "liens": [
        {"lien": "champ:Type", "nature": "champ", "code": "Type", "libelle": "Type", "regle": "obligatoire",
         "propre": "obligatoire", "fiches": 77}], "encart": {"lignes": []}, "ordre": {"cles": []}}
    r = _js(f"const M = {json.dumps(m_, ensure_ascii=False)};"
            "let a = m.attenteVide();"
            "const double = m.noterNouvelle(a, M.liens, 'type', 'texte').erreur;"
            "a = m.noterNouvelle(a, M.liens, 'Superficie', 'nombre').attente;"
            "const v = m.appliquerAttente(M, a);"
            "const n = v.liens.find((p) => p.lien === 'champ:Superficie');"
            "const b = m.noterRetrait(a, M.liens[0]);"
            "console.log(JSON.stringify([double, n.regle, n.nouvelle, m.provenance(n, true), m.resumeAttente(b),"
            " m.corpsEnregistrement(b), m.appliquerAttente(M, b).liens.map((p) => p.lien),"
            " m.noterRetrait(a, n).proprietes, m.nombreEnAttente(b)]));")
    assert r[0] == "Le modèle a déjà une propriété « type » : choisir un autre nom."
    assert r[1:4] == ["obligatoire", True, "propre"]
    assert r[4] == ["1 propriété ajoutée", "1 propriété retirée"]
    assert r[5] == {"regles": {}, "proprietes": [{"nom": "Superficie", "type": "nombre"}], "retirer": ["champ:Type"]}
    assert r[6] == ["champ:Superficie"] and r[7] == [] and r[8] == 2


def test_ecran_deux_boutons_et_plus_de_retour_sur_une_ligne():
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    # une seule liste (Kothor, 18/12) : un seul bouton, le type « fiches » remplace « + Ajouter un modèle lié »
    assert "+ Ajouter une propriété</button>" in page and "+ Ajouter un modèle lié</button>" not in page
    assert '<option value="fiches">fiches</option>' in page
    assert "Annuler ce changement (garder la règle enregistrée)" not in page and "Revenir à la règle de" not in page
