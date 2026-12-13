"""Fichiers joints aux fiches (images, cartes…) : rangés avec les données, synchronisés, affichés."""

import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import donnees, fichiers
from omnipotent import edition as ed
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer
from omnipotent.synchro import envoyer, recuperer

ICI = Path(__file__).parent
RACINE = ICI.parent
# une vraie petite image PNG (1×1 pixel)
PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
                    "0000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def git(*args, cwd=None):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def test_joindre_et_retirer_avec_historique(cx, tmp_path):
    chemin = fichiers.ranger(tmp_path, PNG, "Carte du royaume.PNG")
    assert (tmp_path / chemin).read_bytes() == PNG
    assert fichiers.ranger(tmp_path, PNG, "autre nom.png") == chemin  # même contenu : stocké une seule fois
    e = ed.Edition(cx, "Kothor")
    o = e.joindre("Talike Panipo", chemin, "Carte du royaume.PNG")
    f = ed.fiche(cx, o)
    assert f["fichiers"] == [{"chemin": chemin, "type_mime": "image/png", "legende": "Carte du royaume.PNG",
                              "url": "/api/fichiers/" + chemin, "image": True, "dans_la_note": False}]
    assert ed.historique(cx, o, 1)[0]["resume"] == "fichier joint : Carte du royaume.PNG"
    assert "Carte du royaume.PNG : fichier:" + chemin in ed.fiche_en_texte(f)
    with pytest.raises(ed.ErreurEdition, match="déjà joint"):
        e.joindre(o, chemin, "x.png")
    e.detacher(o, chemin)
    assert ed.fiche(cx, o)["fichiers"] == []
    assert ed.historique(cx, o, 1)[0]["resume"] == "fichier retiré : Carte du royaume.PNG"
    with pytest.raises(ed.ErreurEdition, match="chemin de fichier invalide"):
        e.joindre(o, "../../secret.txt", "secret.txt")


def test_image_affichee_dans_la_note_pas_repetee(cx, tmp_path):
    chemin = fichiers.ranger(tmp_path, PNG, "carte.png")
    e = ed.Edition(cx, "Kothor")
    o = e.joindre("Talike Panipo", chemin, "carte.png")
    e.modifier(o, note=f"La carte :\n\n![Carte](fichier:{chemin})")
    f = ed.fiche(cx, o)
    assert f"![Carte](/api/fichiers/{chemin})" in f["note_affichee"]
    assert f["note"].endswith(f"(fichier:{chemin})")  # la note enregistrée ne change pas
    assert f["fichiers"][0]["dans_la_note"]


def test_fichier_trop_gros_ou_vide_refuse(tmp_path, monkeypatch):
    monkeypatch.setattr(fichiers, "TAILLE_MAX", 10)
    with pytest.raises(fichiers.ErreurFichier, match="au plus"):
        fichiers.ranger(tmp_path, PNG, "gros.png")
    with pytest.raises(fichiers.ErreurFichier, match="vide"):
        fichiers.ranger(tmp_path, b"", "vide.png")
    assert not list(tmp_path.rglob("*.png"))


def test_aller_retour_par_les_fichiers_texte(cx, tmp_path):
    chemin = fichiers.ranger(tmp_path / "d" / "fichiers", PNG, "carte.png")
    o = ed.Edition(cx, "Kothor").joindre("Talike Panipo", chemin, "carte.png", "Carte du royaume")
    donnees.ecrire(cx, tmp_path / "d")
    relue = donnees.lire(tmp_path / "d")
    assert ed.fiche(relue, o)["fichiers"][0]["legende"] == "Carte du royaume"


