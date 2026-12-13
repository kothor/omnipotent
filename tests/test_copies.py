"""Copies de sauvegarde datées (étape 12) : copie zip hors git, une par jour, ménage, restauration."""

import json
import subprocess
import time
import zipfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import copies
from omnipotent.__main__ import main
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.edition import Edition
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer
from omnipotent.synchro import envoyer, recuperer, synchroniser

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"


def git(*args):
    subprocess.run(["git", *args], check=True, capture_output=True)


@pytest.fixture
def poste(tmp_path):
    """Un PC et un cloud synchronisés ; le PC a l'échantillon dans sa base et ses données."""
    git("init", "-q", "--bare", "-b", "main", str(tmp_path / "depot.git"))
    for p in ("pc", "cloud"):
        git("clone", "-q", str(tmp_path / "depot.git"), str(tmp_path / p))
    importer(ouvrir(tmp_path / "pc.db"), Export(ICI / "echantillon"))
    envoyer(tmp_path / "pc", tmp_path / "pc.db", "Import initial")
    (tmp_path / "pc" / "presence").mkdir(exist_ok=True)
    (tmp_path / "pc" / "presence" / "pc.json").write_text("{}", encoding="utf-8")
    git("-C", str(tmp_path / "pc"), "add", "-A")
    git("-C", str(tmp_path / "pc"), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "présence")
    return tmp_path


def renommer(base, ancien, nouveau):
    cx = ouvrir(base)
    Edition(cx, "Kothor").modifier(ancien, nom=nouveau)
    cx.close()


def existe(base, nom) -> bool:
    cx = ouvrir(base)
    r = cx.execute("SELECT 1 FROM nom WHERE texte = ?", (nom,)).fetchone()
    cx.close()
    return r is not None


def contenu(zip_, nom) -> bool:
    with zipfile.ZipFile(zip_) as z:
        return any(nom in z.read(n).decode("utf-8") for n in z.namelist() if n.startswith("objets/"))


def test_copie_datee_hors_git_avec_fiches_catalogues_et_manifeste(poste):
    t = poste
    c = copies.faire_copie(t / "pc", t / "pc.db", t / "copies", maintenant=datetime(2026, 12, 13, 17, 55, 2, tzinfo=UTC))
    assert c["nom"] == "copie-2026-12-13_175502.zip" and c["raison"] == "à la demande"
    with zipfile.ZipFile(t / "copies" / c["nom"]) as z:
        noms = z.namelist()
        manifeste = json.loads(z.read("copie.json"))
    fiches = sum(1 for n in noms if n.startswith("objets/") and n.endswith(".json"))
    assert fiches > 100 and c["fiches"] == fiches == manifeste["fiches"]
    assert "catalogues/type.jsonl" in noms
    assert not any(n.startswith(("presence/", ".git")) for n in noms)  # ni marques de présence, ni git
    assert copies.lister(t / "copies")[0]["nom"] == c["nom"]
    assert copies.dossier_par_defaut(t / "pc") == (t / "omnipotent-copies").resolve()


def test_la_copie_contient_les_changements_pas_encore_envoyes(poste):
    t = poste
    renommer(t / "pc.db", "Talike Panipo", "Talike Panipo (pas encore envoyé)")
    c = copies.faire_copie(t / "pc", t / "pc.db", t / "copies")
    assert contenu(t / "copies" / c["nom"], "Talike Panipo (pas encore envoyé)")
    # le changement part ensuite normalement, avec son message
    r = synchroniser(t / "pc", t / "pc.db")
    assert r["envoye"]
    recuperer(t / "cloud", t / "cloud.db")
    assert existe(t / "cloud.db", "Talike Panipo (pas encore envoyé)")


def _copie(quand, raison):
    return {"nom": f"copie-{quand:%Y-%m-%d_%H%M%S}.zip", "raison": raison}


