"""Modèles en arbre : un seul élément « modèle » (le type de fiche), rangé en arbre, qui hérite des propriétés
de son parent. Une propriété est un classement (un axe), un champ ou un lien ; chacune est obligatoire,
facultative ou interdite.

- les règles de classement et de champ sont signalées comme celles des liens (fiches en défaut), héritées par
  les sous-modèles, rangées dans un catalogue, inscrites dans l'historique, et un classement ou un champ
  interdit est refusé ;
- on crée un sous-modèle et on range un modèle sous un autre (jamais sous lui-même) ;
- les termes d'un axe qui disent ce qu'est une fiche (sortes d'événement…) deviennent des sous-modèles, et les
  fiches y passent ;
- une naissance, devenue sous-modèle d'Événement, reste ponctuelle pour le calcul de la divergence."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import divergence, donnees, modeles
from omnipotent import edition as ed
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"
NAISSANCE = "12b32f4c-f777-5389-a3f7-0780017c8922"  # « Naissance de Panipo », sorte Naissance, Événement ponctuel
REGION = "008c6949-2c87-543b-b51e-565d8c87ee91"
FORMES = "Événement ponctuel,Événement imprécis,Événement prolongé"


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _prop(m, cle):
    return next(x for x in m["liens"] if x["lien"] == cle)


def test_classement_et_champ_sont_des_proprietes_du_modele(cx):
    m = modeles.modele(cx, "Événement")
    sorte, fin = _prop(m, "axe:sorte"), _prop(m, "champ:fin")
    assert (sorte["nature"], sorte["regle"], sorte["fiches"]) == ("classement", "facultatif", 10)
    assert (fin["nature"], fin["fiches"], fin["sans"]) == ("champ", 4, 6)
    assert _prop(m, "Histoire:Géographie")["nature"] == "lien"
    assert not any(x["lien"] == "champ:url" for x in m["liens"])  # champ d'un autre modèle (Source)


def test_regles_heritees_et_fiches_en_defaut(cx):
    ed.Edition(cx, "Kothor").regler_liens("Événement", {"Histoire:Personnages": "obligatoire", "axe:sorte": "interdit"})
    m = modeles.modele(cx, "Événement prolongé")
    pers = _prop(m, "Histoire:Personnages")
    assert (pers["regle"], pers["herite_de"], pers["propre"]) == ("obligatoire", "Événement", None)
    tout = modeles.modele(cx, "Événement")
    assert _prop(tout, "Histoire:Personnages")["defauts"] == 8 and _prop(tout, "axe:sorte")["defauts"] == 10
    assert modeles.fiches_en_defaut(cx, "Événement", "Histoire:Personnages")["total"] == 8
    assert modeles.fiches_lien(cx, "Événement", "axe:sorte", avec=True)["total"] == 10
    assert modeles.fiches_lien(cx, "Événement", "Histoire:Personnages", avec=False)["total"] == 8
    # la famille Événement interdit une date de fin : les 4 fiches qui en ont une sont en défaut
    fin = _prop(tout, "champ:fin")
    assert (fin["regle"], fin["verrouillee"], fin["propre"], fin["defauts"]) == ("interdit", "Événement", None, 4)


def test_classement_ou_champ_interdit_refuse(cx):
    e = ed.Edition(cx, "Kothor")
    e.regler_liens("Lieu", {"axe:sorte": "interdit"})
    with pytest.raises(modeles.ErreurModele, match="classement « sorte » interdit"):
        e.modifier(REGION, classer=["sorte:Naissance"])
    with pytest.raises(ed.ErreurEdition, match="toujours obligatoire"):  # une propriété n'est jamais interdite
        e.regler_liens("Lieu", {"champ:Type": "interdit"})
    with pytest.raises(modeles.ErreurModele):
        e.creer("Région", "Région classée", classements=["sorte:Mort"])
    e.modifier(NAISSANCE, classer=["sorte:Mort"])  # rien d'interdit pour un événement


def test_regles_dans_le_catalogue_et_l_historique(cx, tmp_path):
    ed.Edition(cx, "Kothor").regler_liens("Lieu", {"axe:sorte": "interdit", "champ:Type": "obligatoire"})
    resume = ed.historique(cx, "type:Lieu")[0]["resume"]
    assert "règle « classement Sorte » : interdit" in resume  # une propriété : obligatoire sans rien écrire
    assert "regle_propriete" in donnees.CATALOGUES
    donnees.ecrire(cx, tmp_path)
    lignes = (tmp_path / "catalogues" / "regle_propriete.jsonl").read_text(encoding="utf-8").splitlines()
    assert {json.loads(x)["code"] for x in lignes} == {"sorte"}
    relue = donnees.lire(tmp_path, tmp_path / "relue.db")
    assert modeles.regle(relue, "Région", "axe:sorte") == "interdit"
    with pytest.raises(ed.ErreurEdition, match="axe inconnu"):
        ed.Edition(cx, "Kothor").regler_liens("Lieu", {"axe:inexistant": "interdit"})


def test_creer_et_ranger_un_modele(cx):
    e = ed.Edition(cx, "Kothor")
    e.regler_liens("Événement", {"champ:début": "obligatoire"})
    e.creer_modele("Venue au monde", "Événement")
    m = modeles.modele(cx, "Venue au monde")
    assert m["parent"] == "Événement" and _prop(m, "champ:début")["herite_de"] == "Événement"
    assert "Venue au monde" in modeles.modele(cx, "Événement")["sous_types"]
    with pytest.raises(ed.ErreurEdition, match="existe déjà"):
        e.creer_modele("naissance", "Événement")
    e.deplacer_modele("Venue au monde", "Événement ponctuel")
    assert modeles.modele(cx, "Venue au monde")["ascendance"] == ["Venue au monde", "Événement ponctuel", "Événement"]
    assert "sous-modèle de : Événement ponctuel" in ed.historique(cx, "type:Venue au monde")[0]["resume"]
    with pytest.raises(ed.ErreurEdition, match="sous-modèles"):
        e.deplacer_modele("Événement", "Venue au monde")
    e.deplacer_modele("Venue au monde", None)
    assert modeles.modele(cx, "Venue au monde")["parent"] is None


def test_les_sortes_deviennent_des_sous_modeles(cx):
    e = ed.Edition(cx, "Claude")
    bilan = e.reprendre_axe("sorte", "Événement", FORMES.split(","), ["Autre"])
    assert bilan["total_deplacees"] == 8 and bilan["fiches_deplacees"]["Insurrection ou révolution"] == 2
    assert bilan["autres_modeles"] == {"Période": 1} and bilan["termes_gardes"] == {"Autre": 1}
    assert {m["modele"] for m in bilan["modeles_crees"]} >= {"Naissance", "Mort", "Guerre"}
    assert all(m["parent"] == "Événement" for m in bilan["modeles_crees"])
    assert cx.execute("SELECT count(*) FROM type WHERE code='Naissance'").fetchone()[0] == 0  # rien d'écrit
    e.reprendre_axe("sorte", "Événement", FORMES.split(","), ["Autre"], appliquer=True)
    assert ed.type_de(cx, NAISSANCE) == "Naissance"
    assert modeles.modele(cx, "Naissance")["parent"] == "Événement"
    restants = [r[0] for r in cx.execute("SELECT t.libelle FROM classement c JOIN terme t ON t.id = c.terme_id "
                                         "JOIN axe a ON a.id = t.axe_id WHERE a.code = 'sorte'")]
    assert sorted(restants) == ["Autre", "Hors événements réels"]  # l'« Autre », et la période (autre modèle)
    assert "Naissance" in ed.historique(cx, NAISSANCE)[0]["resume"]
    assert e.reprendre_axe("sorte", "Événement", FORMES.split(","), ["Autre"])["total_deplacees"] == 0


def test_nom_deja_pris_hors_de_l_arbre_refuse(cx):
    # modèle racine, pas sous Événement (un nom déjà pris par un tag : comme dans les données d'avant le 18/12)
    ed.Edition(cx, "Claude").creer_modele("Naissance", nom_unique=False)
    with pytest.raises(ed.ErreurEdition, match="déjà des modèles hors"):
        ed.Edition(cx, "Claude").reprendre_axe("sorte", "Événement", FORMES.split(","), ["Autre"])


def test_une_naissance_reste_ponctuelle_pour_la_divergence(cx):
    e = ed.Edition(cx, "Claude")
    e.reprendre_axe("sorte", "Événement", FORMES.split(","), ["Autre"], appliquer=True)
    e.deplacer_modele("Événement prolongé", None, famille="Entité")  # ce qui dure : famille Entité
    e.deplacer_modele("Période", "Événement prolongé", famille="Entité")
    ponctuels = divergence._types_ponctuels(cx)
    ids = {r[0]: r[1] for r in cx.execute("SELECT code, objet_id FROM type")}
    assert {ids["Naissance"], ids["Événement ponctuel"], ids["Événement imprécis"]} <= ponctuels
    assert not {ids["Période"], ids["Événement prolongé"]} & ponctuels


def test_api_creer_ranger_et_regles(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/modeles", json={"nom": "Venue au monde", "parent": "Événement"})
    assert r.status_code == 200 and r.json()["parent"] == "Événement"
    r = client.post("/api/modeles/Venue au monde/parent", json={"parent": None})
    assert r.status_code == 200 and r.json()["parent"] is None
    assert client.post("/api/modeles/Événement/parent", json={"parent": "Événement ponctuel"}).status_code == 400
    r = client.post("/api/modeles/Événement/regles", json={"regles": {"Histoire:Personnages": "obligatoire"}})
    assert _prop(r.json(), "Histoire:Personnages")["defauts"] == 8
    r = client.post("/api/modeles/Événement/regles", json={"regles": {"champ:fin": "facultatif"}})
    assert r.status_code == 400 and "verrouillée" in r.json()["detail"]  # imposée par la famille


def test_ligne_de_commande(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    lancer = lambda *x: subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(base), *x],
                                       capture_output=True, text=True, check=True).stdout
    sortie = lancer("modele", "Événement", "--reprendre-axe", "sorte", "--remplace", FORMES, "--sauf", "Autre")
    assert "8 fiches changent de modèle" in sortie and "Rien n'est écrit" in sortie
    assert "Fait." in lancer("modele", "Événement", "--reprendre-axe", "sorte", "--remplace", FORMES,
                             "--sauf", "Autre", "--appliquer")
    assert "créé sous Lieu" in lancer("modele", "Lieu", "--nouveau", "Désert")
    assert "hérite de Région" in lancer("modele", "Désert", "--deplacer", "Région")
    assert "champ:début" in lancer("modele", "Naissance", "--regle", "champ:début=obligatoire")


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_page_filtre_les_proprietes_par_nature():
    liens = [
        {"lien": "axe:univers", "nature": "classement", "code": "univers", "libelle": "Univers", "fiches": 3,
         "defauts": 0, "regle": "facultatif", "propre": None},
        {"lien": "champ:début", "nature": "champ", "code": "début", "libelle": "début", "fiches": 2, "defauts": 0,
         "regle": "facultatif", "propre": None},
        {"lien": "X:A", "code": "X:A", "libelle": "Apparition", "fiches": 1, "defauts": 0, "regle": "facultatif",
         "propre": None},
    ]
    script = (f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              f"const L = {json.dumps(liens, ensure_ascii=False)};"
              "const r = (n) => m.lignesVisibles(L, { nature: n }).lignes.map((l) => l.lien).join(',');"
              "console.log(JSON.stringify([r(''), r('classement'), r('champ'), r('lien')]));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(sortie.stdout) == ["axe:univers,champ:début,X:A", "axe:univers", "champ:début", "X:A"]


def test_ecran_des_modeles():
    """L'arbre est la barre de gauche en mode « Modèles » (ranger en glissant ; créer : « + Nouveau modèle » en haut)
    et, à droite, le modèle choisi en trois blocs (obligatoires, facultatives, interdites)."""
    arbre = (SRC / "App.svelte").read_text(encoding="utf-8")
    assert "nouveauModele" in (SRC / "NouvelObjet.svelte").read_text(encoding="utf-8") and "rangerModele" in arbre and "ondrop" in arbre and "<Modele " in arbre
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "Obligatoires" in page and "Facultatives" in page and "Interdites" in page
    assert "+ Ajouter une propriété" in page
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    assert '["modeles", "Modèles"]' in (SRC / "ChoixObjet.svelte").read_text(encoding="utf-8") and "<Modele type={modeleRegle} />" in app


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_blocs_par_regle_sans_les_proprietes_inutiles():
    def p(lien, regle, fiches=0, propre=None, defauts=0, base="", libelle=None):
        return {"lien": lien, "code": lien, "libelle": libelle or lien, "regle": regle, "fiches": fiches,
                "propre": propre, "defauts": defauts, "base": base}
    liens = [p("univers", "facultatif", 30), p("début", "obligatoire", 25, "obligatoire", 5),
             p("A1", "facultatif", 3, base="Histoire", libelle="Apparition"),
             p("A2", "facultatif", 2, base="Factions", libelle="Apparition"),
             p("jamais", "facultatif"), p("interdit-vide", "interdit", 0, "interdit"),
             p("interdit-utilise", "interdit", 4, "interdit", 4)]
    script = (f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              f"const L = {json.dumps(liens, ensure_ascii=False)};"
              "const b = m.blocs(L); const n = (c) => b[c].map((x) => x.lien + (x.precision ? '/' + x.precision : ''));"
              "console.log(JSON.stringify([n('obligatoire'), n('facultatif'), n('interdit'), b.caches,"
              " m.aAjouter(L, [], 'interdit').map((x) => x.lien), n.call(null, 'facultatif').length,"
              " m.blocs(L, ['jamais']).facultatif.map((x) => x.lien)]));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    obl, fac, inter, caches, ajout, _, avec_ajout = json.loads(sortie.stdout)
    assert obl == ["début"] and inter == ["interdit-utilise"]
    assert fac == ["univers", "A1/lien Histoire", "A2/lien Factions"]  # même nom : la nature et la base précisent
    assert caches == {"obligatoire": 0, "facultatif": 1, "interdit": 1}
    assert ajout == ["interdit-vide"] and "jamais" in avec_ajout


def test_un_sous_modele_ne_peut_que_durcir_une_regle_heritee(cx):
    """Une naissance est un événement : ce qu'Événement exige ou interdit vaut pour elle. Elle peut exiger ce
    qu'Événement laisse facultatif, pas l'inverse. Un parent qui durcit efface la règle contraire du
    sous-modèle ; un modèle rangé sous un parent plus strict en prend les règles."""
    e = ed.Edition(cx, "Kothor")
    e.creer_modele("Venue au monde", "Événement")
    e.regler_liens("Venue au monde", {"Histoire:Personnages": "interdit", "axe:sorte": "obligatoire"})  # durcir : oui
    e.regler_liens("Événement", {"Histoire:Géographie": "obligatoire"})
    with pytest.raises(ed.ErreurEdition, match="ne peut pas l'assouplir"):
        e.regler_liens("Venue au monde", {"Histoire:Géographie": "facultatif"})
    geo = _prop(modeles.modele(cx, "Venue au monde"), "Histoire:Géographie")
    assert (geo["regle"], geo["imposee"]) == ("obligatoire", "obligatoire")
    assert _prop(modeles.modele(cx, "Venue au monde"), "Histoire:Personnages")["imposee"] is None
    e.regler_liens("Événement", {"Histoire:Personnages": "obligatoire"})  # le parent durcit dans l'autre sens
    assert modeles.regle(cx, "Venue au monde", "Histoire:Personnages") == "obligatoire"
    assert "règle « Personnages » : héritée" in ed.historique(cx, "type:Venue au monde")[0]["resume"]
    e.creer_modele("Libre", famille="Événement")  # on n'hérite qu'au sein de sa famille
    e.regler_liens("Libre", {"axe:sorte": "interdit"})
    e.deplacer_modele("Libre", "Venue au monde")  # sous Naissance, la sorte est obligatoire
    assert modeles.regle(cx, "Libre", "axe:sorte") == "obligatoire"


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_glisser_une_propriete_d_un_bloc_a_l_autre():
    """Plus de boutons : on glisse la ligne dans un autre bloc, sauf vers un bloc que le parent interdit."""
    libre = {"regle": "facultatif", "imposee": None}
    imposee = {"regle": "obligatoire", "imposee": "obligatoire"}
    script = (f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              f"const L = {json.dumps(libre)}, I = {json.dumps(imposee)};"
              "console.log(JSON.stringify([m.deposable(L, 'obligatoire'), m.deposable(L, 'facultatif'),"
              " m.deposable(I, 'facultatif'), m.deposable(I, 'interdit'), m.deposable(null, 'interdit')]));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(sortie.stdout) == [True, False, False, False, False]
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "ondrop" in page and "draggable" in page and ">Fiches<" in page
    assert "Obligatoire</button>" not in page  # plus de boutons de règle


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_meme_nom_pour_un_lien_et_un_classement_precise():
    """« Culture » le lien (vers une fiche Culture) et « Culture » le classement : la nature est précisée."""
    liens = [{"lien": "axe:culture", "nature": "classement", "code": "culture", "libelle": "Culture", "regle": "facultatif",
              "fiches": 0, "propre": "facultatif", "defauts": 0, "base": ""},
             {"lien": "Personnages:Culture", "nature": "lien", "code": "Personnages:Culture", "libelle": "Culture",
              "regle": "facultatif", "fiches": 314, "propre": "facultatif", "defauts": 0, "base": "Personnages"}]
    script = (f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              f"console.log(JSON.stringify(m.blocs({json.dumps(liens, ensure_ascii=False)}).facultatif"
              ".map((x) => x.precision)));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(sortie.stdout) == ["lien Personnages", "classement"]
