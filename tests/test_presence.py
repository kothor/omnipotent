"""Présence (qui travaille, où) et voyant de synchronisation.

Comme dans test_synchro : deux copies du même dépôt de données (le PC et le cloud), reliées par git.
Les modules sont importés dans les tests, pour que chaque test échoue séparément sur l'ancien code.
"""

import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def postes(tmp_path):
    """Dépôt partagé avec l'échantillon, déjà récupéré sur le PC et dans le cloud."""
    from omnipotent.synchro import envoyer, recuperer
    git("init", "-q", "--bare", "-b", "main", str(tmp_path / "depot.git"))
    for poste in ("pc", "cloud"):
        git("clone", "-q", str(tmp_path / "depot.git"), str(tmp_path / poste))
    importer(ouvrir(tmp_path / "pc.db"), Export(ICI / "echantillon"))
    envoyer(tmp_path / "pc", tmp_path / "pc.db", "Import initial")
    recuperer(tmp_path / "cloud", tmp_path / "cloud.db")
    return tmp_path


def _editer(base, ancien, nouveau, auteur):
    from omnipotent.edition import Edition
    cx = ouvrir(base)
    Edition(cx, auteur).modifier(ancien, nom=nouveau)
    cx.close()


def _envois(t):
    return int(git("-C", str(t / "depot.git"), "rev-list", "--count", "main"))


def test_marque_du_pc_vue_du_cloud_puis_retiree(postes):
    from omnipotent.synchro import poser_presence, presences, retirer_presence
    t = postes
    avant = _envois(t)
    m = poser_presence(t / "pc", t / "pc.db", "pc", "Kothor")
    assert m["envoye"] and m["libelle"] == "Kothor travaille sur le PC"
    vues = presences(t / "cloud", distant=True)  # le cloud regarde sur GitHub, sans rien récupérer
    assert [(v["libelle"], v["active"]) for v in vues] == [("Kothor travaille sur le PC", True)]
    assert vues[0]["depuis"] == m["depuis"]
    assert retirer_presence(t / "pc", t / "pc.db", "pc")
    assert presences(t / "cloud", distant=True) == []
    assert _envois(t) == avant + 2  # deux petits envois pour toute la session
    assert not retirer_presence(t / "pc", t / "pc.db", "pc")  # déjà retirée : rien à faire


def test_marque_perimee_apres_quelques_heures_sans_signe_de_vie():
    from omnipotent import presence
    maintenant = datetime.now().astimezone()
    vieille = presence.marque("pc", "Kothor", maintenant - timedelta(hours=7))
    recente = presence.marque("cloud", "Claude", maintenant - timedelta(minutes=20))
    assert not presence.completer(vieille, maintenant)["active"]  # plantage sans « Quitter »
    assert presence.completer(recente, maintenant)["active"]
    marques = [presence.completer(m, maintenant) for m in (vieille, recente)]
    assert presence.avertissement(marques, "cloud") is None  # sa propre marque ne compte pas
    assert "Claude travaille dans le cloud" in presence.avertissement(marques, "pc")


def test_la_marque_ne_touche_ni_la_base_ni_les_changements_en_attente(postes, monkeypatch):
    import omnipotent.synchro as s
    t = postes
    _editer(t / "pc.db", "Nestor Makhno", "Nestor Makhno (pc)", "Kothor")  # pas encore envoyé
    s.poser_presence(t / "pc", t / "pc.db", "pc", "Kothor")
    assert s.non_envoyes(t / "pc.db") == 1  # toujours en attente : la marque ne l'a pas emporté
    # la base correspond toujours aux données : l'envoi n'a pas à tout réécrire
    assert s._lire_repere(t / "pc.db")[0] == s._version(t / "pc")

    def interdit(*a, **k):
        raise AssertionError("tout relire n'aurait pas dû être nécessaire")
    monkeypatch.setattr(s, "lire", interdit)
    s.recuperer(t / "cloud", t / "cloud.db")  # la marque arrive dans le cloud sans relecture complète
    r = s.synchroniser(t / "pc", t / "pc.db", "Kothor", poste="pc")
    assert r["envoye"] and r["message"] == "1 fiche : Nestor Makhno (pc)"
    s.recuperer(t / "cloud", t / "cloud.db")
    cx = ouvrir(t / "cloud.db")
    assert cx.execute("SELECT 1 FROM nom WHERE texte='Nestor Makhno (pc)'").fetchone()


def test_une_synchronisation_qui_envoie_remet_la_marque_a_l_heure(postes):
    import json

    import omnipotent.synchro as s
    from omnipotent import presence
    t = postes
    m = presence.marque("pc", "Kothor", datetime.now().astimezone() - timedelta(hours=5))
    presence.ecrire(t / "pc", m)
    git("-C", str(t / "pc"), "add", "-A")
    git("-C", str(t / "pc"), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "marque")
    _editer(t / "pc.db", "Nestor Makhno", "Nestor Makhno (pc)", "Kothor")
    assert s.synchroniser(t / "pc", t / "pc.db", "Kothor", poste="pc")["envoye"]
    lu = json.loads((t / "pc" / "presence" / "pc.json").read_text(encoding="utf-8"))
    assert lu["depuis"] == m["depuis"] and lu["vu_le"] > m["vu_le"]
    assert s.presences(t / "cloud", distant=True)[0]["active"]


