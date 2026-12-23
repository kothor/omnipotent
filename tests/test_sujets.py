"""Une fiche = une introduction et des sujets (Kothor, 23/12), chacun avec sa certitude et son raisonnement : lus dans la
note ; liste des certitudes réglable (`certitude`) ; anciennes étiquettes « • Pouvoir : » rangées (`--ranger-sujets`)."""

from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent.__main__ import main
from omnipotent.base import ouvrir
from omnipotent.donnees import ecrire, lire
from omnipotent.edition.lecture import fiche
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
ARTICLE = """Révolte d'essai, écrasée en dix jours.

## Les marins
Certitude : Probable

Ils viennent du port.[^1]

### Raisonnement

- Deux sources le disent.[^2]
- À vérifier : le registre du port.

## La répression

Personne n'est jugé."""


@pytest.fixture
def base(tmp_path):
    chemin = tmp_path / "test.db"
    cx = ouvrir(chemin)
    importer(cx, Export(ICI / "echantillon"))
    e = ed.Edition(cx, "Claude")
    e.creer("Événement", "Révolte d'essai", note=ARTICLE)
    e.creer("Personnage", "Ministre d'essai", note="Ministre d'essai[^1].\n• Trajectoire de classe : magistrat[^2].\n"
                                                   "• Pouvoir : il dirige le port[^3].\n\n## À revoir\n\nUne date.")
    e.creer("Personnage", "Conteur d'essai", note="Il raconte :\n\n• une histoire\n• une autre : la mer")
    cx.commit()
    cx.close()
    return chemin


def _note(base, nom):
    cx = ouvrir(base)
    return fiche(cx, ed.resoudre(cx, nom))["note"]


def _cli(base, *args):
    return main(["--base", str(base), "--donnees", str(base.parent / "sans-donnees"), *args])


def test_article_lu_dans_la_note(base):
    cx = ouvrir(base)
    a = fiche(cx, ed.resoudre(cx, "Révolte d'essai"))["article"]
    assert a["introduction"] == "Révolte d'essai, écrasée en dix jours."
    assert a["sujets"] == [
        {"titre": "Les marins", "certitude": "Probable", "texte": "Ils viennent du port.[^1]",
         "raisonnement": "- Deux sources le disent.[^2]\n- À vérifier : le registre du port."},
        {"titre": "La répression", "certitude": None, "texte": "Personne n'est jugé.", "raisonnement": ""}]


def test_note_refaite_a_l_identique():
    from omnipotent import sujets
    assert sujets.assembler(**sujets.decouper(ARTICLE)) == ARTICLE


@pytest.mark.parametrize(("note", "introduction", "titres"), [
    ("", "", []),
    ("Une phrase.", "Une phrase.", []),
    ("Une phrase.\n\nUn texte.", "Une phrase.", [""]),  # texte sans titre : un sujet sans titre
    ("# Histoire\n\nTexte\n\n## Détail\n\nSuite", "", ["Histoire"]),  # seul le plus haut niveau fait un sujet
    ("- une liste\n- sans phrase", "", [""]),
    ("Une phrase.\n\n```\n## pas un titre\n```", "Une phrase.", [""]),
])
def test_anciennes_notes_sans_perte(note, introduction, titres):
    from omnipotent import sujets
    d = sujets.decouper(note)
    assert (d["introduction"], [s["titre"] for s in d["sujets"]]) == (introduction, titres)
    assert sujets.assembler(**d) == note


def test_certitudes_reglables(base, capsys, tmp_path):
    assert _cli(base, "certitude", "Pas tranché", "--creer", "--definition", "les sources se contredisent") == 0
    assert _cli(base, "certitude", "Probable", "--creer", "--place", "1") == 0
    capsys.readouterr()
    _cli(base, "certitude")
    assert capsys.readouterr().out.splitlines() == [
        "1. Probable (1 sujets)", "2. Pas tranché (0 sujets) : les sources se contredisent"]
    assert _cli(base, "certitude", "probable", "--creer") != 0  # existe déjà
    assert _cli(base, "certitude", "Probable", "--supprimer") != 0  # sert encore
    assert _cli(base, "certitude", "Probable", "--renommer", "Plausible") == 0  # aussi dans les sujets
    assert _note(base, "Révolte d'essai") == ARTICLE.replace("Probable", "Plausible")
    assert _cli(base, "certitude", "Pas tranché", "--supprimer") == 0

    ecrire(ouvrir(base), tmp_path / "d")  # la liste voyage avec les données
    relue = lire(tmp_path / "d", tmp_path / "relue.db")
    assert ed.lister_certitudes(relue) == [{"nom": "Plausible", "ordre": 1, "definition": None}]


def test_certitude_hors_de_la_liste_signalee(base, capsys):
    _cli(base, "certitude")
    assert "Hors de la liste : « Probable » (1 sujets)" in capsys.readouterr().out


def test_etiquettes_rangees_en_sujets(base, capsys):
    filtre = ["modifier", "--ranger-sujets", "--nom-contient", "d'essai", "--journal", "-"]
    avant = _note(base, "Ministre d'essai")
    assert _cli(base, *filtre) == 0  # aperçu : rien n'est écrit
    assert "2 changement(s) sur 1 fiche(s)" in capsys.readouterr().out
    assert _note(base, "Ministre d'essai") == avant

    assert _cli(base, *filtre, "--appliquer") == 0
    assert _note(base, "Ministre d'essai") == (
        "Ministre d'essai[^1].\n\n## Trajectoire de classe\n\nMagistrat[^2].\n\n## Pouvoir\n\n"
        "Il dirige le port[^3].\n\n## À revoir\n\nUne date.")
    assert _note(base, "Révolte d'essai") == ARTICLE
    capsys.readouterr()
    _cli(base, *filtre, "--appliquer")  # relancer : rien
    assert "0 changement(s)" in capsys.readouterr().out
    assert _cli(base, *filtre, "--etat", "validée") != 0
