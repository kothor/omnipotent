"""Mise en page de la page Modèle (Kothor, 20-21/12, fin du chantier « tout devient propriété ») : la case Type a une
seule forme (un mot gris, puis des pastilles neutres) ; une propriété calculée n'y montre que ce qu'elle lit sur la
fiche, sa formule exacte au clic ; ✎ au survol d'un nom qu'on peut renommer ; toutes les erreurs dans la barre du bas."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import modeles
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    e = ed.Edition(c, "Claude")
    e.creer_tags_de_modeles()
    e.creer_modele("Entité", famille="entite")
    e.regler_regroupe("Entité", True)
    for m in ("Faction", "Lieu", "Personnage"):
        e.deplacer_modele(m, "Entité")
    c.execute("DELETE FROM propriete_calculee")  # comme la vraie base : seulement des lignes dans l'encart
    e.convertir_liens(appliquer=True)
    return c




def _ligne(cx, modele, cle):
    return next(x for x in modeles.modele(cx, modele)["liens"] if x["lien"] == cle)


def test_un_calcul_dit_ce_qu_il_lit_et_sa_formule(cx):
    x = _ligne(cx, "Personnage", "Personnages:Lieu de naissance")
    assert (x["entrees"], x["formule"]) == (["Naissance"], "« Géographie » de la fiche mise dans « Naissance »")
    x = _ligne(cx, "Personnage", "sorte:duree")
    assert (x["entrees"], x["formule"]) == (["Naissance", "Mort"], "le nombre d'années entre « Naissance » et « Mort »")


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_case_type_une_seule_forme():
    script = (f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              "const c = {lien: 'x', nature: 'lien', sens: 'sortant', calcul: 'Mort › Géographie', calcule: true,"
              " entrees: ['Mort'], formule: 'F'};"
              "const n = {lien: 'n', nature: 'lien', sens: 'sortant', speciale_imposee: 'Entité', ou_valeur: 'date',"
              " cibles: {tags: [{id: 't', libelle: 'Événement'}]}};"
              "const o = {lien: 'champ:T', nature: 'champ', valeur: 'choix', options: ['A', 'B']};"
              "const f = (t) => [t.mot, t.pastilles, t.ou, t.formule ?? null];"
              "const v = m.typeLigne({nature: 'lien', vers: ['Espèce']});"
              "console.log(JSON.stringify([f(m.typeLigne(c)), f(m.typeLigne(n)), f(m.typeLigne(o)),"
              " f(m.typeLigne({nature: 'lien', vers: []})), v.modeles]));")
    r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(r.stdout) == [["calcul de", ["Mort"], None, "F"], ["fiches de", ["Événement"], "date", None],
                                    ["choix", ["A", "B"], None, None], ["fiches", [], None, None], ["Espèce"]]
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "formuleOuverte" in page and 'class="tag-filtre sans-x"' in page and 'class="crayon"' in page
    assert 'class="erreur refus-nom"' not in page and "{#if erreur && !m}" in page and "⚠ {refusBarre}" in page
    css = (SRC / "style.css").read_text(encoding="utf-8")
    assert ".ligne-propriete:hover button.crayon { visibility: visible; }" in css
    assert 'class="nom-propriete renommable"' in page and "<button class=\"nom-propriete" not in page  # ✎ seul
    assert "a.lien-tag { color" not in css and "déduite des fiches (des fiches" not in page  # liens orange
    assert "idsBase(p), x.cle" in page  # un 2e modèle s'ajoute au premier
    assert "underline dotted" not in css.split("case Type d'une ligne de modèle")[1]  # pas de pointillé (Kothor)


def test_plus_de_lignes_deduites(cx):
    """Kothor, 21/12 : plus de « déduite des fiches » : une propriété déclarée sans modèle visé reçoit celui de ses
    fiches (conversion) ; un lien que seuls des sous-modèles déclarent, ou le retour d'un lien sans réciproque, n'est
    plus une ligne du modèle."""
    e = ed.Edition(cx, "Claude")
    tid = modeles._type_id(cx, "Personnage")
    k = next((tr, s) for tr, s in cx.execute("SELECT type_relation_id, sens FROM regle_lien WHERE type_id = ? "
                                             "AND sens = 'sortant'", (tid,)))
    cx.execute("DELETE FROM cible_lien WHERE type_id = ? AND type_relation_id = ? AND sens = ?", (tid, *k))
    assert e.convertir_liens()["visees"]
    assert not e.convertir_liens(appliquer=True) or not e.convertir_liens()["visees"]  # relancer : rien
    for m in ("Entité", "Personnage", "Faction", "Lieu"):
        deduites = [x["lien"] for x in modeles.modele(cx, m)["liens"] if x["nature"] == "lien" and not x.get("calcule")
                    and x["fiches"] and not (x.get("propre") or x.get("herite_de") or x.get("verrouillee")
                                             or x.get("imposee") or x.get("speciale_imposee"))]
        assert deduites == [], (m, deduites)


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_un_lien_calcule_se_renomme(cx):
    """Lieu de naissance, Lieu de mort (liens calculés déclarés sur Personnage) : ✎ comme les autres (Kothor, 21/12) ;
    le calcul suit le code du lien, pas son nom."""
    p = _ligne(cx, "Personnage", "Personnages:Lieu de mort")
    assert p["calcule"]
    script = (f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              f"console.log(JSON.stringify(m.renommable({json.dumps(p)}, true)));")
    r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(r.stdout) is True
    ed.Edition(cx, "Claude").enregistrer_modele("Personnage", noms={"Personnages:Lieu de mort": "Lieu du décès"})
    p = _ligne(cx, "Personnage", "Personnages:Lieu de mort")
    assert p["libelle"] == "Lieu du décès" and p["calcule"]