def test_la_ligne_de_commande_avertit_avant_de_modifier(postes, capsys):
    from omnipotent.__main__ import main
    from omnipotent.synchro import poser_presence
    t = postes
    opts = ["--donnees", str(t / "cloud"), "--base", str(t / "cloud.db")]
    assert main([*opts, "modifier", "Nestor Makhno", "--nom", "Nestor Makhno (1)"]) == 0
    assert "Attention" not in capsys.readouterr().err  # personne sur le PC : pas d'avertissement
    poser_presence(t / "pc", t / "pc.db", "pc", "Kothor")
    assert main([*opts, "modifier", "Nestor Makhno (1)", "--nom", "Nestor Makhno (2)"]) == 0
    err = capsys.readouterr().err
    assert "Attention : Kothor travaille sur le PC depuis le" in err
    assert main([*opts, "presence"]) == 0
    assert "Kothor travaille sur le PC" in capsys.readouterr().out
    # Claude pose sa marque dans le cloud ; le PC la verra
    assert main([*opts, "presence", "poser"]) == 0
    assert "Claude travaille dans le cloud" in capsys.readouterr().out
    assert main([*opts, "presence", "retirer"]) == 0
    assert "Marque retirée" in capsys.readouterr().out


def _attendre(client):
    for _ in range(300):
        etat = client.get("/api/etat").json()
        if not etat["travail"]["en_cours"]:
            return etat
        time.sleep(0.1)
    raise AssertionError("la synchronisation ne se termine pas")


def test_interface_pose_la_marque_a_l_ouverture_et_la_retire_en_quittant(postes):
    from omnipotent.api import creer_app
    from omnipotent.synchro import poser_presence, presences
    t = postes
    arrets = []
    client = TestClient(creer_app(t / "pc.db", t / "pc", "Kothor", recuperer_au_demarrage=True, poste="pc",
                                  arreter=lambda: arrets.append(1), sauvegarde_auto=180, surveillance=0))
    etat = _attendre(client)
    assert not etat["travail"]["erreur"] and etat["presences"] == []
    assert [v["libelle"] for v in presences(t / "cloud", distant=True)] == ["Kothor travaille sur le PC"]
    # Claude se signale dans le cloud : l'interface l'affiche après la synchronisation suivante
    poser_presence(t / "cloud", t / "cloud.db", "cloud", "Claude")
    client.post("/api/synchro")
    etat = _attendre(client)
    assert [p["libelle"] for p in etat["presences"]] == ["Claude travaille dans le cloud"]
    assert client.post("/api/arreter").json() == {"arrete": True} and arrets == [1]
    assert [v["poste"] for v in presences(t / "cloud", distant=True)] == ["cloud"]  # celle du PC est partie


def test_voyant_vert_orange_rouge(postes):
    from omnipotent.api import creer_app
    t = postes
    client = TestClient(creer_app(t / "pc.db", t / "pc", "Kothor", recuperer_au_demarrage=True, poste="pc",
                                  sauvegarde_auto=180, surveillance=0))
    v = _attendre(client)["voyant"]
    assert v["couleur"] == "vert" and v["le"] and "toutes les 3 minutes" in v["detail"]
    o = client.get("/api/objets/Nestor Makhno").json()["id"]
    client.patch(f"/api/objets/{o}", json={"nom": "Nestor Makhno (pc)"})
    assert client.get("/api/etat").json()["voyant"]["couleur"] == "orange"
    # GitHub injoignable : rouge, avec la raison au survol
    git("-C", str(t / "pc"), "remote", "set-url", "origin", str(t / "introuvable.git"))
    client.post("/api/synchro")
    v = _attendre(client)["voyant"]
    assert v["couleur"] == "rouge" and v["detail"].startswith("Pas d'internet")
    git("-C", str(t / "pc"), "remote", "set-url", "origin", str(t / "depot.git"))
    client.post("/api/synchro")
    assert _attendre(client)["voyant"]["couleur"] == "vert"  # l'échec s'efface à la réussite suivante


def test_raison_lisible_des_echecs():
    from omnipotent.synchro import raison_echec
    assert raison_echec("git fetch a échoué :\nfatal: unable to access 'https://github.com/…': Could not "
                        "resolve host: github.com").startswith("Pas d'internet")
    assert raison_echec("Conflit : la même fiche a été modifiée des deux côtés…").startswith("Conflit")


def test_une_marque_pas_encore_envoyee_ne_compte_pas_comme_changement(postes):
    """Quitter ne doit pas parler de changements quand il n'y a qu'une marque de présence en attente
    (signalé par Kothor : « il considère qu'il y a des changements non synchronisés, alors que j'ai rien touché »)."""
    from omnipotent.synchro import a_envoyer, poser_presence
    t = postes
    git("-C", str(t / "pc"), "remote", "set-url", "origin", str(t / "introuvable.git"))
    assert not poser_presence(t / "pc", t / "pc.db", "pc", "Kothor")["envoye"]  # restée sur le PC
    assert not a_envoyer(t / "pc", t / "pc.db")
    _editer(t / "pc.db", "Nestor Makhno", "Nestor Makhno (pc)", "Kothor")
    assert a_envoyer(t / "pc", t / "pc.db")  # un vrai changement, lui, compte


def test_quitter_dit_ce_qui_n_est_pas_synchronise(postes):
    from omnipotent.api import creer_app
    t = postes
    client = TestClient(creer_app(t / "pc.db", t / "pc", "Kothor", recuperer_au_demarrage=True, poste="pc",
                                  sauvegarde_auto=180, surveillance=0))
    etat = _attendre(client)
    assert etat["a_envoyer"] is False and etat["en_attente"] == ""
    _editer(t / "pc.db", "Nestor Makhno", "Nestor Makhno (pc)", "Kothor")
    etat = client.get("/api/etat").json()
    assert etat["en_attente"] == "1 fiche modifiée : Nestor Makhno (pc) (Personnage)"
    assert etat["voyant"]["detail"].startswith("1 fiche modifiée : Nestor Makhno (pc)")
