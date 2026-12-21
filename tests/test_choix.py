"""Propriété « choix » (Kothor, 21/12, PR 9 du chantier « tout devient propriété ») : une liste d'options définie sur
le modèle ; une fiche en choisit une, ou plusieurs (« 0 ou plus », « 1 ou plus ») ; une propriété texte dont les
valeurs sont en fait une liste devient un choix (ou une case à cocher pour Yes / No)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import modeles
from omnipotent.base import ouvrir
from omnipotent.edition.proprietes import de_la_fiche
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"
OPTIONS = ["Région", "Macro-région", "Île"]


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _factions(cx, n=2):
    return [o for (o,) in cx.execute("SELECT id FROM objet WHERE type_id = 'type:Faction' AND supprime_le IS NULL "
                                     "ORDER BY id LIMIT ?", (n,))]


def _declarer(cx, nombre="0+"):
    ed.Edition(cx, "Claude").enregistrer_modele("Faction", proprietes=[
        {"nom": "Forme", "type": "choix", "nombre": nombre, "options": OPTIONS}])


def _ligne(cx, cle="champ:Forme"):
    return next(x for x in modeles.modele(cx, "Faction")["liens"] if x["lien"] == cle)


def test_declarer_un_choix_et_le_lire_sur_le_modele_et_la_fiche(cx):
    _declarer(cx)
    x = _ligne(cx)
    assert (x["valeur"], x["options"], x["multiple"], x["regle"]) == ("choix", OPTIONS, True, "facultatif")
    o = _factions(cx, 1)[0]
    ed.Edition(cx, "Claude").modifier(o, champs={"Forme": "île, région"})
    p = next(p for p in de_la_fiche(cx, o, ed.fiche(cx, o)) if p.get("code") == "Forme")
    assert (p["type"], p["options"], p["multiple"], p["nombre"], p["valeur"]) == (
        "choix", OPTIONS, True, "0+", "Région, Île")  # écrite comme dans la liste, dans son ordre
    assert _ligne(cx)["options_fiches"] == {"Région": 1, "Île": 1}


def test_une_valeur_hors_de_la_liste_ou_trop_d_options_est_refusee(cx):
    _declarer(cx, nombre="1")
    o = _factions(cx, 1)[0]
    e = ed.Edition(cx, "Claude")
    with pytest.raises(ed.ErreurEdition, match="n'est pas une option"):
        e.modifier(o, champs={"Forme": "Plaine"})
    with pytest.raises(ed.ErreurEdition, match="une seule option"):
        e.modifier(o, champs={"Forme": "Région, Île"})
    e.modifier(o, champs={"Forme": "macro-RÉGION"})
    assert [c["valeur"] for c in ed.fiche(cx, o)["champs"] if c["champ"] == "Forme"] == ["Macro-région"]


def test_les_options_se_reglent_sur_le_modele_sans_perdre_de_valeur(cx):
    _declarer(cx)
    a, b = _factions(cx)
    e = ed.Edition(cx, "Claude")
    e.modifier(a, champs={"Forme": "Région, Île"})
    with pytest.raises(ed.ErreurEdition, match="1 fiche a choisi « Île »"):
        e.enregistrer_modele("Faction", choix={"champ:Forme": {"options": ["Région", "Macro-région"]}})
    with pytest.raises(ed.ErreurEdition, match="plusieurs options"):
        e.enregistrer_modele("Faction", regles={"champ:Forme": "facultatif"},
                             choix={"champ:Forme": {"multiple": False}})
    e.enregistrer_modele("Faction", choix={"champ:Forme": {"options": ["Île", "Région", "Ville"]}})
    assert _ligne(cx)["options"] == ["Île", "Région", "Ville"]
    e.modifier(b, champs={"Forme": "Ville"})
    with pytest.raises(ed.ErreurEdition, match="ne peut pas contenir de virgule"):
        e.enregistrer_modele("Faction", choix={"champ:Forme": {"options": ["Île", "Région", "Ville", "A, B"]}})
    dernier = json.loads(cx.execute("SELECT apres FROM historique WHERE ligne_id = ? ORDER BY id DESC",
                                    (modeles._type_id(cx, "Faction"),)).fetchone()[0])
    assert dernier["choix"] == {"Forme": [["Île", "Région", "Ville"], True]}


def test_convertir_une_propriete_texte_en_choix(cx):
    a, b = _factions(cx)
    e = ed.Edition(cx, "Claude")
    e.creer_champ("Faction", "Sortes", "texte")
    e.modifier(a, champs={"Sortes": "Parti, Syndicat"})
    e.modifier(b, champs={"Sortes": "syndicat"})
    avant = cx.execute("SELECT count(*) FROM historique").fetchone()[0]
    apercu = e.convertir_propriete("Faction", "Sortes", "choix multiple")
    assert [o["option"] for o in apercu["options"]] == ["Syndicat", "Parti"]  # les plus fréquentes d'abord
    assert cx.execute("SELECT nature FROM champ WHERE code = 'Sortes'").fetchone()[0] == "texte"  # aperçu
    bilan = e.convertir_propriete("Faction", "Sortes", "choix multiple", appliquer=True)
    assert len(bilan["fiches_changees"]) == 2  # « Syndicat, Parti » : l'ordre de la liste ; « syndicat » : sa casse
    assert _ligne(cx, "champ:Sortes")["options"] == ["Syndicat", "Parti"]
    assert cx.execute("SELECT count(*) FROM historique").fetchone()[0] == avant + 3  # 2 fiches et le modèle
    e.creer_champ("Faction", "Novice", "texte")
    e.modifier(a, champs={"Novice": "Yes"})
    e.modifier(b, champs={"Novice": "No"})
    e.convertir_propriete("Faction", "Novice", "booléen", appliquer=True)
    assert [c["valeur"] for o in (a, b) for c in ed.fiche(cx, o)["champs"] if c["champ"] == "Novice"] == ["oui"]
    with pytest.raises(ed.ErreurEdition, match="pas texte"):
        e.convertir_propriete("Faction", "Novice", "choix")


def test_l_encart_montre_les_options_en_pastilles(cx):
    _declarer(cx)
    o = _factions(cx, 1)[0]
    e = ed.Edition(cx, "Claude")
    e.modifier(o, champs={"Forme": "Région, Île"})
    e.regler_encart("Faction", ["champ:Forme"])
    ligne = next(x for x in ed.fiche(cx, o)["encart"] if x["libelle"] == "Forme")
    assert ligne["valeurs"] == [[{"texte": "Région", "option": True}, {"texte": "Île", "option": True}]]


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_ecran_choix():
    script = (f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              "const p = {lien: 'champ:Type', nature: 'champ', code: 'Type', valeur: 'choix', declaree: true,"
              " options: ['Région', 'Île'], multiple: false, regle: 'facultatif'};"
              "const h = {...p, declaree: false};"
              "let a = m.attenteVide();"
              "const vue = (a) => m.appliquerAttente({liens: [p], encart: {lignes: []}}, a).liens[0];"
              "a = m.noterChoix(a, vue(a), {options: ['Région', 'Île', 'Ville']});"
              "a = m.noterNombre(a, vue(a), '0+');"
              "const b = m.noterChoix(a, vue(a), {options: ['Région', 'Île'], multiple: false});"
              "console.log(JSON.stringify([m.choixNombre(p), m.choixNombre(h), m.nombreDe(vue(a)),"
              " m.corpsEnregistrement(a).choix, m.nombreEnAttente(b), m.refusOption(p, 'île'),"
              " m.refusOption(p, 'A, B'), m.typeLigne(p).texte]));")
    r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(r.stdout) == [
        ["0-1", "1", "0+", "1+"], ["0-1", "1"], "0+",
        {"champ:Type": {"options": ["Région", "Île", "Ville"], "multiple": True}}, 1,
        "« île » est déjà une option.", "Une option ne contient pas de virgule (elle sépare les options choisies).",
        "choix"]
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "+ option" in page and "retirerOption" in page
    fiche = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert 'nature === "choix"' in fiche and "seg.option" in fiche
