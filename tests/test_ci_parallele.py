"""CI en parallèle : les tests tournent sur tous les cœurs de la machine (pytest-xdist), sans rien retirer."""

import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

RACINE = Path(__file__).parent.parent
CI = (RACINE / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def _etape_pytest():
    m = re.search(r"\n\s+pytest (.*?)\|", CI)
    assert m, "pas d'appel à pytest dans la CI"
    return m.group(1)


def test_la_ci_lance_les_tests_en_parallele():
    args = _etape_pytest()
    assert "-n auto" in args
    assert "--durations" in args  # on voit les tests les plus lents à chaque passage


def test_pytest_xdist_est_installe_avec_les_outils_de_developpement():
    projet = tomllib.loads((RACINE / "pyproject.toml").read_text(encoding="utf-8"))
    dev = projet["project"]["optional-dependencies"]["dev"]
    assert any(d.startswith("pytest-xdist") for d in dev)


@pytest.mark.skipif(sys.platform == "win32", reason="bash de Linux ; vérifié sur la ligne Linux")
def test_le_resume_lit_le_format_des_tests_paralleles():
    # en parallèle, pytest n'écrit plus « tests/x.py::t PASSED » mais « [gw0] [ 5%] PASSED tests/x.py::t » ;
    # le résumé se fonde donc sur la liste finale (-rA : « PASSED tests/x.py::t »).
    resume = CI[CI.index("name: Résumé des tests"):]
    commande = re.search(r'(grep -E "\^\(PASSED\|FAILED\|ERROR\) " \\\s*\n\s*\| sed -E .*)\n', resume)
    assert commande, "le résumé ne lit pas la liste finale de pytest"
    journal = (
        "[gw1] [ 50%] PASSED tests/test_a.py::test_un\n"
        "PASSED tests/test_a.py::test_un\n"
        "FAILED tests/test_b.py::test_deux - AssertionError: 1 != 2\n"
    )
    sortie = subprocess.run(["bash", "-c", commande.group(1).replace("\\\n", "")], input=journal,
                            capture_output=True, text=True, check=True).stdout
    assert sortie.splitlines() == ["| `tests/test_a.py::test_un` | PASSED |",
                                   "| `tests/test_b.py::test_deux` | FAILED |"]


def test_chaque_test_tombe_dans_exactement_une_tranche():
    from tests.conftest import lire_tranche, repartir

    noms = [f"tests/test_{i}.py::test_{j}" for i in range(30) for j in range(20)]
    for n in (1, 2, 3, 5):
        numeros = repartir(noms, n)
        assert set(numeros) == set(noms)
        assert set(numeros.values()) == set(range(1, n + 1))  # aucune tranche vide sur 600 tests
    assert lire_tranche("") is None and lire_tranche(None) is None
    assert lire_tranche("2/3") == (2, 3)
    with pytest.raises(ValueError):
        lire_tranche("4/3")


def test_les_tests_d_un_meme_fichier_sont_partages_entre_les_tranches():
    # les tests d'un même fichier ont souvent la même installation lente (dépôts git, import) : les regrouper
    # sur une machine la rend plus lente que les autres
    from tests.conftest import repartir

    noms = [f"tests/test_{i}.py::test_{j}" for i in range(7) for j in range(9)]
    numeros = repartir(list(reversed(noms)), 3)  # l'ordre reçu ne compte pas : seulement les noms
    for i in range(7):
        assert sorted(numeros[f"tests/test_{i}.py::test_{j}"] for j in range(9)) == [1, 1, 1, 2, 2, 2, 3, 3, 3]


def _tests_collectes(tranche):
    import os

    env = {**os.environ, "OMNIPOTENT_TRANCHE": tranche}
    sortie = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider",
                             "-p", "no:xdist", "tests"],
                            cwd=RACINE, env=env, capture_output=True, text=True, check=True).stdout
    return {ligne for ligne in sortie.splitlines() if "::" in ligne}


def test_les_tranches_reunies_lancent_tous_les_tests():
    tous = _tests_collectes("")
    tranches = [_tests_collectes(f"{k}/3") for k in (1, 2, 3)]
    assert len(tous) > 300
    assert set().union(*tranches) == tous
    assert sum(len(t) for t in tranches) == len(tous)  # aucun test lancé deux fois
    tailles = [len(t) for t in tranches]
    assert max(tailles) - min(tailles) <= 1  # autant de tests dans chaque tranche, à un près


@pytest.mark.skipif(sys.platform == "win32", reason="bash de Linux ; vérifié sur la ligne Linux")
def test_la_ci_repartit_windows_sur_trois_machines():
    import json

    choix = CI[CI.index("linux='"):CI.index("cat \"$GITHUB_OUTPUT\"")]
    script = choix.replace('"$GITHUB_OUTPUT"', "/dev/stdout")
    sortie = subprocess.run(["bash", "-c", "windows=windows=true\n" + script], capture_output=True, text=True,
                            check=True).stdout
    matrice = json.loads(sortie.split("matrice=", 1)[1])
    windows = [m for m in matrice if m["os"] == "windows-latest"]
    assert sorted(m["tranche"] for m in windows) == ["1/3", "2/3", "3/3"]
    assert [m for m in matrice if m["os"] == "ubuntu-latest" and "tranche" not in m]  # Linux : tout, d'un coup
    assert "OMNIPOTENT_TRANCHE: ${{ matrix.tranche }}" in CI


def test_windows_ecrit_ses_fichiers_temporaires_sur_le_disque_rapide():
    # mesuré le 14/12 : le disque C: des machines Windows de GitHub rend une tranche 2 fois plus lente que D:
    i = CI.index("name: Windows plus rapide")
    etape = CI[i:CI.index("\n      - ", i)]
    assert "if: runner.os == 'Windows'" in etape  # Linux reste tel quel
    for variable in ("TEMP=", "TMP="):
        assert variable in etape
    assert "D:\\tmp" in etape
    assert "PYTEST_XDIST_AUTO_NUM_WORKERS=8" in etape  # « -n auto » lance alors 8 tests à la fois
    assert i < CI.index("pytest -n auto")
