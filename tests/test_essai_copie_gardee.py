"""« Essayer une PR » qui démarre vite : la copie de la base est gardée d'un essai à l'autre (si l'essai n'y a rien
changé), préparée dès l'ouverture de la liste des PR, et refaite à la demande (« Mettre à jour les données »)."""

import sqlite3
import sys
from pathlib import Path

from omnipotent import essai as es
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer
from tests.test_essai import (
    CODE,
    ICI,
    adresse_github,
    attendre,
    faux_github,
    faux_telechargement,
    git,
    http,
    port_libre,
)
from tests.test_essai import depots as _depots

depots = _depots  # la fixture des dépôts « GitHub » de test_essai


def _base(tmp_path) -> Path:
    base = tmp_path / "vraie.db"
    cx = ouvrir(base)
    importer(cx, Export(ICI / "echantillon"))
    cx.close()
    return base


def _essais(depots, base, monkeypatch):
    adresse_github(depots)
    monkeypatch.setattr(es, "jeton", lambda code: None)
    return es.Essais(depots, base, "http://127.0.0.1:8765/", port=port_libre(), api=faux_github,
                     telecharger=faux_telechargement)


def _etapes(essais):
    return [texte for texte, _ in essais.durees]


def _note(chemin, texte):
    cx = sqlite3.connect(chemin)
    try:
        return cx.execute("SELECT count(*) FROM note WHERE markdown LIKE ?", (f"%{texte}%",)).fetchone()[0]
    finally:
        cx.close()


def _lancer(essais, **kw):
    assert essais.lancer(7, "Titre", **kw)
    attendre(essais, "lance")
    return http(essais.url + "api/etat")["essai"]


def test_copie_gardee_d_un_essai_a_l_autre_si_rien_n_a_change(depots, tmp_path, monkeypatch):
    base = _base(tmp_path)
    avant = base.read_bytes()
    essais = _essais(depots, base, monkeypatch)
    try:
        premier = _lancer(essais)
        assert any(t.startswith("Copie de ta base") for t in _etapes(essais))
        assert premier["donnees_le"]  # date de la copie, montrée dans le bandeau
        http(essais.url + "api/chercher?q=panipo")  # on regarde, sans rien changer
    finally:
        essais.fermer()
    assert essais.gardee.exists() and essais.date_gardee() == premier["donnees_le"]
    assert [d.name for d in (depots / "essais").iterdir() if d.is_dir()] == []  # le reste est effacé
    # la vraie base change entre-temps : l'essai suivant montre quand même la copie gardée (date affichée)
    cx = ouvrir(base)
    cx.execute("UPDATE note SET markdown = markdown || ' Changé après la copie.'")
    cx.close()
    avant = base.read_bytes()
    try:
        second = _lancer(essais)
        assert "Reprise de la copie de ta base du dernier essai" in _etapes(essais)
        assert not any(t.startswith("Copie de ta base") for t in _etapes(essais))  # pas de copie : instantané
        assert second["donnees_le"] == premier["donnees_le"]
        assert _note(depots / "essais" / "pr-7" / "omnipotent.db", "Changé après la copie") == 0
    finally:
        essais.fermer()
    assert base.read_bytes() == avant  # la vraie base n'est jamais touchée


def test_copie_refaite_si_l_essai_y_a_ecrit(depots, tmp_path, monkeypatch):
    base = _base(tmp_path)
    essais = _essais(depots, base, monkeypatch)
    try:
        _lancer(essais)
        o = http(essais.url + "api/chercher?q=panipo")[0]["id"]
        http(essais.url + f"api/objets/{o}", "PATCH", {"ajout_note": "Modifié pendant l'essai."})
    finally:
        essais.fermer()
    assert not essais.gardee.exists() and essais.date_gardee() is None  # pas gardée : l'essai y a écrit
    try:
        _lancer(essais)
        assert any(t.startswith("Copie de ta base") for t in _etapes(essais))
        assert _note(depots / "essais" / "pr-7" / "omnipotent.db", "Modifié pendant l'essai") == 0
    finally:
        essais.fermer()


