"""Valeurs calculées de l'encart (ƒ) : une ligne prend une ou plusieurs entrées (propriétés du modèle, jamais
une interdite ; si absente : cacher, « à remplir » ou un texte) et une formule (petite langue sûre, lue sans
eval) ou un calcul écrit en code (âge). Les lignes d'avant (Naissance, Durée, Dates…) ont une formule
équivalente qui donne le même rendu."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent import formules, modeles
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.edition.commun import ErreurEdition
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"
PERSO = "Talike Panipo"  # personnage inventé de l'échantillon (né 1888-11-07, mort 1934)
NAISSANCE, MORT = "Personnages:Naissance", "Personnages:Mort"


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _entree(nom, cle, absente="cacher"):
    return {"nom": nom, "cle": cle, "absente": absente}


def _calc(cx, calcul, perso=PERSO, obligatoires=frozenset()):
    o = ed.resoudre(cx, perso)
    r = formules.calculer(cx, o, ed.fiche(cx, o), formules.verifier(cx, calcul), set(obligatoires))
    return None if r is None else [[m["texte"] for m in ligne] for ligne in r]


def test_formules_mal_ecrites_refusees(cx):
    for mauvaise in ["N.date ·", "inconnue(N.date)", "X.date", '"pas fini', "garder(N.lieu)", ""]:
        with pytest.raises(formules.ErreurFormule):
            formules.verifier(cx, {"entrees": [_entree("N", NAISSANCE)], "formule": mauvaise})
    with pytest.raises(formules.ErreurFormule):  # calcul en code inconnu
        formules.verifier(cx, {"entrees": [_entree("N", NAISSANCE)], "code": "rm -rf"})
    with pytest.raises(formules.ErreurFormule):  # propriété qui n'existe pas
        formules.verifier(cx, {"entrees": [_entree("N", "Rien:Du tout")], "formule": "N.date"})
    with pytest.raises(formules.ErreurFormule):  # « si absente » inconnu
        formules.verifier(cx, {"entrees": [_entree("N", NAISSANCE, "exploser")], "formule": "N.date"})


def test_formules_et_fonctions(cx):
    n = [_entree("N", NAISSANCE)]
    assert _calc(cx, {"entrees": n, "formule": "N.date · garder(N.lieu, 2)"}) == [["1888-11-07", "Peroro de l’est"]]
    assert _calc(cx, {"entrees": n, "formule": "année(N.date)"}) == [["1888"]]
    assert _calc(cx, {"entrees": [], "formule": "fiche.nom"}) == [[PERSO]]
    c = [_entree("C", "Personnages:Culture")]  # une ligne par culture
    assert _calc(cx, {"entrees": c, "formule": "C"}) == [["Memicakem"], ["Mafemuton"], ["Redopulil"]]
    assert _calc(cx, {"entrees": c, "formule": "compte(C)"}) == [["3"]]
    assert _calc(cx, {"entrees": c, "formule": "premier(C)"}) == [["Memicakem"]]
    assert _calc(cx, {"entrees": c, "formule": "C", "forme": "compte"}) == [["3"]]
    o = ed.resoudre(cx, PERSO)
    joint = formules.calculer(cx, o, ed.fiche(cx, o), formules.verifier(
        cx, {"entrees": c, "formule": 'joindre(C, ", ")'}))
    assert [[(m["texte"], m.get("apres")) for m in ligne] for ligne in joint] == [
        [("Memicakem", ", "), ("Mafemuton", ", "), ("Redopulil", None)]]
    assert _calc(cx, {"entrees": [], "formule": "fiche.Culture"}) == [["Memicakem", "Mafemuton", "Redopulil"]]
    assert _calc(cx, {"entrees": [], "formule": 'si(fiche.Espèce, "a une espèce", "aucune")'}) == [["a une espèce"]]


def test_age_calcule_en_code(cx):
    entrees = [_entree("Naissance", NAISSANCE), _entree("Mort", MORT)]
    assert _calc(cx, {"entrees": entrees, "code": "âge"}) == [["45 ou 46 ans"]]
    assert [c["nom"] for c in formules.aide()["codes"]] == ["âge"]


def test_entree_absente_cacher_texte_ou_a_remplir(cx):
    e = ed.Edition(cx, auteur="test")
    o = ed.resoudre(cx, PERSO)
    naissance = formules.lignes_propriete(cx, o, NAISSANCE)[0].fiche
    e.delier(o, NAISSANCE, naissance)
    assert not formules.lignes_propriete(cx, o, NAISSANCE)
    calc = {"entrees": [_entree("N", NAISSANCE)], "formule": "N.date"}
    assert _calc(cx, calc) is None  # cacher : pas de ligne
    calc["entrees"] = [_entree("N", NAISSANCE, "texte:inconnue")]
    assert _calc(cx, calc) == [["inconnue"]]
    calc["entrees"] = [_entree("N", NAISSANCE, "remplir")]
    assert _calc(cx, calc) == [["à remplir"]]
    calc["entrees"] = [_entree("N", NAISSANCE)]  # obligatoire dans le modèle : toujours « à remplir »
    assert _calc(cx, calc, obligatoires={NAISSANCE}) == [["à remplir"]]


def test_lignes_d_avant_ont_une_formule_equivalente_au_meme_rendu(cx):
    lignes = {l["cle"]: l for l in modeles.encart_du_modele(cx, "Personnage")["lignes"]}
    assert lignes[NAISSANCE]["equivalent"]["formule"] == 'ou(Naissance.date, "date inconnue") · garder(Naissance.lieu, 2)'
    assert lignes["sorte:duree"]["equivalent"]["formule"] == "durée(fiche.début, fiche.fin)"
    assert lignes["Personnages:Culture"].get("equivalent") is None  # montrée telle quelle
    for (o,) in cx.execute("SELECT id FROM objet WHERE type_id = (SELECT id FROM type WHERE code='Personnage')"):
        f = ed.fiche(cx, o)
        avant = {e["libelle"]: e["valeurs"] for e in f["encart"]}
        for cle in (NAISSANCE, MORT):
            r = formules.calculer(cx, o, f, lignes[cle]["equivalent"], set())
            lib = lignes[cle]["libelle"]
            assert (r or None) == (avant.get(lib) or None), (f["nom"], lib)


def test_enregistrer_une_valeur_calculee_dans_l_encart(cx):
    e = ed.Edition(cx, auteur="test")
    calc = {"entrees": [_entree("Naissance", NAISSANCE), _entree("Mort", MORT)], "code": "âge", "forme": "auto"}
    e.regler_encart("Personnage", [{"cle": NAISSANCE}, {"cle": "calcul:f1", "libelle": "Âge", "calcul": calc}])
    f = ed.fiche(cx, ed.resoudre(cx, PERSO))
    age = next(x for x in f["encart"] if x["libelle"] == "Âge")
    assert age["valeurs"] == [[{"texte": "45 ou 46 ans"}]]
    lignes = modeles.encart_du_modele(cx, "Personnage")["lignes"]
    assert lignes[1]["cle"] == "calcul:f1" and lignes[1]["calcul"]["code"] == "âge"
    with pytest.raises(ErreurEdition):  # identifiant mal formé
        e.regler_encart("Personnage", [{"cle": "calcul:pas bon !", "calcul": calc}])
    with pytest.raises(ErreurEdition):  # formule à revoir
        e.regler_encart("Personnage", [{"cle": "calcul:f2", "calcul": {"entrees": [], "formule": "fiche.("}}])
    e.regler_liens("Personnage", {"Personnages:Culture": "interdit"})
    with pytest.raises(ErreurEdition):  # une entrée ne peut pas être une propriété interdite
        e.regler_encart("Personnage", [{"cle": "calcul:f3", "calcul": {
            "entrees": [_entree("C", "Personnages:Culture")], "formule": "C"}}])


def test_api_apercu_et_aide(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    client = TestClient(creer_app(base, auteur="Kothor"))
    calc = {"entrees": [_entree("Naissance", NAISSANCE), _entree("Mort", MORT)], "code": "âge", "forme": "auto"}
    r = client.post("/api/modeles/Personnage/calcul/apercu", json={"calcul": calc})
    assert r.status_code == 200, r.text
    assert any(x["nom"] == PERSO and x["valeurs"] == [[{"texte": "45 ou 46 ans"}]] for x in r.json()["fiches"])
    r = client.post("/api/modeles/Personnage/calcul/apercu", json={"calcul": {"entrees": [], "formule": "fiche.("}})
    assert r.status_code == 200 and r.json()["erreur"] and r.json()["fiches"] == []  # dit quoi revoir
    aide = client.get("/api/formules/aide").json()
    assert "durée" in str(aide["fonctions"]) and "âge" in str(aide["codes"])


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_reglage_dans_l_ecran_des_modeles():
    script = (f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              "const C = {entrees: [], formule: 'fiche.nom', forme: 'auto'};"
              "let L = [{cle: 'a', libelle: 'A'}, {cle: 'b', libelle: 'B', equivalent: {formule: 'x'}}];"
              "const r = [m.estCalculee(L[0]), m.estCalculee(L[1])];"
              "L = m.poserCalcul(L, -1, 'Nom', C, 2); r.push(L.map((l) => l.cle).join(','));"
              "L = m.poserCalcul(L, 1, 'Bis', C, null); r.push(L.map((l) => l.cle).join(','));"
              "r.push(m.lignesAEnvoyer(L)[2]); console.log(JSON.stringify(r));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(sortie.stdout) == [False, True, "a,b,calcul:f1", "a,calcul:f2,calcul:f1",
                                         {"cle": "calcul:f1", "libelle": "Nom", "calcul": {
                                             "entrees": [], "formule": "fiche.nom", "forme": "auto"}, "max": 2}]
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "+ Ajouter une valeur calculée" in page and "ƒ" in page
    reglage = (SRC / "Calcul.svelte").read_text(encoding="utf-8")
    for texte in ("⤢ Agrandir", "⤡ Réduire", "▴ Réduire", "← Retour au modèle", "+ Ajouter une entrée"):
        assert texte in reglage, texte
