import hashlib
from pathlib import Path

from omnipotent.base import ouvrir
from omnipotent.donnees import ecrire, lire
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

from .test_import import TABLES, photographier

ICI = Path(__file__).parent


class RapportVide:
    def resume(self):
        return {}


def _empreinte(dossier: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(dossier.rglob("*")):
        if f.is_file():
            h.update(f.relative_to(dossier).as_posix().encode() + f.read_bytes())
    return h.hexdigest()


def test_aller_retour_fichiers_base(tmp_path):
    cx = ouvrir()
    importer(cx, Export(ICI / "echantillon"))
    n = ecrire(cx, tmp_path)
    assert n == cx.execute("SELECT count(*) FROM objet").fetchone()[0]
    cx2 = lire(tmp_path)
    p1, p2 = photographier(cx, RapportVide()), photographier(cx2, RapportVide())
    assert p1 == p2
    for t in TABLES:
        assert cx.execute(f"SELECT count(*) FROM {t}").fetchone()[0] == \
            cx2.execute(f"SELECT count(*) FROM {t}").fetchone()[0], t
    assert cx2.execute("PRAGMA foreign_key_check").fetchall() == []


def test_ecriture_deterministe(tmp_path):
    cx = ouvrir()
    importer(cx, Export(ICI / "echantillon"))
    ecrire(cx, tmp_path / "a")
    ecrire(lire(tmp_path / "a"), tmp_path / "b")
    assert _empreinte(tmp_path / "a") == _empreinte(tmp_path / "b")


def test_fichiers_identiques_sur_tout_systeme(tmp_path):
    """Fins de ligne « \\n » partout (sous Windows, Python écrirait « \\r\\n » par défaut)."""
    cx = ouvrir()
    importer(cx, Export(ICI / "echantillon"))
    ecrire(cx, tmp_path)
    for f in tmp_path.rglob("*"):
        if f.is_file():
            assert b"\r\n" not in f.read_bytes(), f