def test_a_garder_les_5_plus_recentes_de_chaque_sorte():
    debut = datetime(2026, 9, 1, 9, 0, 0, tzinfo=UTC)
    quotidiennes = [_copie(debut + timedelta(days=j), "quotidienne") for j in range(90)]
    demandes = [_copie(debut + timedelta(days=j, hours=2), "à la demande") for j in range(0, 90, 3)]
    avant = [_copie(debut + timedelta(days=j, hours=3), f"avant la restauration de la copie du {j}") for j in range(8)]
    illisible = [_copie(debut + timedelta(days=89, hours=5), "illisible")]  # comptée « à la demande »
    garder = copies.a_garder(quotidiennes + demandes + avant + illisible)
    assert len(garder) == 6 + 4 + 5 + 5
    assert garder >= {c["nom"] for c in quotidiennes[-6:] + demandes[-4:] + avant[-5:] + illisible}
    # 4 hebdomadaires : la plus récente de chacune des 4 semaines d'avant pas déjà représentées
    hebdo = {c["nom"] for c in quotidiennes} & garder - {c["nom"] for c in quotidiennes[-6:]}
    semaines = {date.fromisoformat(n[6:16]).isocalendar()[:2] for n in hebdo}
    recentes = {date.fromisoformat(c["nom"][6:16]).isocalendar()[:2] for c in quotidiennes[-6:]}
    assert len(hebdo) == 4 and len(semaines) == 4 and not semaines & recentes
    assert copies.sorte("avant la restauration de la copie du 12/12/2026 à 9 h 00") == "avant une restauration"
    # on compte les copies, pas le calendrier : deux mois sans copie, les anciennes restent
    vieilles = [_copie(datetime(2026, 6, j, 10, tzinfo=UTC), "quotidienne") for j in range(1, 5)]
    assert copies.a_garder(vieilles + [_copie(datetime(2026, 12, 13, 10, tzinfo=UTC), "quotidienne")]) >= {
        c["nom"] for c in vieilles}


def test_copie_du_jour_une_seule_fois_et_menage(poste):
    t = poste
    d = t / "copies"
    d.mkdir()
    for j in range(1, 20):  # anciennes copies (contenu quelconque)
        (d / f"copie-2026-11-{j:02d}_120000.zip").write_bytes(b"")
    (d / "copie-2026-11-30_120000.zip.partielle").write_bytes(b"")  # copie interrompue
    (d / "autre.txt").write_text("à ne pas toucher", encoding="utf-8")
    midi = datetime(2026, 12, 13, 12, 0, 0, tzinfo=UTC)
    assert copies.copie_du_jour(t / "pc", t / "pc.db", d, maintenant=midi)["raison"] == "quotidienne"
    assert copies.copie_du_jour(t / "pc", t / "pc.db", d, maintenant=midi + timedelta(hours=3)) is None
    restants = sorted(f.name for f in d.iterdir())
    assert "autre.txt" in restants and not any(n.endswith(".partielle") for n in restants)
    # la quotidienne d'aujourd'hui + les 5 plus récentes des anciennes (illisibles : comptées « à la demande »)
    assert len([n for n in restants if n.endswith(".zip")]) == 6


def test_restaurer_remet_l_etat_de_la_copie_et_garde_l_etat_d_avant(poste):
    t = poste
    ancienne = copies.faire_copie(t / "pc", t / "pc.db", t / "copies", maintenant=datetime(2026, 12, 12, 9, 0, 0, tzinfo=UTC))
    renommer(t / "pc.db", "Talike Panipo", "Talike Panipo (abîmé)")
    envoyer(t / "pc", t / "pc.db", "Erreur")
    renommer(t / "pc.db", "Redopulil", "Redopulil (pas envoyé)")
    r = copies.restaurer(t / "pc", t / "pc.db", t / "copies", ancienne["nom"],
                         maintenant=datetime(2026, 12, 13, 10, 0, 0, tzinfo=UTC))
    assert existe(t / "pc.db", "Talike Panipo") and not existe(t / "pc.db", "Talike Panipo (abîmé)")
    assert existe(t / "pc.db", "Redopulil")
    # l'état d'avant (y compris ce qui n'était pas envoyé) est dans la copie faite juste avant
    avant = t / "copies" / r["avant"]["nom"]
    assert r["avant"]["raison"].startswith("avant la restauration de la copie du 12/12/2026")
    assert contenu(avant, "Talike Panipo (abîmé)") and contenu(avant, "Redopulil (pas envoyé)")
    assert (t / "pc" / "presence" / "pc.json").exists()  # marques de présence intactes
    # la restauration est enregistrée, puis envoyée par la synchronisation suivante
    journal = subprocess.run(["git", "-C", str(t / "pc"), "log", "-3", "--format=%s"], capture_output=True,
                             text=True, check=True).stdout
    assert "Restauration de la copie de sauvegarde du 12/12/2026" in journal
    assert synchroniser(t / "pc", t / "pc.db")["envoye"]
    recuperer(t / "cloud", t / "cloud.db")
    assert existe(t / "cloud.db", "Talike Panipo") and not existe(t / "cloud.db", "Redopulil (pas envoyé)")
    # et la restauration s'annule en restaurant la copie d'avant
    copies.restaurer(t / "pc", t / "pc.db", t / "copies", r["avant"]["nom"])
    assert existe(t / "pc.db", "Talike Panipo (abîmé)")


