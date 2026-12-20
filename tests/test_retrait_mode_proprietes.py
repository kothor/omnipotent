"""Plus de mode « Propriétés » (Kothor, 17/12) : une propriété appartient au modèle qui la déclare (ou à une fiche),
elle se voit et se règle là. La liste déroulante n'offre plus que Fiches / Modèles / Tags ; ni barre, ni page, ni
aperçu, ni API d'une propriété ; sur un modèle, le nom d'une propriété n'est plus un lien. Les propriétés et leurs
valeurs restent."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent import modeles
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer

SRC = Path(__file__).resolve().parent.parent / "interface" / "src"


def _lire(nom):
    return (SRC / nom).read_text(encoding="utf-8")


def test_plus_de_choix_proprietes_dans_la_liste_deroulante():
    choix = _lire("ChoixObjet.svelte")
    # un mode « Propriétés spéciales » en consultation (Kothor, 20/12), pas de mode « Propriétés » à régler
    assert '[["fiches", "Fiches"], ["modeles", "Modèles"], ["tags", "Tags"], ["speciales", "Propriétés spéciales"]]' in choix
    assert '"proprietes"' not in choix.split("CHOIX =")[1].split("\n")[0]
    assert "valeurs:" not in choix


def test_ni_barre_ni_page_ni_apercu_d_une_propriete():
    assert not (SRC / "BarreValeurs.svelte").exists() and not (SRC / "Valeur.svelte").exists()
    app, apercu, js = _lire("App.svelte"), _lire("Apercu.svelte"), _lire("apercu.svelte.js")
    assert "BarreValeurs" not in app and "Valeur" not in apercu.replace("valeur", "")
    assert 'route.page === "valeur"' not in app and "<h1>Propriétés</h1>" not in app
    assert '"valeur"' not in js
    assert "valeurs:" not in _lire("api.js") and "/api/valeur" not in _lire("api.js")


def test_le_nom_d_une_propriete_n_est_plus_un_lien():
    assert "#/valeur/" not in _lire("Modele.svelte")
    assert not any("#/valeur/" in f.read_text(encoding="utf-8") for f in SRC.glob("*.svelte"))


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_l_adresse_d_une_propriete_revient_aux_fiches():
    script = (f"const m = await import({json.dumps((SRC / 'types.js').as_uri())});"
              "console.log(JSON.stringify([m.modeDe('valeur'), m.modeDe('valeurs')]));")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(sortie.stdout) == ["fiches", "fiches"]


def test_plus_d_api_des_proprietes_mais_elles_restent(tmp_path):
    base = tmp_path / "o.db"
    cx = _preparer(ouvrir(base))
    avant = [c["code"] for c in ed.lister_champs(cx, "Événement")]
    cx.close()
    client = TestClient(creer_app(base, auteur="Kothor"))
    assert client.get("/api/valeurs").status_code == 404
    assert client.get("/api/valeur", params={"code": "début"}).status_code == 404
    cx = ouvrir(base)
    assert avant and [c["code"] for c in ed.lister_champs(cx, "Événement")] == avant
    assert any(x["lien"].startswith(modeles.CHAMP) for x in modeles.modele(cx, "Événement")["liens"])
