"""Valeurs calculées de l'encart (ƒ) : une ligne prend une ou plusieurs entrées (propriétés du modèle, jamais
une interdite ; si absente : cacher, « à remplir » ou un texte) et une formule (petite langue sûre, lue sans
eval) ou un calcul écrit en code (âge). Les lignes d'avant (Naissance, Durée, Dates…) ont une formule
équivalente qui donne le même rendu."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent import formules, modeles
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.edition import objets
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


def _age(cx, e, entrees=None, code="age", libelle="Âge"):
    calc = {"entrees": entrees or [_entree("Naissance", NAISSANCE), _entree("Mort", MORT)], "code": "âge"}
    e.creer_valeur(code, "calcul", libelle, calc)


def test_une_valeur_calculee_est_une_valeur_partagee(cx):
    """La formule est rangée dans la valeur (valeur_def), une fois ; l'encart d'un modèle la montre par sa clé."""
    e = ed.Edition(cx, auteur="test")
    _age(cx, e)
    e.regler_encart("Personnage", [{"cle": NAISSANCE}, {"cle": "valeur:age"}])
    f = ed.fiche(cx, ed.resoudre(cx, PERSO))
    age = next(x for x in f["encart"] if x["libelle"] == "Âge")  # nom général de la valeur
    assert age["valeurs"] == [[{"texte": "45 ou 46 ans"}]]
    lignes = modeles.encart_du_modele(cx, "Personnage")["lignes"]
    assert lignes[1]["cle"] == "valeur:age" and lignes[1]["valeur"] == "age" and lignes[1]["calcul"]["code"] == "âge"
    # la changer la change dans tous les modèles qui la montrent
    e.regler_calcul("age", {"entrees": [], "formule": "fiche.nom"}, "Nom")
    f = ed.fiche(cx, ed.resoudre(cx, PERSO))
    assert next(x for x in f["encart"] if x["libelle"] == "Nom")["valeurs"][0][0]["texte"] == PERSO
    page = objets.valeur(cx, "age")
    assert page["type"] == "calcul" and page["encarts"] == ["Personnage"] and page["calcul"]["formule"] == "fiche.nom"
    assert next(v for v in objets.lister_valeurs(cx) if v["code"] == "age")["modeles"] == 1


def test_refus(cx):
    e = ed.Edition(cx, auteur="test")
    with pytest.raises(ErreurEdition):  # valeur inconnue
        e.regler_encart("Personnage", [{"cle": "valeur:rien"}])
    with pytest.raises(ErreurEdition):  # formule à revoir
        e.creer_valeur("x", "calcul", "X", {"entrees": [], "formule": "fiche.("})
    with pytest.raises(ErreurEdition):  # une valeur saisie n'a pas de calcul, une calculée en a un
        e.creer_valeur("y", "texte", "Y", {"entrees": [], "formule": "fiche.nom"})
    with pytest.raises(ErreurEdition):
        e.creer_valeur("y", "calcul", "Y")
    e.creer_valeur("c", "calcul", "C", {"entrees": [_entree("C", "Personnages:Culture")], "formule": "C"})
    with pytest.raises(ErreurEdition):  # elle ne se lit pas elle-même
        e.regler_calcul("c", {"entrees": [_entree("C", "valeur:c")], "formule": "C"})
    with pytest.raises(ErreurEdition):  # une valeur saisie ne prend pas de calcul
        e.creer_valeur("z", "texte", "Z")
        e.regler_calcul("z", {"entrees": [], "formule": "fiche.nom"})
    e.regler_liens("Personnage", {"Personnages:Culture": "interdit"})
    with pytest.raises(ErreurEdition):  # elle lit une propriété interdite dans ce modèle : pas dans son encart
        e.regler_encart("Personnage", [{"cle": "valeur:c"}])


def test_une_valeur_en_lit_une_autre(cx):
    """Entrée « valeur:… » : chaque ligne mène à la fiche de son premier morceau (Naissance : l'événement)."""
    e = ed.Edition(cx, auteur="test")
    e.creer_valeur("naissance", "calcul", "Naissance", {"entrees": [_entree("N", NAISSANCE)],
                                                        "formule": 'ou(N.date, "?") · garder(N.lieu, 2)'})
    e.creer_valeur("mort", "calcul", "Mort", {"entrees": [_entree("M", MORT)], "formule": "M.date"})
    calc = {"entrees": [_entree("N", "valeur:naissance"), _entree("M", "valeur:mort")],
            "formule": "durée(N.date, M.date) · N.lieu"}
    assert _calc(cx, calc) == [["45 ou 46 ans", "Peroro de l’est"]]
    # une boucle (A lit B qui lit A) ne bloque pas : la ligne dit quoi revoir
    e.regler_calcul("naissance", {"entrees": [_entree("M", "valeur:mort")], "formule": "M"})
    e.regler_calcul("mort", {"entrees": [_entree("N", "valeur:naissance")], "formule": "N"})
    e.regler_encart("Personnage", [{"cle": "valeur:mort"}])
    ligne = ed.fiche(cx, ed.resoudre(cx, PERSO))["encart"][0]
    assert ligne["valeurs"][0][0].get("erreur") and "boucle" in ligne["valeurs"][0][0]["texte"]


def test_encarts_changes_en_valeurs_au_meme_affichage(cx):
    """``valeur --depuis-encarts`` : chaque ligne d'encart (lien, classement, Dates, Durée, Univers…) devient une
    valeur calculée partagée ; les fiches s'affichent comme avant (sauf « à remplir » d'une entrée obligatoire)."""
    avant = {o: ed.fiche(cx, o)["encart"] for (o,) in cx.execute("SELECT id FROM objet WHERE supprime_le IS NULL")}
    e = ed.Edition(cx, auteur="test")
    plan = e.encarts_en_valeurs()
    # l'échantillon n'a pas tous les liens : une ligne d'une propriété inconnue ne montrait rien, elle est retirée
    assert all("inconnu" in p["retiree"] for p in plan if p.get("retiree"))
    assert plan and cx.execute("SELECT count(*) FROM valeur_def WHERE nature='calcul'").fetchone()[0] == 0  # aperçu
    e.encarts_en_valeurs(appliquer=True)
    for (texte,) in cx.execute("SELECT encart FROM type WHERE encart IS NOT NULL"):
        assert all("valeur" in x or "champ" in x for x in json.loads(texte))
    a_remplir = [[{"texte": "à remplir", "a_remplir": True}]]
    for o, lignes in avant.items():
        apres = [(x["libelle"], x["valeurs"], x["cache"]) for x in ed.fiche(cx, o)["encart"] if x["valeurs"] != a_remplir]
        assert [(x["libelle"], x["valeurs"], x["cache"]) for x in lignes] == apres, o
    assert e.encarts_en_valeurs() == []  # déjà fait : rien à changer
    plan = [p for p in plan if not p.get("retiree")]
    # une même ligne dans plusieurs modèles = une seule valeur
    assert sum(p["valeur"] == "univers" for p in plan) == sum(p["ligne"] == "Univers" for p in plan) > 1


def test_valeur_calculee_rangee_dans_les_catalogues(cx, tmp_path):
    from omnipotent import donnees
    _age(cx, ed.Edition(cx, auteur="test"))
    donnees.ecrire(cx, tmp_path / "d")
    relue = donnees.lire(tmp_path / "d")
    assert formules.definition(relue, "age") == ("Âge", formules.definition(cx, "age")[1])


def test_commande_valeur(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))

    def lancer(*args):
        r = subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(base), "--donnees",
                            str(tmp_path / "rien"), *args], capture_output=True, text=True, check=False)
        assert r.returncode == 0, r.stderr
        return r.stdout
    sortie = lancer("valeur", "age", "--creer", "calcul", "--libelle", "Âge", "--entree", f"Naissance={NAISSANCE}",
                    "--entree", f"Mort={MORT}=remplir", "--code-calcul", "âge")
    assert "Valeur créée" in sortie and "entrée Mort = Personnages:Mort (si absente : remplir)" in sortie
    assert "formule : Naissance.date" in lancer("valeur", "age", "--formule", "Naissance.date")
    assert "Rien n'est écrit" in lancer("valeur", "--depuis-encarts")
    assert "Écrit" in lancer("valeur", "--depuis-encarts", "--appliquer")


def test_api_valeurs_calculees_apercu_et_aide(tmp_path):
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
    r = client.post("/api/valeurs", json={"calcul": calc, "libelle": "Âge à la mort"})
    assert r.status_code == 200, r.text
    assert r.json()["code"] == "âge-à-la-mort" and r.json()["type"] == "calcul"
    r = client.post("/api/valeurs/âge-à-la-mort/calcul", json={"calcul": {"entrees": [], "formule": "fiche.("}})
    assert r.status_code == 400
    r = client.post("/api/valeurs", json={"calcul": calc, "libelle": "Âge à la mort"})
    assert r.json()["code"] == "âge-à-la-mort-2"  # nom déjà pris : code suivant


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
