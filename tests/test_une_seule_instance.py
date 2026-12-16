"""Un seul omnipotent à la fois, et un seul onglet qui marche (Kothor, 16/12 : l'ouvrir deux fois lançait deux
instances). Le lanceur prend le port avant de rien lancer ; s'il est déjà pris, il attend l'omnipotent qui le tient
au lieu d'en démarrer un second (récupération, marque de présence, copie, essai, onglet…)."""

import socket
from pathlib import Path

import pytest

from omnipotent import __main__ as principal
from omnipotent import api
from omnipotent.mise_a_jour import version_code

SRC = Path(__file__).parent.parent / "interface" / "src"


def port_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def lanceur(tmp_path, monkeypatch):
    """Le lanceur sans serveur ni navigateur : note ce qui aurait été démarré."""
    import uvicorn
    vu = {"creer_app": 0, "onglets": [], "prises": []}

    def creer(*args, **kwargs):
        vu["creer_app"] += 1
        return api.FastAPI()

    monkeypatch.setattr(api, "creer_app", creer)
    monkeypatch.setattr(uvicorn.Server, "run", lambda self, sockets=None: vu["prises"].extend(sockets or []))
    monkeypatch.setattr("webbrowser.open", lambda url, *a, **k: vu["onglets"].append(url))
    monkeypatch.setattr("time.sleep", lambda s: None)
    port = port_libre()
    vu["args"] = ["--donnees", str(tmp_path / "d"), "--base", str(tmp_path / "b.db"), "interface", "--port", str(port),
                  "--sans-navigateur"]
    vu["port"] = port
    yield vu
    for p in vu["prises"]:
        p.close()


def occuper(port: int) -> socket.socket:
    s = socket.socket()
    s.bind(("127.0.0.1", port))
    s.listen(1)
    return s


def test_reserver_le_port_une_seule_fois():
    port = port_libre()
    p1 = principal._reserver_port(port)
    assert p1 is not None
    try:
        assert principal._reserver_port(port) is None  # déjà pris : un seul omnipotent
    finally:
        p1.close()
    p2 = principal._reserver_port(port)
    assert p2 is not None
    p2.close()


def test_omnipotent_qui_demarre_encore_aucun_second_lancement(lanceur, monkeypatch):
    """Le premier omnipotent ne répond pas tout de suite (il démarre, ou synchronise) : avant, le second croyait
    qu'il n'y avait rien et démarrait tout. Maintenant il attend qu'il réponde, puis ouvre seulement un onglet."""
    occupant = occuper(lanceur["port"])
    reponses = iter([None, None, {"version": version_code(), "arret": False}])
    monkeypatch.setattr(principal, "_serveur_lance", lambda url, delai=2: next(reponses))
    try:
        assert principal.main(lanceur["args"][:-1]) == 0
    finally:
        occupant.close()
    assert lanceur["creer_app"] == 0 and lanceur["prises"] == []
    assert lanceur["onglets"] == [f"http://127.0.0.1:{lanceur['port']}/"]


def test_port_pris_par_un_autre_programme(lanceur, monkeypatch, capsys):
    occupant = occuper(lanceur["port"])
    monkeypatch.setattr(principal, "_attendre_reponse", lambda url: None)
    try:
        assert principal.main(lanceur["args"]) == 1
    finally:
        occupant.close()
    assert lanceur["creer_app"] == 0 and "n'y répond pas" in capsys.readouterr().out


def test_ancienne_version_arretee_puis_port_repris(lanceur, monkeypatch):
    occupant = occuper(lanceur["port"])
    monkeypatch.setattr(principal, "_serveur_lance", lambda url, delai=2: {"version": "ancienne", "arret": False})

    def arreter_ancien(url):
        occupant.close()  # l'ancienne version s'arrête et libère le port
        return True

    monkeypatch.setattr(principal, "_arreter_ancien", arreter_ancien)
    assert principal.main(lanceur["args"]) == 0
    assert lanceur["creer_app"] == 1
    assert [p.getsockname()[1] for p in lanceur["prises"]] == [lanceur["port"]]  # le serveur garde la prise réservée


def test_port_libre_le_serveur_recoit_la_prise_reservee(lanceur):
    assert principal.main(lanceur["args"]) == 0
    assert lanceur["creer_app"] == 1 and len(lanceur["prises"]) == 1
    assert principal._reserver_port(lanceur["port"]) is None  # tenu dès le début, pendant tout le démarrage


def test_un_seul_onglet_qui_marche():
    main = (SRC / "main.js").read_text(encoding="utf-8")
    assert "prendreLaMain(" in main and "mount(DejaOuvert" in main
    onglets = (SRC / "onglets.svelte.js").read_text(encoding="utf-8")
    assert "navigator.locks.request(VERROU, { ifAvailable: true }" in onglets and "locks.query()" in onglets
    deja = (SRC / "DejaOuvert.svelte").read_text(encoding="utf-8")
    assert "omnipotent est déjà ouvert dans un autre onglet" in deja and "prend le relais tout seul" in deja
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    assert "onglets.autres" in app and "autre onglet d'omnipotent est ouvert" in app
    # le bandeau est dans la barre du haut (fixe), pas dans la page qui défile (Kothor, 16/12)
    barre = app[app.index('<header class="barre">'):app.index("</header>")]
    assert 'class="autres-onglets"' in barre


def test_relais_quand_omnipotent_est_arrete():
    """L'onglet qui marchait se ferme, mais omnipotent (ou l'essai) est arrêté : l'onglet en attente le dit au lieu
    d'afficher « Failed to fetch » partout, et se recharge quand omnipotent répond de nouveau."""
    main = (SRC / "main.js").read_text(encoding="utf-8")
    assert 'fetch("/api/etat")' in main and "props: { arrete: true }" in main and "location.reload()" in main
    deja = (SRC / "DejaOuvert.svelte").read_text(encoding="utf-8")
    assert "omnipotent ne répond plus" in deja
