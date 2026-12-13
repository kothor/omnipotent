"""CI plus rapide : Windows seulement quand la PR le concerne, toujours sur main ; l'interface reste construite."""

import importlib.util
import re
from pathlib import Path

RACINE = Path(__file__).parent.parent
CI = (RACINE / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def _module():
    spec = importlib.util.spec_from_file_location("ci_windows", RACINE / "outils" / "ci_windows.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_windows_seulement_si_la_pr_le_concerne():
    w = _module().windows_necessaire
    assert not w(["interface/src/Liste.svelte", "omnipotent/vues.py", "tests/test_vues_suite.py", "docs/mvp.md"])
    for f in ("omnipotent/synchro.py", "omnipotent/__main__.py", "omnipotent.bat", "installer-windows.bat",
              "outils/script.ps1", "pyproject.toml", ".github/workflows/ci.yml", "tests/test_synchro.py"):
        assert w(["omnipotent/vues.py", f]), f
    assert not w([])


def test_la_ci_choisit_la_matrice_et_teste_main_apres_fusion():
    assert "outils/ci_windows.py" in CI
    assert "fromJSON(needs.changements.outputs.matrice)" in CI
    assert re.search(r"push:\s*\n\s*branches: \[main\]", CI)  # après fusion : Linux et Windows
    assert 'windows=windows=true' in CI


def test_l_interface_reste_construite_et_gardee_pour_essayer_une_pr():
    assert "npm run build" in CI and "actions/upload-artifact" in CI and "name: interface" in CI
    assert "cache: npm" in CI and "cache: pip" in CI
