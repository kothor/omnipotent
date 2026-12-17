"""Copies de sauvegarde : un nom à part de la date (copie gardée hors ménage), suppression, bouton grisé
pendant le chargement de la page (Kothor, 15/12)."""

import json
import time
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import copies
from omnipotent.__main__ import main
from omnipotent.api import creer_app

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"
DEBUT = datetime(2026, 12, 1, 9, 0, 0, tzinfo=UTC)


def fausse(dossier: Path, quand: datetime, raison: str = "quotidienne") -> str:
    dossier.mkdir(parents=True, exist_ok=True)
    nom = f"copie-{quand:%Y-%m-%d_%H%M%S}.zip"
    with zipfile.ZipFile(dossier / nom, "w") as z:
        z.writestr(copies.MANIFESTE, json.dumps({"le": quand.isoformat(), "raison": raison, "fiches": 1}))
        z.writestr("objets/a.json", "{}")
    return nom


def test_une_copie_nommee_est_gardee_hors_menage_et_ne_compte_pas(tmp_path):
    d = tmp_path / "c"
    noms = [fausse(d, DEBUT + timedelta(hours=h), "à la demande") for h in range(6)]
    copies.nommer(d, noms[0], "  Avant   le grand ménage ")
    assert copies.lister(d)[-1]["titre"] == "Avant le grand ménage"  # espaces nettoyés
    assert copies.nettoyer(d) == []  # 5 à la demande sans nom + 1 nommée : rien à effacer
    fausse(d, DEBUT + timedelta(hours=10), "à la demande")
    assert copies.nettoyer(d) == [noms[1]]  # la plus ancienne SANS nom part, la nommée reste
    assert (d / noms[0]).exists() and (d / (noms[0] + ".nom")).exists()


def test_au_plus_10_copies_nommees_et_retirer_le_nom_la_rend_au_menage(tmp_path):
    d = tmp_path / "c"
    noms = [fausse(d, DEBUT + timedelta(hours=h), "à la demande") for h in range(copies.NOMMEES + 1)]
    for i, n in enumerate(noms[:copies.NOMMEES]):
        copies.nommer(d, n, f"copie {i}")
    with pytest.raises(copies.ErreurCopie, match="déjà 10 copies nommées"):
        copies.nommer(d, noms[-1], "une de trop")
    copies.nommer(d, noms[0], "renommée")  # renommer une copie déjà nommée reste permis
    with pytest.raises(copies.ErreurCopie, match="trop long"):
        copies.nommer(d, noms[1], "x" * (copies.LONGUEUR_NOM + 1))
    # on retire 6 noms : 7 copies « à la demande » sans nom, les 2 plus anciennes partent aussitôt
    for n in noms[:6]:
        copies.nommer(d, n, "")
    restantes = {c["nom"] for c in copies.lister(d)}
    assert noms[0] not in restantes and noms[1] not in restantes and not (d / (noms[0] + ".nom")).exists()
    assert len([c for c in copies.lister(d) if not c["titre"]]) == 5
    # retirer le nom d'une vieille copie quand 5 plus récentes sans nom existent : effacée aussitôt, réponse le dit
    d2 = tmp_path / "d2"
    vieille = fausse(d2, DEBUT, "à la demande")
    copies.nommer(d2, vieille, "vieille")
    for h in range(1, 6):
        fausse(d2, DEBUT + timedelta(hours=h), "à la demande")
    assert copies.nommer(d2, vieille, "") == {"nom": vieille, "efface": True}
    assert not (d2 / vieille).exists() and len(copies.lister(d2)) == 5


def test_supprimer_une_copie_et_son_nom(tmp_path):
    d = tmp_path / "c"
    n = fausse(d, DEBUT)
    copies.nommer(d, n, "à jeter")
    copies.supprimer(d, n)
    assert copies.lister(d) == [] and list(d.iterdir()) == []
    with pytest.raises(copies.ErreurCopie, match="introuvable"):
        copies.supprimer(d, n)
    with pytest.raises(copies.ErreurCopie, match="introuvable"):
        copies.supprimer(d, "../omnipotent.db")


