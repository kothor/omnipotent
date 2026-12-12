"""À l'abri des conflits entre PR menées en parallèle : journal par fichier, numéros de migration uniques."""

import importlib.util
import os
import subprocess
from pathlib import Path

from omnipotent.base import migrations

CODE = Path(__file__).parent.parent
_spec = importlib.util.spec_from_file_location("journal", CODE / "outils" / "journal.py")
journal = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(journal)


def git(dossier, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=dossier, check=True,
                   capture_output=True)


def test_numeros_de_migration_uniques_et_sans_trou():
    # deux PR qui ajoutent chacune « 0007_… » ne se voient pas en conflit dans git : ce test le signale
    numeros = [n for n, _ in migrations()]
    assert numeros == list(range(1, len(numeros) + 1)), f"numéros de migration en double ou manquants : {numeros}"


def test_journal_range_les_lignes_en_attente(tmp_path):
    (tmp_path / "CHANGELOG.md").write_text("# Journal des changements\n\n## v0.0.2 (en cours)\n- Ancienne.\n\n"
                                           "## v0.0.1\n- Très ancienne.\n", encoding="utf-8")
    d = tmp_path / "changelog.d"
    d.mkdir()
    (d / "README.md").write_text("Mode d'emploi, à garder.", encoding="utf-8")
    git(tmp_path, "init", "-q")
    (d / "zzz-premiere.md").write_text("- Première fusionnée.\n", encoding="utf-8")
    git(tmp_path, "add", "-A")
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "1"], cwd=tmp_path,
                   check=True, env={**os.environ, "GIT_COMMITTER_DATE": "2026-12-12T10:00:00"})
    (d / "aaa-seconde.md").write_text("- Seconde, ligne 1.\n- Seconde, ligne 2.\n", encoding="utf-8")
    git(tmp_path, "add", "-A")
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "2"], cwd=tmp_path,
                   check=True, env={**os.environ, "GIT_COMMITTER_DATE": "2030-01-01T10:00:00"})
    assert journal.ranger(tmp_path) == 2
    assert (tmp_path / "CHANGELOG.md").read_text(encoding="utf-8") == (
        "# Journal des changements\n\n## v0.0.2 (en cours)\n- Seconde, ligne 1.\n- Seconde, ligne 2.\n"
        "- Première fusionnée.\n- Ancienne.\n\n## v0.0.1\n- Très ancienne.\n")
    assert [f.name for f in d.iterdir()] == ["README.md"]
    assert journal.ranger(tmp_path) == 0  # rien de plus à ranger

