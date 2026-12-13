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
