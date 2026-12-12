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


def _base_editee(tmp_path):
    """Une base tirée des fichiers, puis changée par l'édition : création, modification, liens, sources."""
    from omnipotent.edition import Edition, chercher
    cx = ouvrir()
    importer(cx, Export(ICI / "echantillon"))
    ecrire(cx, tmp_path / "v1")
    cx = lire(tmp_path / "v1")
    debut = cx.execute("SELECT max(id) FROM historique").fetchone()[0]
    e = Edition(cx, "Claude")
    nouveau = e.creer("Personnage", "Jean Test", note="Une note.", sources=["https://exemple.org/a"])
    e.modifier("Anarchisme", nom="Anarchisme (modifié)", ajout_note="Ajout.", sources=["https://exemple.org/b"])
    makhno = chercher(cx, "Nestor Makhno")[0]["id"]
    rel = cx.execute("SELECT t.code, r.cible_id FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
                     "WHERE r.source_id=? LIMIT 1", (makhno,)).fetchone()
    e.delier(makhno, rel[0], rel[1])
    e.lier(makhno, rel[0], nouveau, sources=["https://exemple.org/c"])
    return cx, debut


def test_ecriture_partielle_ne_touche_que_les_fiches_changees(tmp_path):
    cx, debut = _base_editee(tmp_path)
    changes = {r[0] for r in cx.execute("SELECT DISTINCT ligne_id FROM historique WHERE id > ?", (debut,))}
    import shutil
    shutil.copytree(tmp_path / "v1", tmp_path / "partiel")
    ecrits = ecrire(cx, tmp_path / "partiel", seulement=changes)
    assert 0 < ecrits <= len(changes)
    assert ecrire(cx, tmp_path / "complet") > 0
    assert _empreinte(tmp_path / "partiel") == _empreinte(tmp_path / "complet")
    assert ecrire(cx, tmp_path / "complet") == 0  # rien de changé : aucun fichier réécrit


def test_mise_a_jour_partielle_egale_reconstruction(tmp_path):
    import subprocess

    from omnipotent.donnees import mettre_a_jour
    cx, _ = _base_editee(tmp_path)
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(tmp_path / "v1")]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "v1"], check=True)
    base = lire(tmp_path / "v1")
    ecrire(cx, tmp_path / "v1")
    sortie = subprocess.run([*git, "status", "--porcelain", "-uall"], check=True, capture_output=True, text=True).stdout
    modifies = [ligne[3:] for ligne in sortie.splitlines()]
    assert all(m.startswith("objets/") for m in modifies)
    mettre_a_jour(base, tmp_path / "v1", modifies, [])
    ecrire(base, tmp_path / "apres-partiel")
    ecrire(lire(tmp_path / "v1"), tmp_path / "apres-complet")
    assert _empreinte(tmp_path / "apres-partiel") == _empreinte(tmp_path / "apres-complet")
    assert base.execute("PRAGMA foreign_key_check").fetchall() == []
    assert [r[0] for r in base.execute("SELECT objet_id FROM recherche WHERE recherche MATCH 'Jean Test'")]


def test_mise_a_jour_partielle_fiche_effacee(tmp_path):
    from omnipotent.donnees import chemin_objet, mettre_a_jour
    from omnipotent.edition import Edition
    cx = ouvrir()
    importer(cx, Export(ICI / "echantillon"))
    seule = Edition(cx, "Claude").creer("Personnage", "Fiche seule")
    ecrire(cx, tmp_path)
    base = lire(tmp_path)
    chemin = chemin_objet(tmp_path, seule)
    chemin.unlink()
    mettre_a_jour(base, tmp_path, [], [chemin.relative_to(tmp_path).as_posix()])
    assert not base.execute("SELECT 1 FROM objet WHERE id=?", (seule,)).fetchone()
    assert not base.execute("SELECT 1 FROM recherche WHERE objet_id=?", (seule,)).fetchone()
    assert not base.execute("SELECT 1 FROM historique WHERE ligne_id=?", (seule,)).fetchone()


def test_reconstruction_sans_effacer_la_base_ouverte(tmp_path):
    """Relire toute la base alors que l'interface la garde ouverte (sous Windows, effacer le fichier
    échouait : « WinError 32 … utilisé par un autre processus »). La base n'est plus effacée : la
    connexion déjà ouverte voit directement la base reconstruite."""
    dossier, base = tmp_path / "donnees", tmp_path / "test.db"
    cx = ouvrir(base)
    importer(cx, Export(ICI / "echantillon"))
    ecrire(cx, dossier)
    ouverte = ouvrir(base)  # comme l'interface
    attendu = ouverte.execute("SELECT count(*) FROM objet").fetchone()[0]
    ouverte.execute("DELETE FROM recherche")  # une base abîmée, que la relecture doit réparer
    ouverte.execute("DELETE FROM historique")
    ouverte.commit()
    inode = base.stat().st_ino
    lire(dossier, base).close()
    assert base.stat().st_ino == inode  # même fichier : jamais effacé
    assert ouverte.execute("SELECT count(*) FROM objet").fetchone()[0] == attendu
    assert ouverte.execute("SELECT count(*) FROM historique").fetchone()[0] > 0
    assert not (tmp_path / "test.db.reconstruction").exists()
    ouverte.close()
