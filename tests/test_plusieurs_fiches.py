"""« chercher » et « lire » plusieurs fiches à la fois, sans se soucier des accents, en peu de mots (Kothor, 22/12)."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent


@pytest.fixture
def base(tmp_path):
    cx = ouvrir(tmp_path / "t.db")
    importer(cx, Export(ICI / "echantillon"))
    e = ed.Edition(cx, "import")
    o = e.creer("Événement", "Grève d’été des écluses", note="Une phrase citée. " + "Longue suite. " * 80,
                champs={"début": "1901"})
    e.modifier(o, alias=["GEE"])
    e.citer(o, ["https://exemple.org/greve"], passage="Une phrase citée.", extrait="un extrait très précis")
    e.creer("Lieu", "Écluse double")
    e.creer("Événement", "Écluse double", champs={"début": "1902"})
    e.creer("Page web", "Sujet sans fiche")
    cx.close()
    return tmp_path / "t.db"


def _cli(base, *args, ok=True, entree=None):
    r = subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(base), "--donnees", str(base.parent / "rien"),
                        *args], capture_output=True, text=True, encoding="utf-8", check=False, input=entree)
    assert (r.returncode == 0) == ok, r.stderr + r.stdout
    return r.stdout if ok else r.stdout + r.stderr


def test_chercher_plusieurs_noms_une_ligne_chacun(base):
    lignes = _cli(base, "chercher", "greve d'ete des ecluses", "gee", "ecluse", "xyzxyz", "ecluse double").splitlines()
    assert [x[0] for x in lignes] == ["=", "=", "~", "0", "="]
    assert "Grève d’été des écluses" in lignes[0] and "Grève d’été des écluses" in lignes[1]  # même par un autre nom
    assert lignes[4].count("Écluse double") == 2  # les homonymes sont tous montrés


def test_une_page_web_du_meme_nom_n_est_pas_la_fiche(base):
    assert _cli(base, "chercher", "sujet sans fiche", "gee").startswith("~ sujet sans fiche : [Page web]")


def test_un_nom_ecrit_autrement_retrouve_la_fiche(base):
    sortie = _cli(base, "chercher", "Grande grève des écluses de 1901", "grève xyzxyz abcabc", "gee")
    assert sortie.startswith("~ Grande grève des écluses de 1901 : [Événement] Grève d’été des écluses")
    assert "0 grève xyzxyz abcabc" in sortie  # un seul mot en commun ne suffit pas


def test_chercher_une_liste_lue_dans_un_fichier(base, tmp_path):
    (tmp_path / "noms.txt").write_text("GEE\n\nxyzxyz\n", encoding="utf-8")
    assert [x[0] for x in _cli(base, "chercher", "--fichier", str(tmp_path / "noms.txt")).splitlines()] == ["=", "0"]
    r = json.loads(_cli(base, "chercher", "--fichier", "-", "--type", "Lieu", "--json", entree="ecluse double\ngee"))
    assert [(x["exact"], [f["type"] for f in x["fiches"]]) for x in r] == [(True, ["Lieu"]), (False, [])]


def test_lire_plusieurs_fiches_en_court(base):
    sortie = _cli(base, "lire", "greve d ete des ecluses", "Talike Panipo", "GEE", "ecluse double", "xyzxyz")
    assert sortie.count("# ") == 2 and "# Talike Panipo" in sortie  # la même fiche n'est lue qu'une fois
    assert "autres noms : GEE" in sortie and "1901" in sortie and "([^1])" in sortie and "caractères)" in sortie
    assert "un extrait très précis" not in sortie and "Derniers changements" not in sortie
    assert "« ecluse double » désigne 2 fiches" in sortie and "aucun objet « xyzxyz »" in sortie
    assert "un extrait très précis" in _cli(base, "lire", "GEE", "Talike Panipo", "--entier")


def test_lire_une_fiche_comme_avant_ou_en_court(base):
    assert "un extrait très précis" in _cli(base, "lire", "greve d'ete des ecluses")
    assert "un extrait très précis" not in _cli(base, "lire", "GEE", "--court")
    assert "proches : " in _cli(base, "lire", "ecluses", ok=False)