def test_nommer_et_supprimer_par_l_interface(tmp_path):
    d = tmp_path / "c"
    donnees = tmp_path / "pc"
    donnees.mkdir()
    client = TestClient(creer_app(tmp_path / "pc.db", donnees, dossier_copies=d))
    n1, n2 = fausse(d, DEBUT), fausse(d, DEBUT + timedelta(hours=1))
    info = client.get("/api/copies").json()
    assert info["garder"]["nommees"] == copies.NOMMEES and all(c["titre"] == "" for c in info["copies"])
    assert client.post("/api/copies/nommer", json={"nom": n1, "titre": "Juste après l'import"}).json()["titre"] \
        == "Juste après l'import"
    assert client.get("/api/copies").json()["copies"][1]["titre"] == "Juste après l'import"
    assert client.post("/api/copies/nommer", json={"nom": "x.zip", "titre": "a"}).status_code == 400
    assert client.post("/api/copies/supprimer", json={"nom": n2}).json() == {"supprime": n2}
    assert [c["nom"] for c in client.get("/api/copies").json()["copies"]] == [n1]
    assert client.post("/api/copies/supprimer", json={"nom": n2}).status_code == 400
    # une nouvelle copie nommée au-delà du plafond est refusée tout de suite, sans rien lancer
    for h in range(2, copies.NOMMEES + 1):
        copies.nommer(d, fausse(d, DEBUT + timedelta(hours=h)), f"n{h}")
    r = client.post("/api/copies", json={"titre": "une de trop"})
    assert r.status_code == 400 and "déjà 10" in r.json()["detail"]
    assert client.get("/api/copies").json()["en_cours"] is False


def test_copie_nommee_par_la_commande(tmp_path, capsys, poste_simple):
    t = poste_simple
    commun = ["--donnees", str(t / "pc"), "--base", str(t / "pc.db")]
    assert main([*commun, "copie", "--dossier", str(t / "c"), "--nom", "Avant le ménage"]) == 0
    assert copies.lister(t / "c")[0]["titre"] == "Avant le ménage"
    assert main([*commun, "copies", "--dossier", str(t / "c")]) == 0
    assert "« Avant le ménage » (gardée)" in capsys.readouterr().out


def test_restaurer_une_copie_nommee_le_dit_dans_la_raison():
    assert copies._jour({"nom": "x", "le": "2026-12-13T17:55:02", "titre": "Avant"}) == "« Avant » du 13/12/2026 à 17 h 55"
    assert copies._jour({"nom": "x", "le": "2026-12-13T17:55:02", "titre": ""}) == "du 13/12/2026 à 17 h 55"


def test_page_des_copies_bouton_grise_au_chargement_nom_et_suppression_confirmee():
    page = (SRC / "Copies.svelte").read_text(encoding="utf-8")
    api = (SRC / "api.js").read_text(encoding="utf-8")
    style = (SRC / "style.css").read_text(encoding="utf-8")
    # tant que la liste n'est pas chargée (info vide), le bouton est désactivé
    assert "const bloque = $derived(!info ||" in page
    assert 'onclick={copier} disabled={bloque}' in page and "Chargement…" in page
    # grisé pour de vrai, pas seulement pâli
    assert "button.principal:disabled" in style
    # nom et suppression (avec confirmation)
    assert "✎ Nommer" in page and "Retirer le nom" in page and "📌 gardée" in page
    assert "Supprimer définitivement ?" in page and "Oui, supprimer" in page
    assert "/api/copies/nommer" in api and "/api/copies/supprimer" in api


@pytest.fixture
def poste_simple(tmp_path):
    import subprocess

    from omnipotent.base import ouvrir
    from omnipotent.notion.export import Export
    from omnipotent.notion.importer import importer
    from omnipotent.synchro import envoyer
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(tmp_path / "depot.git")], check=True)
    subprocess.run(["git", "clone", "-q", str(tmp_path / "depot.git"), str(tmp_path / "pc")], check=True,
                   capture_output=True)
    importer(ouvrir(tmp_path / "pc.db"), Export(ICI / "echantillon"))
    envoyer(tmp_path / "pc", tmp_path / "pc.db", "Import initial")
    return tmp_path


# version d'essai : copies témoins (sans les fiches), les vraies ne sont que lues -----------------------------

