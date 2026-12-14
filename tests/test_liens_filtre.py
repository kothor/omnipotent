"""« retyper » et « delier » visent un lien, ou tous les liens d'un type (sur les fiches d'un filtre) : ils
remplacent « retyper-liens » et « dedoublonner-liens » (delier --si, delier --doublons)."""

import subprocess
import sys
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import masse
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
# dans l'échantillon (noms inventés) : la faction a l'événement dans « Apparition », et l'événement a la
# faction dans « Factions (événements) » : le même lien enregistré deux fois
FACTION = "Fédération zotim d’Tuta et de Curikebo"
EVENEMENT = "Union de l’Tuta et de la Curikebo"


@pytest.fixture
def chemin(tmp_path):
    cx = ouvrir(tmp_path / "t.db")
    importer(cx, Export(ICI / "echantillon"))
    ed.Edition(cx, "import").creer_type_relation("Essai:Séparé de", "Séparé de", "Séparations")
    cx.commit()
    cx.close()
    return tmp_path / "t.db"


def _cli(chemin, *args, ok=True):
    r = subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(chemin),
                        "--donnees", str(chemin.parent / "sans-donnees"), *args],
                       capture_output=True, text=True, encoding="utf-8", check=False)
    assert (r.returncode == 0) == ok, r.stderr + r.stdout
    return r.stdout + r.stderr


def _liens(chemin, code):
    cx = ouvrir(chemin)
    try:
        return sorted((r[0], r[1]) for r in cx.execute(
            "SELECT r.source_id, r.cible_id FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
            "WHERE t.code=?", (code,)))
    finally:
        cx.close()


def test_retyper_tous_les_liens_d_un_type(chemin):
    avant = _liens(chemin, "Factions:Scission de")
    assert len(avant) == 4
    sortie = _cli(chemin, "retyper", "Factions:Scission de", "Essai:Séparé de", "--journal", "-")
    assert "aperçu" in sortie and "4 changement(s)" in sortie
    assert _liens(chemin, "Factions:Scission de") == avant
    _cli(chemin, "retyper", "Factions:Scission de", "Essai:Séparé de", "--appliquer", "--journal", "-")
    assert _liens(chemin, "Factions:Scission de") == [] and _liens(chemin, "Essai:Séparé de") == avant
    # un seul lien : SOURCE ANCIEN CIBLE NOUVEAU, comme avant
    s, c = avant[0]
    _cli(chemin, "retyper", s, "Essai:Séparé de", c, "Factions:Scission de")
    assert _liens(chemin, "Factions:Scission de") == [(s, c)]
    assert "retyper ANCIEN NOUVEAU" in _cli(chemin, "retyper", "a", "b", "c", ok=False)


def test_delier_les_liens_d_un_type_sur_un_filtre(chemin):
    avant = _liens(chemin, "Factions:Scission de")
    s, _ = avant[0]
    sortie = _cli(chemin, "delier", "Factions:Scission de", "--journal", "-", ok=False)
    assert "au moins un critère" in sortie  # pas tous les liens d'un type d'un coup
    _cli(chemin, "delier", "Factions:Scission de", "--ids", str(_ids(chemin, [s])), "--appliquer", "--journal", "-")
    assert [x for x in _liens(chemin, "Factions:Scission de") if x[0] == s] == []
    assert [x for x in avant if x[0] != s] == _liens(chemin, "Factions:Scission de")
    cx = ouvrir(chemin)
    assert cx.execute("SELECT count(*) FROM historique WHERE ligne_id=? AND auteur='Claude'", (s,)).fetchone()[0] == 1
    cx.close()
    # un seul lien : SOURCE RELATION CIBLE, comme avant
    s2, c2 = _liens(chemin, "Factions:Scission de")[0]
    _cli(chemin, "delier", s2, "Factions:Scission de", c2)
    assert (s2, c2) not in _liens(chemin, "Factions:Scission de")


def _ids(chemin, ids):
    f = chemin.parent / "ids.txt"
    f.write_text("\n".join(ids), encoding="utf-8")
    return f


def test_delier_si_et_doublons(chemin):
    cx = ouvrir(chemin)
    f, ev = ed.resoudre(cx, FACTION), ed.resoudre(cx, EVENEMENT)
    s, c = _liens(chemin, "Factions:Hérite de")[0]
    cx.execute("INSERT INTO relation (type_relation_id, source_id, cible_id) VALUES ('rel:Factions:Hérite de', ?, ?)",
               (s, c))
    cx.commit()
    cx.close()
    assert (ev, f) in _liens(chemin, "Histoire:Factions (événements)")
    _cli(chemin, "delier", "Histoire:Factions (événements)", "--si", "~Factions:Apparition", "--appliquer",
         "--journal", "-")
    assert (ev, f) not in _liens(chemin, "Histoire:Factions (événements)")
    assert (f, ev) in _liens(chemin, "Factions:Apparition")
    assert _liens(chemin, "Factions:Hérite de").count((s, c)) == 2
    assert "1 changement(s)" in _cli(chemin, "delier", "--doublons", "--journal", "-")
    _cli(chemin, "delier", "--doublons", "--appliquer", "--journal", "-")
    assert _liens(chemin, "Factions:Hérite de").count((s, c)) == 1


def test_les_anciennes_commandes_de_liens_ont_disparu(chemin):
    aide = _cli(chemin, "-h")
    assert "retyper-liens" not in aide and "dedoublonner-liens" not in aide
    assert masse.retirer_liens  # la fonction de masse qui manquait : retirer les liens d'un type
