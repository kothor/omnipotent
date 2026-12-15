"""Copies de sauvegarde listées vite (page des copies, copies témoins d'un essai de PR) : seul le manifeste, à la
fin du zip, est lu ; pas toute la table des matières (76 000 fichiers dans une vraie copie)."""

import json
import zipfile

from omnipotent import copies


def _copie(chemin, n=3000, manifeste=None, manifeste_en_premier=False):
    """Une copie comme ``faire_copie`` : un zip de données, puis le manifeste ajouté à la fin."""
    manifeste = manifeste or {"le": "2026-12-15T21:05:00+01:00", "raison": "quotidienne", "fiches": n}
    with zipfile.ZipFile(chemin, "w", zipfile.ZIP_DEFLATED) as z:
        if manifeste_en_premier:
            z.writestr(copies.MANIFESTE, json.dumps(manifeste))
        for i in range(n):
            z.writestr(f"objets/{i:05d}.json", json.dumps({"id": i, "nom": f"Fiche {i}"}))
    if not manifeste_en_premier:
        with zipfile.ZipFile(chemin, "a", zipfile.ZIP_DEFLATED) as z:
            z.writestr(copies.MANIFESTE, json.dumps(manifeste, ensure_ascii=False, indent=1))
    return manifeste


def _refuser_zip(monkeypatch):
    """Ouvrir un zip en lecture (toute sa table des matières) est interdit : le manifeste doit être lu à la fin."""
    ouvrir_zip = copies.zipfile.ZipFile

    def lecture_refusee(fichier, mode="r", *a, **k):
        if mode == "r":
            raise AssertionError("zip ouvert en entier")
        return ouvrir_zip(fichier, mode, *a, **k)  # écrire (les témoins) reste permis
    monkeypatch.setattr(copies.zipfile, "ZipFile", lecture_refusee)


def test_manifeste_lu_a_la_fin_sans_ouvrir_tout_le_zip(tmp_path, monkeypatch):
    chemin = tmp_path / "copie-2026-12-15_210500.zip"
    m = _copie(chemin)
    _refuser_zip(monkeypatch)
    assert copies.lire_manifeste(chemin) == m


def test_lister_ne_lit_que_la_fin_des_copies(tmp_path, monkeypatch):
    dossier = tmp_path / "copies"
    dossier.mkdir()
    m1 = _copie(dossier / "copie-2026-12-15_210500.zip")
    m2 = _copie(dossier / "copie-2026-12-14_080000.zip", n=10,
                manifeste={"le": "2026-12-14T08:00:00+01:00", "raison": "à la demande", "fiches": 10})
    attendu = copies.lister(dossier)
    assert [(c["raison"], c["fiches"]) for c in attendu] == [(m1["raison"], m1["fiches"]), (m2["raison"], 10)]
    _refuser_zip(monkeypatch)
    assert copies.lister(dossier) == attendu  # même résultat, sans ouvrir les zips en entier


def test_copies_temoins_preparees_sans_ouvrir_les_vraies_copies_en_entier(tmp_path, monkeypatch):
    vraies = tmp_path / "copies"
    vraies.mkdir()
    _copie(vraies / "copie-2026-12-15_210500.zip")
    copies.nommer(vraies, "copie-2026-12-15_210500.zip", "Avant les fusions")
    attendu = copies.lister(vraies)
    _refuser_zip(monkeypatch)
    temoins = copies.preparer_temoins(tmp_path / "essai" / "copies-temoins", vraies)
    t = copies.lister(temoins)
    assert [(c["nom"], c["le"], c["raison"], c["fiches"], c["titre"], c["taille"]) for c in t] == [
        (c["nom"], c["le"], c["raison"], c["fiches"], c["titre"], c["taille"]) for c in attendu]
    assert all(c.get("temoin") for c in t)


def test_copie_ou_le_manifeste_n_est_pas_a_la_fin_lue_quand_meme(tmp_path):
    chemin = tmp_path / "copie-2026-12-01_120000.zip"
    m = _copie(chemin, n=50, manifeste_en_premier=True)
    assert copies.lire_manifeste(chemin) == m


def test_copie_abimee_reste_illisible(tmp_path):
    dossier = tmp_path / "copies"
    dossier.mkdir()
    (dossier / "copie-2026-12-01_120000.zip").write_bytes(b"pas un zip" * 100)
    assert copies.lister(dossier)[0]["raison"] == "illisible"