def _empreinte(dossier: Path) -> dict:
    return {f.name: (f.stat().st_size, f.read_bytes()) for f in dossier.iterdir()}


def test_copies_temoins_d_une_version_d_essai(tmp_path):
    vraies = tmp_path / "omnipotent-copies"
    n1 = fausse(vraies, DEBUT)
    n2 = fausse(vraies, DEBUT + timedelta(hours=1), "à la demande")
    copies.nommer(vraies, n1, "Juste après l'import")
    avant = _empreinte(vraies)
    temoins = copies.preparer_temoins(tmp_path / "essai" / copies.TEMOINS, vraies)
    liste = copies.lister(temoins)
    assert [c["nom"] for c in liste] == [n2, n1] and liste[1]["titre"] == "Juste après l'import"
    assert all(c["temoin"] for c in liste) and liste[0]["taille"] == copies.lister(vraies)[0]["taille"]
    with zipfile.ZipFile(temoins / n1) as z:
        assert z.namelist() == [copies.MANIFESTE]  # sans les fiches
    # on essaie : nommer, supprimer, faire une copie ; les vraies copies ne bougent pas
    copies.nommer(temoins, n2, "essai")
    copies.supprimer(temoins, n1)
    c = copies.faire_temoin(temoins, titre="Nouvelle", fiches=42)
    assert c["titre"] == "Nouvelle" and c["fiches"] == 42 and c["temoin"]
    assert _empreinte(vraies) == avant
    # relancé : ce qu'on a essayé reste
    assert copies.preparer_temoins(temoins, vraies) == temoins and not (temoins / n1).exists()


def test_page_des_copies_dans_une_version_d_essai(tmp_path):
    vraies = tmp_path / "vraies"
    n1 = fausse(vraies, DEBUT)
    temoins = copies.preparer_temoins(tmp_path / copies.TEMOINS, vraies)
    client = TestClient(creer_app(tmp_path / "essai.db", copies_temoins=temoins))
    info = client.get("/api/copies").json()
    assert info["temoins"] is True and [c["nom"] for c in info["copies"]] == [n1]
    assert client.post("/api/copies/nommer", json={"nom": n1, "titre": "Test"}).json()["titre"] == "Test"
    r = client.post("/api/copies/restaurer", json={"nom": n1})
    assert r.status_code == 400 and "version d'essai" in r.json()["detail"]
    assert client.post("/api/copies", json={"titre": "Faite en essai"}).json() == {"lance": True}
    for _ in range(100):
        info = client.get("/api/copies").json()
        if not info["en_cours"]:
            break
        time.sleep(0.05)
    assert not info["erreur"] and info["copies"][0]["titre"] == "Faite en essai"
    assert [c["nom"] for c in copies.lister(vraies)] == [n1] and not copies.lister(vraies)[0]["titre"]


def test_le_lanceur_donne_les_temoins_a_une_version_d_essai():
    lanceur = (ICI.parent / "omnipotent" / "__main__.py").read_text(encoding="utf-8")
    assert "copies.preparer_temoins(dossier_essai / copies.TEMOINS" in lanceur and "copies_temoins=temoins" in lanceur
    page = (SRC / "Copies.svelte").read_text(encoding="utf-8")
    assert "copies témoins" in page and "info.temoins" in page


def test_page_des_copies_sans_decalage_ni_clic_trop_rapide():
    page = (SRC / "Copies.svelte").read_text(encoding="utf-8")
    style = (SRC / "style.css").read_text(encoding="utf-8")
    # colonnes de largeur fixe : nommer ou confirmer ne décale rien
    assert "<colgroup>" in page and "table.copies { table-layout: fixed; }" in style
    # la question prend la place des boutons, « Annuler » vient avant « Oui », et « Oui » attend un instant
    for oui in ("Oui, supprimer", "Oui, restaurer"):
        bloc = page[:page.index(oui)].rsplit("question-copie", 1)[1]
        assert "Annuler" in bloc
    assert page.count("disabled={!confirmerPret}") == 2 and "setTimeout(() => (confirmerPret = true)" in page
    assert ".question-copie { display: inline-block; width:" in style
