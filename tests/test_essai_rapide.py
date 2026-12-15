"""« Essayer une PR » en quelques secondes sous Windows : port vérifié sans attendre, lectures GitHub en même
temps, et un essai qui tourne encore après un redémarrage d'omnipotent est retrouvé (le panneau n'attend plus
sans fin)."""

import json
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from omnipotent import essai as es
from omnipotent.base import ouvrir
from tests.test_essai import CODE, adresse_github, attendre, faux_github, faux_telechargement, port_libre
from tests.test_essai import depots as _depots

depots = _depots  # la fixture des dépôts « GitHub » de test_essai


def test_port_ferme_aucune_requete_http(tmp_path, monkeypatch):
    """Rien n'écoute : on le sait par une simple connexion, sans requête HTTP (qui attend 2 s sous Windows)."""
    essais = es.Essais(tmp_path, tmp_path / "b.db", "http://127.0.0.1:8765/", port=port_libre())

    def interdit(*a, **k):
        raise AssertionError("requête HTTP alors que rien n'écoute")
    monkeypatch.setattr(es.urllib.request, "urlopen", interdit)
    debut = time.monotonic()
    assert essais._port_ouvert() is False and essais._repond() is False
    assert essais.fermer() is False  # pas d'essai : pas de demande d'arrêt envoyée
    assert time.monotonic() - debut < 2


class _FauxEssai(BaseHTTPRequestHandler):
    def do_GET(self):
        corps = json.dumps({"essai": {"numero": 119, "titre": "Valeurs calculées"}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(corps)

    def log_message(self, *a):
        pass


def test_essai_lance_avant_un_redemarrage_retrouve(tmp_path):
    port = port_libre()
    serveur = HTTPServer(("127.0.0.1", port), _FauxEssai)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    try:
        essais = es.Essais(tmp_path, tmp_path / "b.db", "http://127.0.0.1:8765/", port=port)
        assert essais._port_ouvert()
        assert essais.retrouver()
        assert essais.etat == {"statut": "lance", "numero": 119, "titre": "Valeurs calculées",
                               "url": f"http://127.0.0.1:{port}/"}
    finally:
        serveur.shutdown()
        serveur.server_close()
    rien = es.Essais(tmp_path, tmp_path / "b.db", "http://127.0.0.1:8765/", port=port_libre())
    assert not rien.retrouver() and rien.etat == {"statut": "aucun"}


def test_la_version_normale_cherche_un_essai_au_demarrage():
    assert "essais.retrouver" in (CODE / "omnipotent" / "__main__.py").read_text(encoding="utf-8")


def test_lectures_github_en_meme_temps(depots, tmp_path, monkeypatch):
    adresse_github(depots)
    monkeypatch.setattr(es, "jeton", lambda code: None)
    appels = []

    def github_lent(chemin, jeton):
        debut = time.monotonic()
        time.sleep(0.4)  # le réseau
        appels.append((chemin, debut, time.monotonic()))
        return faux_github(chemin, jeton)

    base = tmp_path / "vraie.db"
    ouvrir(base).close()
    essais = es.Essais(depots, base, "http://127.0.0.1:8765/", port=port_libre(), api=github_lent,
                       telecharger=faux_telechargement)
    try:
        assert essais.lancer(7, "T")
        attendre(essais, "lance")
    finally:
        essais.fermer()
    apres_verification = sorted(appels, key=lambda a: a[1])[1:]  # la vérification (qui l'a écrite) d'abord
    chevauchent = any(a[1] < b[2] and b[1] < a[2] for i, a in enumerate(apres_verification)
                      for b in apres_verification[i + 1:])
    assert chevauchent, appels  # au moins deux lectures GitHub en même temps


def test_panneau_n_attend_plus_sans_fin():
    panneau = (CODE / "interface" / "src" / "Essais.svelte").read_text(encoding="utf-8")
    assert "omnipotent a redémarré entre-temps" in panneau
    assert 'etat?.statut === "preparation"' in panneau


def test_essai_reel_lance_et_ferme_sans_attente_inutile(depots, tmp_path, monkeypatch):
    adresse_github(depots)
    monkeypatch.setattr(es, "jeton", lambda code: None)
    base = tmp_path / "vraie.db"
    ouvrir(base).close()
    essais = es.Essais(depots, base, "http://127.0.0.1:8765/", port=port_libre(), api=faux_github,
                       telecharger=faux_telechargement)
    try:
        assert essais.lancer(7, "T")
        attendre(essais, "lance")
        with urllib.request.urlopen(essais.url + "api/etat", timeout=10) as r:
            assert json.load(r)["essai"]["numero"] == 7
    finally:
        assert essais.fermer()
    assert dict(essais.durees)["Arrêt d'un essai précédent"] < 1
    assert not Path(depots / "essais" / "pr-7").exists()