def test_mettre_a_jour_les_donnees_refait_une_copie_neuve(depots, tmp_path, monkeypatch):
    base = _base(tmp_path)
    essais = _essais(depots, base, monkeypatch)
    try:
        premier = _lancer(essais)
    finally:
        essais.fermer()
    assert essais.gardee.exists()
    cx = ouvrir(base)
    cx.execute("UPDATE note SET markdown = markdown || ' Nouveau dans la vraie base.'")
    cx.close()
    try:
        second = _lancer(essais, rafraichir=True)  # bouton « Mettre à jour les données »
        assert any(t.startswith("Copie de ta base") for t in _etapes(essais))
        assert second["donnees_le"] >= premier["donnees_le"]
        assert _note(depots / "essais" / "pr-7" / "omnipotent.db", "Nouveau dans la vraie base") > 0
    finally:
        essais.fermer()


def test_la_copie_commence_des_l_ouverture_de_la_liste(depots, tmp_path, monkeypatch):
    base = _base(tmp_path)
    essais = _essais(depots, base, monkeypatch)
    assert essais.copier_en_avance()
    essais._copie_en_avance.join(60)
    assert essais.date_gardee() is not None
    assert not essais.copier_en_avance()  # déjà prête : rien à refaire
    try:
        _lancer(essais)
        assert not any(t.startswith("Copie de ta base (tes vraies") for t in _etapes(essais))
        assert "Reprise de la copie de ta base du dernier essai" in _etapes(essais)
    finally:
        essais.fermer()


def test_api_liste_des_prs_lance_la_copie_et_relance_avec_rafraichir(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from omnipotent.api import creer_app

    appels = []

    class FauxEssais:
        def __init__(self):
            self.etat = {"statut": "aucun"}

        def etat_courant(self):
            return dict(self.etat)

        def copier_en_avance(self, copier=None):
            appels.append(("en avance", copier is not None))

        def lister(self):
            return {"prs": [], "complet": True, "remarque": ""}

        def lancer(self, numero, titre="", copier=None, rafraichir=False):
            appels.append(("lancer", numero, rafraichir))
            return True

    base = tmp_path / "b.db"
    ouvrir(base).close()
    client = TestClient(creer_app(base, None, "Kothor", essais=FauxEssais()))
    assert client.get("/api/essais/prs").status_code == 200
    assert client.post("/api/essais/lancer", json={"numero": 7, "titre": "T", "rafraichir": True}).json() == {
        "lance": True}
    assert appels == [("en avance", True), ("lancer", 7, True)]


def test_le_jeton_n_est_demande_qu_une_fois_a_git(tmp_path):
    aide = tmp_path / "aide.py"
    compte = tmp_path / "compte.txt"
    aide.write_text("import sys\nsys.stdin.read()\n"
                    f"open({str(compte)!r}, 'a').write('x')\nprint('username=kothor')\nprint('password=gho_secret')\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "credential.helper", f"!{Path(sys.executable).as_posix()} {aide.as_posix()}")
    assert [es.jeton(tmp_path) for _ in range(4)] == ["gho_secret"] * 4  # vérification, interface, consigne…
    assert compte.read_text() == "x"


def test_bandeau_montre_la_date_et_le_bouton_mettre_a_jour():
    app = (CODE / "interface" / "src" / "App.svelte").read_text(encoding="utf-8")
    assert "etat.essai.donnees_le" in app and "↻ Mettre à jour les données" in app
    assert '"?rafraichir-essai="' in app and 'p.has("rafraichir-essai")' in app
    panneau = (CODE / "interface" / "src" / "Essais.svelte").read_text(encoding="utf-8")
    assert "essayer(relancer, true)" in panneau and "rafraichir }" in panneau
