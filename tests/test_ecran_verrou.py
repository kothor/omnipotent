"""Écran du modèle : cadenas sur les règles imposées par la famille, type de chaque valeur (champ) affiché, et
nom d'un champ qu'on peut changer (« début » → « Début ») sans toucher à son code ni aux valeurs."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import modeles
from omnipotent.__main__ import main
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer

SRC = Path(__file__).parent.parent / "interface" / "src"


@pytest.fixture
def cx():
    return _preparer(ouvrir(":memory:"))


def _prop(cx, modele, cle):
    return next(x for x in modeles.modele(cx, modele)["liens"] if x["lien"] == cle)


def test_renommer_un_champ_garde_son_code_et_les_valeurs(cx):
    e = ed.Edition(cx, "Kothor")
    avant = cx.execute("SELECT count(*) FROM valeur v JOIN champ c ON c.id = v.champ_id WHERE c.code = 'début'"
                       ).fetchone()[0]
    e.renommer_champ("Événement ponctuel", "début", "Début")  # déclaré sur Événement : c'est lui qui change
    assert _prop(cx, "Événement", "champ:début")["libelle"] == "Début"
    assert cx.execute("SELECT count(*) FROM valeur v JOIN champ c ON c.id = v.champ_id WHERE c.code = 'début'"
                      ).fetchone()[0] == avant
    with pytest.raises(ed.ErreurEdition, match="s'appelle déjà"):
        e.renommer_champ("Événement", "début", "Début")
    with pytest.raises(ed.ErreurEdition, match="pas de champ"):
        e.renommer_champ("Faction", "début", "Début")
    with pytest.raises(ed.ErreurEdition, match="vide"):
        e.renommer_champ("Événement", "fin", " ")


def test_commande_renommer_champ(tmp_path):
    base = str(tmp_path / "o.db")
    _preparer(ouvrir(base)).close()
    assert main(["--base", base, "modele", "Événement", "--renommer-champ", "début=Début",
                 "--renommer-champ", "fin=Fin"]) == 0
    cx = ouvrir(base)
    assert {r[0] for r in cx.execute("SELECT libelle FROM champ WHERE type_id = 'type:Événement'")} >= {"Début", "Fin"}
    assert main(["--base", base, "modele", "Événement", "--renommer-champ", "début"]) != 0


def test_ligne_verrouillee_et_type_de_valeur_dans_l_ecran():
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert 'class="cadenas"' in page and "class:verrouillee" in page
    # une règle de famille se glisse (vers l'encart) mais ne change pas de bloc (deposable, plus bas)
    assert 'draggable={!envoi && dansChamp !== p.lien && p.nature !== "speciale"}' in page  # une règle de famille se glisse aussi (ordre, encart)
    assert "disabled={envoi || !!p.verrouillee}" in page  # ni son nombre
    assert 'class="type-valeur"' not in page and "typeLigne(p," in page  # type en texte simple, sans cadre (Kothor 18/12)
    assert "origineListe(p, m, nomType, reversModifiable(p, !!m.parent))" in page  # origine : « hérité de X »


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_types_de_valeur_et_ligne_verrouillee_immobile():
    script = (f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
              "const V = { regle: 'obligatoire', imposee: 'obligatoire', verrouillee: 'Événement' };"
              "const W = { regle: 'facultatif', imposee: 'interdit', verrouillee: 'Entité' };"
              "console.log(JSON.stringify([m.TYPES_VALEUR['booléen'], m.TYPES_VALEUR.date,"
              " ['facultatif', 'interdit'].map((r) => m.deposable(V, r)), m.deposable(W, 'interdit')]));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(sortie.stdout) == ["oui / non", "date", [False, False], False]