@pytest.fixture
def client(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    (tmp_path / "donnees").mkdir()
    return TestClient(creer_app(base, tmp_path / "donnees", auteur="Kothor")), tmp_path


def test_api_envoyer_lire_retirer(client):
    c, t = client
    r = c.post("/api/objets/Talike Panipo/fichiers", params={"nom": "carte.png"}, content=PNG)
    assert r.status_code == 200, r.text
    chemin = r.json()["chemin"]
    assert (t / "donnees" / "fichiers" / chemin).read_bytes() == PNG  # rangé avec les données
    f = c.get("/api/objets/Talike Panipo").json()
    assert [x["chemin"] for x in f["fichiers"]] == [chemin]
    lu = c.get(f["fichiers"][0]["url"])
    assert lu.status_code == 200 and lu.content == PNG
    assert lu.headers["content-type"] == "image/png"
    assert lu.headers["content-security-policy"] == "sandbox"  # jamais exécuté comme une page
    # rien d'autre du disque n'est lisible
    assert c.get("/api/fichiers/../test.db").status_code == 404
    assert c.get("/api/fichiers/ab/0123456789abcdef01234567.png").status_code == 404
    r = c.post("/api/objets/Talike Panipo/fichiers/retirer", json={"chemin": chemin})
    assert r.status_code == 200
    assert c.get("/api/objets/Talike Panipo").json()["fichiers"] == []
    assert c.post("/api/objets/Talike Panipo/fichiers", params={"nom": "vide.png"}, content=b"").status_code == 400


def test_api_essai_lit_les_images_des_vraies_donnees(tmp_path):
    base = tmp_path / "essai.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    vraies = tmp_path / "omnipotent-donnees" / "fichiers"
    chemin = fichiers.ranger(vraies, PNG, "carte.png")
    c = TestClient(creer_app(base, None, auteur="Kothor", fichiers_lecture=[vraies]))
    assert c.get("/api/fichiers/" + chemin).content == PNG
    # une image jointe dans l'essai n'est pas écrite dans les vraies données
    autre = PNG + b"essai"
    r = c.post("/api/objets/Talike Panipo/fichiers", params={"nom": "essai.png"}, content=autre)
    assert not (vraies / r.json()["chemin"]).exists()
    assert c.get("/api/fichiers/" + r.json()["chemin"]).content == autre


def test_image_synchronisee_du_pc_vers_le_cloud(tmp_path, monkeypatch):
    git("init", "-q", "--bare", "-b", "main", str(tmp_path / "depot.git"))
    for poste in ("pc", "cloud"):
        git("clone", "-q", str(tmp_path / "depot.git"), str(tmp_path / poste))
    importer(ouvrir(tmp_path / "pc.db"), Export(ICI / "echantillon"))
    envoyer(tmp_path / "pc", tmp_path / "pc.db", "Import initial")
    recuperer(tmp_path / "cloud", tmp_path / "cloud.db")
    # sur le PC : une image jointe (écrite tout de suite dans les données, pas encore envoyée)
    chemin = fichiers.ranger(tmp_path / "pc" / "fichiers", PNG, "carte.png")
    ed.Edition(ouvrir(tmp_path / "pc.db"), "Kothor").joindre("Talike Panipo", chemin, "carte.png")
    # récupérer avant d'envoyer ne bloque pas (le fichier neuf n'est pas un « changement non envoyé »)
    recuperer(tmp_path / "pc", tmp_path / "pc.db")
    assert envoyer(tmp_path / "pc", tmp_path / "pc.db", "Carte")
    # dans le cloud : l'image arrive, et seule la fiche changée est relue
    import omnipotent.synchro as s

    def interdit(*a, **k):
        raise AssertionError("tout relire n'aurait pas dû être nécessaire")
    monkeypatch.setattr(s, "lire", interdit)
    assert recuperer(tmp_path / "cloud", tmp_path / "cloud.db")
    assert (tmp_path / "cloud" / "fichiers" / chemin).read_bytes() == PNG
    cx = ouvrir(tmp_path / "cloud.db")
    assert [x["chemin"] for x in ed.fiche(cx, ed.resoudre(cx, "Talike Panipo"))["fichiers"]] == [chemin]


def test_ligne_de_commande_joindre(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    (tmp_path / "carte.png").write_bytes(PNG)
    (tmp_path / "donnees").mkdir()
    commun = [sys.executable, "-m", "omnipotent", "--base", str(base), "--donnees", str(tmp_path / "donnees")]
    r = subprocess.run([*commun, "joindre", "Talike Panipo", str(tmp_path / "carte.png"), "--legende", "Carte"],
                       capture_output=True, text=True, cwd=RACINE, check=False)
    assert r.returncode == 0, r.stderr
    chemin = r.stdout.split("fichier:")[1].split()[0]
    assert (tmp_path / "donnees" / "fichiers" / chemin).read_bytes() == PNG
    lu = subprocess.run([*commun, "lire", "Talike Panipo"], capture_output=True, text=True, cwd=RACINE, check=False)
    assert f"Carte : fichier:{chemin}" in lu.stdout
    r = subprocess.run([*commun, "detacher", "Talike Panipo", f"fichier:{chemin}"], capture_output=True, text=True,
                       cwd=RACINE, check=False)
    assert r.returncode == 0, r.stderr


def test_interface_affiche_les_fichiers_joints():
    fiche = (RACINE / "interface" / "src" / "Fiche.svelte").read_text(encoding="utf-8")
    assert "<Fichiers {f} {edition}" in fiche
    composant = (RACINE / "interface" / "src" / "Fichiers.svelte").read_text(encoding="utf-8")
    assert "aJoindre" in composant and "aDetacher" in composant
    # hors édition, les images sont dans l'encart (même pour une fiche dont le type n'a pas d'encart)
    assert "(f.encart?.length || images.length) && !edition" in fiche and 'class="encart-image"' in fiche
    assert "Copier pour la note" not in composant
    assert 'accept={FORMATS}' in composant
    assert "d.joindre" in fiche and "d.detacher" in fiche  # envoyés par « Enregistrer », pas avant


def test_seules_les_images_sont_acceptees(tmp_path):
    for nom, contenu in (("notes.txt", b"bonjour"), ("carte.svg", b"<svg/>"), ("rapport.pdf", b"%PDF-1.4"),
                         ("faux.png", b"pas une image"), ("sans-extension", PNG)):
        with pytest.raises(fichiers.ErreurFichier):
            fichiers.ranger(tmp_path, contenu, nom)
    assert not any(tmp_path.rglob("*"))
    jpg = b"\xff\xd8\xff\xe0" + b"\x00" * 20
    assert fichiers.ranger(tmp_path, jpg, "photo.JPG").endswith(".jpg")
    ico = b"\x00\x00\x01\x00\x01\x00" + b"\x00" * 20
    assert fichiers.ranger(tmp_path, ico, "logo.ico").endswith(".ico")
    with pytest.raises(fichiers.ErreurFichier):
        fichiers.ranger(tmp_path, PNG, "faux.ico")


def test_annuler_n_ajoute_rien_enregistrer_joint(client):
    c, t = client
    r = c.post("/api/fichiers", params={"nom": "carte.png"}, content=PNG)
    assert r.status_code == 200, r.text
    chemin = r.json()["chemin"]
    assert c.get(r.json()["url"]).content == PNG  # aperçu dans le formulaire
    # rien n'est joint ni rangé dans les données tant qu'on n'a pas enregistré (« Annuler » s'arrête là)
    assert c.get("/api/objets/Talike Panipo").json()["fichiers"] == []
    assert not (t / "donnees" / "fichiers").exists()
    # « Enregistrer » : jointe, rangée dans les données, plus en attente
    r = c.post("/api/objets/Talike Panipo/enregistrer",
               json={"joindre": [{"chemin": chemin, "nom": "carte.png", "legende": "carte.png"}]})
    assert r.status_code == 200, r.text
    assert [x["chemin"] for x in c.get("/api/objets/Talike Panipo").json()["fichiers"]] == [chemin]
    assert (t / "donnees" / "fichiers" / chemin).read_bytes() == PNG
    assert not (t / fichiers.ATTENTE / chemin).exists()
    # retirer passe aussi par « Enregistrer »
    r = c.post("/api/objets/Talike Panipo/enregistrer", json={"detacher": [chemin]})
    assert r.status_code == 200, r.text
    assert c.get("/api/objets/Talike Panipo").json()["fichiers"] == []
    # une image refusée (pas une image) : message clair
    r = c.post("/api/fichiers", params={"nom": "notes.txt"}, content=b"bonjour")
    assert r.status_code == 400 and "pas une image" in r.json()["detail"]


def test_images_en_attente_effacees_au_lancement(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    restes = tmp_path / fichiers.ATTENTE / "ab"
    restes.mkdir(parents=True)
    (restes / "vieux.png").write_bytes(PNG)
    creer_app(base, None, auteur="Kothor")
    assert not (tmp_path / fichiers.ATTENTE).exists()