def test_restauration_refuse_une_copie_suspecte(poste):
    t = poste
    d = t / "copies"
    d.mkdir()
    with zipfile.ZipFile(d / "copie-2026-12-13_100000.zip", "w") as z:
        z.writestr("copie.json", "{}")
        z.writestr("objets/ab/x.json", "{}")
        z.writestr("../dehors.txt", "non")
    with pytest.raises(copies.ErreurCopie, match="suspecte"):
        copies.restaurer(t / "pc", t / "pc.db", d, "copie-2026-12-13_100000.zip")
    assert not (t / "dehors.txt").exists() and existe(t / "pc.db", "Talike Panipo")
    with pytest.raises(copies.ErreurCopie, match="introuvable"):
        copies.restaurer(t / "pc", t / "pc.db", d, "../copie-2026-12-13_100000.zip")


def _attendre(condition):
    for _ in range(600):
        if condition():
            return
        time.sleep(0.05)
    raise AssertionError("trop long")


def test_copies_par_l_interface(poste):
    t = poste
    client = TestClient(creer_app(t / "pc.db", t / "pc", copie_quotidienne=True))
    # la copie du jour se fait toute seule au lancement
    _attendre(lambda: client.get("/api/copies").json()["copies"])
    info = client.get("/api/copies").json()
    assert info["copies"][0]["raison"] == "quotidienne" and info["dossier"].endswith("omnipotent-copies")
    premiere = info["copies"][0]["nom"]
    time.sleep(1.1)  # nom à la seconde près
    assert client.post("/api/copies").json() == {"lance": True}
    _attendre(lambda: not client.get("/api/copies").json()["en_cours"])
    assert len(client.get("/api/copies").json()["copies"]) == 2  # toutes celles du jour sont gardées
    o = client.get("/api/objets/Talike Panipo").json()["id"]
    client.patch(f"/api/objets/{o}", json={"nom": "Talike Panipo (après)"})
    assert client.post("/api/copies/restaurer", json={"nom": "x.zip"}).status_code == 400
    assert client.post("/api/copies/restaurer", json={"nom": premiere}).json() == {"lance": True}
    _attendre(lambda: not client.get("/api/etat").json()["travail"]["en_cours"])
    etat = client.get("/api/etat").json()
    assert not etat["travail"]["erreur"] and etat["travail"]["resultat"]["recupere"] is True
    assert etat["travail"]["resultat"]["envoi"]["envoye"] is True  # partie au cloud
    assert client.get("/api/objets/Talike Panipo").json()["id"] == o
    recuperer(t / "cloud", t / "cloud.db")
    assert existe(t / "cloud.db", "Talike Panipo") and not existe(t / "cloud.db", "Talike Panipo (après)")


def test_pas_de_copies_dans_une_version_d_essai(tmp_path):
    client = TestClient(creer_app(tmp_path / "essai.db"))
    assert client.get("/api/copies").status_code == 400


