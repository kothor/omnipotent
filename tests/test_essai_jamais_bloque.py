"""« Essayer une PR » : le panneau ne reste jamais bloqué sur « Lancement de la version d'essai… » (PR 133, 16/12),
et le journal dit où une préparation trop longue en est."""

import io
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

from fastapi.testclient import TestClient

from omnipotent import essai as es
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from tests.test_essai import adresse_github, faux_github, port_libre
from tests.test_essai import depots as _depots

depots = _depots  # la fixture des dépôts « GitHub » de test_essai


def _attendre_fin(essais, delai=60):
    fin = time.monotonic() + delai
    while essais.etat["statut"] == "preparation" and time.monotonic() < fin:
        time.sleep(0.2)


class _JournalCasse(io.StringIO):
    """omnipotent.log qu'on ne peut plus écrire (fichier verrouillé, disque plein…)."""

    def write(self, texte):
        raise OSError("journal inaccessible")


def test_journal_impossible_a_ecrire_le_panneau_n_attend_pas_sans_fin(depots, tmp_path, monkeypatch):
    adresse_github(depots)
    monkeypatch.setattr(es, "jeton", lambda code: None)
    base = tmp_path / "vraie.db"
    ouvrir(base).close()
    monkeypatch.setattr(sys, "stdout", _JournalCasse())
    essais = es.Essais(depots, base, "http://127.0.0.1:8765/", port=port_libre(), api=faux_github)
    essais.lancer(99)  # PR inconnue : erreur, qu'on ne peut pas noter dans le journal
    _attendre_fin(essais)
    assert essais.etat["statut"] == "erreur" and "impossible de vérifier la PR" in essais.etat["erreur"]


def _app(tmp_path, essais):
    base = tmp_path / "b.db"
    ouvrir(base).close()
    return TestClient(creer_app(base, None, "Kothor", essais=essais))


def test_preparation_arretee_net_devient_une_erreur(tmp_path):
    essais = es.Essais(tmp_path, tmp_path / "b.db", "http://127.0.0.1:8765/", port=port_libre())
    fil = threading.Thread(target=lambda: None)
    fil.start()
    fil.join()
    essais._fil = fil  # le fil de préparation est mort sans rien noter
    essais.etat = {"statut": "preparation", "numero": 133, "titre": "Liste déroulante",
                   "etape": "Lancement de la version d'essai"}
    e = _app(tmp_path, essais).get("/api/etat").json()["essais"]
    assert e["statut"] == "erreur" and e["numero"] == 133 and "omnipotent.log" in e["erreur"]


def _faux_essai(numero):
    class Essai(BaseHTTPRequestHandler):
        def do_GET(self):
            corps = json.dumps({"essai": {"numero": numero, "titre": "Liste déroulante"}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(corps)

        def log_message(self, *a):
            pass
    return Essai


def test_essai_qui_repond_deja_est_ouvert(tmp_path):
    port = port_libre()
    serveur = HTTPServer(("127.0.0.1", port), _faux_essai(133))
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    bloque = threading.Event()
    try:
        essais = es.Essais(tmp_path, tmp_path / "b.db", "http://127.0.0.1:8765/", port=port)
        essais._fil = threading.Thread(target=bloque.wait, daemon=True)  # préparation coincée
        essais._fil.start()
        essais.processus = object()  # la version d'essai a été lancée
        client = _app(tmp_path, essais)
        essais.etat = {"statut": "preparation", "numero": 131, "titre": "Autre PR",
                       "etape": "Lancement de la version d'essai"}
        assert client.get("/api/etat").json()["essais"]["statut"] == "preparation"  # pas celle qu'on attend
        essais.etat = {"statut": "preparation", "numero": 133, "titre": "Liste déroulante",
                       "etape": "Lancement de la version d'essai"}
        assert client.get("/api/etat").json()["essais"] == {
            "statut": "lance", "numero": 133, "titre": "Liste déroulante", "url": f"http://127.0.0.1:{port}/"}
    finally:
        bloque.set()
        serveur.shutdown()
        serveur.server_close()


def test_preparation_trop_longue_notee_dans_le_journal(depots, tmp_path, monkeypatch, capsys):
    adresse_github(depots)
    monkeypatch.setattr(es, "jeton", lambda code: None)
    monkeypatch.setattr(es, "ALERTE_PREPARATION", 0.3, raising=False)
    base = tmp_path / "vraie.db"
    ouvrir(base).close()
    lent = threading.Event()

    def verifier_lent(code, numero, api):
        lent.wait(10)
        raise es.ErreurEssai("trop lent")
    monkeypatch.setattr(es, "verifier_pr", verifier_lent)
    essais = es.Essais(depots, base, "http://127.0.0.1:8765/", port=port_libre(), api=faux_github)
    # rien à arrêter ici : sans cela, l'étape « Arrêt d'un essai précédent » dépasse parfois à elle seule les
    # 0,3 s de l'alerte sous Windows (CI), et l'alerte nomme cette étape au lieu de la vérification bloquée
    monkeypatch.setattr(essais, "fermer", lambda garder_etat=False: None)
    essais.lancer(7)
    time.sleep(1.0)
    lent.set()
    _attendre_fin(essais)
    sortie = capsys.readouterr().out
    assert "Essai de la PR #7 : préparation encore en cours" in sortie
    assert "« Vérification de la PR #7 (qui l'a écrite) »" in sortie and "verifier_lent" in sortie


def test_journal_de_la_version_d_essai_au_fil_de_l_eau(depots, tmp_path, monkeypatch):
    monkeypatch.delenv("PYTHONUNBUFFERED", raising=False)  # comme sur le PC de Kothor
    adresse_github(depots)
    monkeypatch.setattr(es, "jeton", lambda code: None)
    base = tmp_path / "vraie.db"
    ouvrir(base).close()
    lances, vrai = [], es.subprocess.Popen

    def popen(commande, *a, **options):
        if "interface" not in commande:
            return vrai(commande, *a, **options)  # git
        lances.append(options["env"])
        raise OSError("pas lancé (test)")
    monkeypatch.setattr(es.subprocess, "Popen", popen)
    essais = es.Essais(depots, base, "http://127.0.0.1:8765/", port=port_libre(), api=faux_github)
    essais.lancer(7)
    _attendre_fin(essais, 120)
    assert lances and lances[0].get("PYTHONUNBUFFERED") == "1"
