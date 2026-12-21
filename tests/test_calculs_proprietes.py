"""Calculs (Kothor, 20/12, PR 8 du chantier « tout devient propriété ») : les lignes calculées de l'encart (Âge à la
mort, Durée, Date) et les liens calculés (Lieu de naissance) deviennent des propriétés calculées du modèle, vertes ou
orange comme les autres, « calculée » dans la colonne Nombre ; une date tapée à la place de la Naissance (« ou date »)
est lue par la fiche, l'encart, la frise et les calculs ; plus de contour « durcie ici »."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import formes, modeles, proprietes_calculees
from omnipotent.base import ouvrir
from omnipotent.edition.frise import frise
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


def test_la_conversion_fait_des_lignes_calculees_des_proprietes(cx):
    assert proprietes_calculees.propres(cx, modeles._type_id(cx, "Personnage")) == {"duree": "Âge à la mort"}
    x = _ligne(cx, "Personnage", "sorte:duree")
    assert (x["nature"], x["libelle"], x["calcul"], x["declaree"]) == (
        "calcul", "Âge à la mort", "durée de Naissance à Mort", True)
    assert "calculees" not in modeles.modele(cx, "Personnage")["encart"]
    # relancer ne refait rien
    assert not ed.Edition(cx, "Claude").convertir_liens()["calculs"]


def test_un_lien_calcule_devient_une_propriete_declaree(cx):
    x = _ligne(cx, "Personnage", "Personnages:Lieu de naissance")
    assert x["calcule"] and x["propre"] == "facultatif" and x["calcul"] == "Naissance › Géographie"
    assert "Lieu de naissance" in _ligne(cx, "Personnage", "Personnages:Naissance")["sert_a"]


def test_renommer_une_propriete_calculee(cx):
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Personnage", noms={"sorte:duree": "Âge au décès"})
    assert _ligne(cx, "Personnage", "sorte:duree")["libelle"] == "Âge au décès"
    with pytest.raises(ed.ErreurEdition, match="déjà une propriété"):
        e.enregistrer_modele("Personnage", noms={"sorte:duree": "Naissance"})


def test_un_lien_dont_un_calcul_se_sert_ne_se_retire_pas(cx):
    tid = modeles._type_id(cx, "Personnage")
    e = ed.Edition(cx, "Kothor")
    e._verifier_pas_dans_un_calcul(tid, "Personnages:Culture", None)  # aucun calcul : permis
    with pytest.raises(ed.ErreurEdition, match="sert au calcul de « Lieu de naissance »"):
        e._verifier_pas_dans_un_calcul(tid, "Personnages:Naissance", None)


def test_une_date_tapee_a_la_place_de_la_naissance_est_lue(cx):
    e = ed.Edition(cx, "Kothor")
    o = e.creer("Personnage", "Personne datée")
    code = cx.execute("SELECT code FROM champ WHERE lien_id = 'rel:Personnages:Naissance'").fetchone()[0]
    e.modifier(o, champs={code: "1850-03-01"})
    f = ed.fiche(cx, o)
    assert f["periode"]["debut"] == "1850-03-01"
    naissance = next(x for x in f["encart"] if x["libelle"] == "Naissance")
    assert naissance["valeurs"] == [[{"texte": "1850-03-01", "date": True}]]
    assert frise(cx, o)["axe"]["de"] < 1851
    assert formes._tapees(cx, o, "debut") == 1


def test_une_valeur_dans_le_champ_d_un_autre_modele_rejoint_le_sien(cx):
    e = ed.Edition(cx, "Kothor")
    o = e.creer("Personnage", "Personne mal rangée")
    code = cx.execute("SELECT code FROM champ WHERE lien_id = 'rel:Personnages:Naissance'").fetchone()[0]
    e.modifier(o, champs={code: "1850-03-01"})
    autre = cx.execute("SELECT objet_id FROM type WHERE code = 'Faction'").fetchone()[0]
    cx.execute("INSERT INTO champ (id, type_id, code, libelle, nature) VALUES ('champ:x', ?, ?, ?, 'date')",
               (autre, code, code))
    cx.execute("UPDATE valeur SET champ_id = 'champ:x' WHERE objet_id = ?", (o,))
    assert e.convertir_liens(appliquer=True)["valeurs_rangees"] == 1
    assert ed.fiche(cx, o)["periode"]["debut"] == "1850-03-01"


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_ecran_calculee_et_plus_de_contour():
    script = (f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              "const c = {lien: 'sorte:duree', nature: 'calcul', code: 'duree', libelle: 'Âge à la mort', calcule: true,"
              " calcul: 'durée de Naissance à Mort', declaree: true, regle: 'facultatif', fiches: 3};"
              "const h = {lien: 'x', nature: 'lien', code: 'x', sens: 'sortant', libelle: 'X', regle: 'obligatoire',"
              " propre: 'obligatoire', heritee_de: 'Entité', fiches: 1};"
              "console.log(JSON.stringify([m.typeLigne(c).texte, m.choixNombre(c), m.couleur(c, true),"
              " m.origineListe(c, {parent: 'Entité'}), m.couleur(h, true), m.montreeListe(c)]));")
    r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(r.stdout) == ["calcul · durée de Naissance à Mort", [], {"classe": "propre"},
                                    "déclarée ici · calculée", {"classe": "heritee"}, True]
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "class:durcie" not in page and "calculée" in page