def test_commandes_copie_copies_restaurer(poste, capsys):
    t = poste
    commun = ["--donnees", str(t / "pc"), "--base", str(t / "pc.db")]
    assert main([*commun, "copie", "--dossier", str(t / "c")]) == 0
    nom = copies.lister(t / "c")[0]["nom"]
    assert main([*commun, "copies", "--dossier", str(t / "c")]) == 0
    assert nom in capsys.readouterr().out
    renommer(t / "pc.db", "Talike Panipo", "Talike Panipo (cli)")
    assert main([*commun, "restaurer-copie", nom, "--dossier", str(t / "c")]) == 0
    assert "envoyer" in capsys.readouterr().out and existe(t / "pc.db", "Talike Panipo")
    assert main([*commun, "restaurer-copie", "copie-1999-01-01_000000.zip", "--dossier", str(t / "c")]) == 1


def test_page_des_copies_dans_l_interface():
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    page = (SRC / "Copies.svelte").read_text(encoding="utf-8")
    api = (SRC / "api.js").read_text(encoding="utf-8")
    assert 'href="#/copies"' in app and "<Copies" in app and "omnipotent:suivre" in app
    assert "Faire une copie maintenant" in page and "Oui, restaurer" in page
    assert "/api/copies/restaurer" in api


# restauration rapide : seuls les fichiers qui diffèrent sont réécrits, la base n'est pas relue en entier -------

@pytest.fixture
def sans_relecture(monkeypatch):
    """Une relecture complète de la base ferait échouer le test."""
    def interdit(*_a, **_k):
        raise AssertionError("relecture complète de la base")
    monkeypatch.setattr(copies, "lire", interdit)


def _empreintes(dossier):
    return {f: f.stat().st_mtime_ns for f in (dossier / "objets").rglob("*.json")}


def test_restauration_ne_reecrit_que_les_fiches_qui_different(poste, sans_relecture, monkeypatch):
    t = poste
    # git sait ce qui a changé depuis la copie : pas besoin de comparer les 68 000 fichiers un par un
    monkeypatch.setattr(copies, "_comparer", lambda *_: (_ for _ in ()).throw(AssertionError("comparaison lente")))
    c = copies.faire_copie(t / "pc", t / "pc.db", t / "copies", maintenant=datetime(2026, 12, 12, 9, 0, 0, tzinfo=UTC))
    renommer(t / "pc.db", "Talike Panipo", "Talike Panipo (abîmé)")
    envoyer(t / "pc", t / "pc.db", "Erreur")
    avant = _empreintes(t / "pc")
    time.sleep(0.05)
    r = copies.restaurer(t / "pc", t / "pc.db", t / "copies", c["nom"])
    apres = _empreintes(t / "pc")
    reecrites = [f for f in apres if apres[f] != avant.get(f)]
    assert len(reecrites) == 1 and r["fiches"] == 1
    assert existe(t / "pc.db", "Talike Panipo") and not existe(t / "pc.db", "Talike Panipo (abîmé)")


def test_restauration_rapide_efface_les_fiches_creees_depuis_et_remet_les_catalogues(poste, sans_relecture):
    t = poste
    c = copies.faire_copie(t / "pc", t / "pc.db", t / "copies", maintenant=datetime(2026, 12, 12, 9, 0, 0, tzinfo=UTC))
    cx = ouvrir(t / "pc.db")
    ed = Edition(cx, "Kothor")
    nouvelle = ed.creer("Personnage", "Fiche créée après la copie")
    ed.creer_type_relation("lien-apres-copie", "Lien après la copie")
    cx.close()
    envoyer(t / "pc", t / "pc.db", "Après la copie")
    r = copies.restaurer(t / "pc", t / "pc.db", t / "copies", c["nom"])
    assert r["fiches"] == 1 and not existe(t / "pc.db", "Fiche créée après la copie")
    cx = ouvrir(t / "pc.db")
    assert cx.execute("SELECT 1 FROM objet WHERE id=?", (nouvelle,)).fetchone() is None
    assert cx.execute("SELECT 1 FROM type_relation WHERE code='lien-apres-copie'").fetchone() is None
    cx.close()
    # la base mise à jour fiche par fiche est identique à une base relue entièrement
    assert synchroniser(t / "pc", t / "pc.db")["envoye"]
    recuperer(t / "cloud", t / "cloud.db")
    assert not existe(t / "cloud.db", "Fiche créée après la copie") and existe(t / "cloud.db", "Talike Panipo")


def test_restauration_remet_une_fiche_effacee_et_les_images_absentes(poste, sans_relecture):
    """Fichiers changés à la main (hors git) : comparaison fichier par fichier avec la copie."""
    t = poste
    c = copies.faire_copie(t / "pc", t / "pc.db", t / "copies")
    with zipfile.ZipFile(t / "copies" / c["nom"], "a") as z:  # une image dans la copie, absente des données
        z.writestr("fichiers/ab/abcdef0123456789abcdef01.png", b"\x89PNG\r\n\x1a\nimage")
    cx = ouvrir(t / "pc.db")
    ident = cx.execute("SELECT objet_id FROM nom WHERE texte = 'Talike Panipo'").fetchone()[0]
    cx.close()
    fiche = next((t / "pc" / "objets").rglob(f"{ident}.json"))
    fiche.unlink()
    from omnipotent.donnees import mettre_a_jour
    cx = ouvrir(t / "pc.db")
    mettre_a_jour(cx, t / "pc", [], [fiche.relative_to(t / "pc").as_posix()])
    cx.close()
    cx = ouvrir(t / "pc.db")
    assert cx.execute("SELECT 1 FROM objet WHERE id=?", (ident,)).fetchone() is None
    cx.close()
    copies.restaurer(t / "pc", t / "pc.db", t / "copies", c["nom"])
    assert fiche.exists() and existe(t / "pc.db", "Talike Panipo")
    assert (t / "pc" / "fichiers" / "ab" / "abcdef0123456789abcdef01.png").exists()


def test_au_plus_5_copies_de_chaque_sorte_la_plus_ancienne_part_aussitot(poste):
    """Limites écrites en dur : même en cliquant 50 fois « Faire une copie maintenant », pas plus de 5 copies
    à la demande ; chaque nouvelle copie efface aussitôt la plus ancienne de la même sorte, pas une autre."""
    t = poste
    midi = datetime(2026, 12, 13, 12, 0, 0, tzinfo=UTC)
    for j in range(6):
        copies.copie_du_jour(t / "pc", t / "pc.db", t / "c", maintenant=midi - timedelta(days=j))
    assert len(copies.lister(t / "c")) == 6
    for s in range(7):
        copies.faire_copie(t / "pc", t / "pc.db", t / "c", maintenant=midi + timedelta(hours=1, seconds=s))
        copies.nettoyer(t / "c")
        demandes = [c for c in copies.lister(t / "c") if c["raison"] == "à la demande"]
        assert len(demandes) == min(s + 1, 5) and demandes[0]["nom"].endswith(f"13000{s}.zip")
    restantes = copies.lister(t / "c")
    assert [c["nom"][-10:-4] for c in restantes if c["raison"] == "à la demande"] == [
        "130006", "130005", "130004", "130003", "130002"]
    assert len([c for c in restantes if c["raison"] == "quotidienne"]) == 6  # les quotidiennes intactes


def test_deux_copies_dans_la_meme_seconde_ne_s_ecrasent_pas(poste):
    t = poste
    midi = datetime(2026, 12, 13, 12, 0, 0, tzinfo=UTC)
    a = copies.faire_copie(t / "pc", t / "pc.db", t / "c", maintenant=midi)
    b = copies.faire_copie(t / "pc", t / "pc.db", t / "c", maintenant=midi)
    assert a["nom"] == "copie-2026-12-13_120000.zip" and b["nom"] == "copie-2026-12-13_120001.zip"
    # restaurer juste après la copie : la copie « avant » ne remplace pas celle qu'on restaure (refusé sous Windows)
    r = copies.restaurer(t / "pc", t / "pc.db", t / "c", b["nom"], maintenant=midi + timedelta(seconds=1))
    assert r["avant"]["nom"] == "copie-2026-12-13_120002.zip" and (t / "c" / b["nom"]).exists()
