"""Bouton « Page aléatoire » (en haut à gauche) : ouvre une fiche du monde tirée au hasard, hors corbeille et
hors brouillons, sans les éléments spéciaux ni les modèles cachés (listes de la configuration, rien en dur)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.edition import recherche
from omnipotent.edition.commun import _code_racine
from omnipotent.notion.export import Export
from omnipotent.notion.importer import CONFIG, importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _toutes_les_tirables(cx, monkeypatch, univers=None, types=None) -> set[str]:
    """Chaque fiche que le tirage peut donner : on force le hasard sur chaque rang, l'un après l'autre."""
    total = []
    monkeypatch.setattr(recherche.random, "randrange", lambda n: total.append(n) or 0)
    recherche.fiche_au_hasard(cx, univers, types)
    ids = set()
    for i in range(total[0]):
        monkeypatch.setattr(recherche.random, "randrange", lambda n, i=i: i)
        ids.add(recherche.fiche_au_hasard(cx, univers, types)["id"])
    return ids


def test_tirage_hors_corbeille_brouillons_et_elements_speciaux(cx, monkeypatch):
    e = ed.Edition(cx, "Kothor")
    brouillon = e.creer("Personnage", "Brouillon imaginaire", etat="brouillon")
    jetee = e.creer("Personnage", "Fiche jetée imaginaire")
    gardee = e.creer("Personnage", "Fiche gardée imaginaire")
    e.supprimer(jetee)
    ids = _toutes_les_tirables(cx, monkeypatch)
    assert gardee in ids and brouillon not in ids and jetee not in ids
    exclus = set(CONFIG["types_speciaux"]) | set(CONFIG["types_caches"])
    racines = {_code_racine(cx, ed.type_de(cx, o)) for o in ids}
    assert racines and not racines & exclus
    # toutes les autres fiches ordinaires peuvent sortir (pas de modèle oublié)
    ordinaires = {r[0] for r in cx.execute("SELECT id FROM objet WHERE supprime_le IS NULL "
                                           "AND etat_redaction != 'brouillon'")
                  if _code_racine(cx, ed.type_de(cx, r[0])) not in exclus}
    assert ids == ordinaires


def test_tirage_dans_un_univers(cx, monkeypatch):
    e = ed.Edition(cx, "Kothor")
    e.creer_terme("univers", "Univers imaginaire", nouvel_axe="Univers")
    heros = e.creer("Personnage", "Héros imaginaire", classements=["univers:Univers imaginaire"])
    assert _toutes_les_tirables(cx, monkeypatch, "Univers imaginaire") == {heros}
    assert heros in _toutes_les_tirables(cx, monkeypatch)


def test_api_au_hasard(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    client = TestClient(creer_app(base, auteur="Kothor"))
    f = client.get("/api/au-hasard").json()
    assert f["id"] and f["nom"] and f["type"]
    assert client.get(f"/api/objets/{f['id']}").json()["id"] == f["id"]


def test_bouton_page_aleatoire_en_haut_a_gauche():
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    logo = app.index('class="logo"')
    bouton = app.index('class="au-hasard"')
    assert logo < bouton < app.index("<nav>")  # sous le logo, avant l'arbre des modèles
    assert "Page aléatoire" in app and "api.auHasard(univers.choix" in app
    assert "auHasard:" in (SRC / "api.js").read_text(encoding="utf-8")


def test_tirage_parmi_les_modeles_choisis(cx, monkeypatch):
    e = ed.Edition(cx, "Kothor")
    heros = e.creer("Personnage", "Héros imaginaire")
    tous = _toutes_les_tirables(cx, monkeypatch)
    personnages = _toutes_les_tirables(cx, monkeypatch, types="Personnage")
    assert heros in personnages and personnages < tous
    assert {ed.type_de(cx, o) for o in personnages} == {"Personnage"}
    # plusieurs modèles, sous-modèles compris (Événement : ses sortes)
    deux = _toutes_les_tirables(cx, monkeypatch, types="Personnage,Événement")
    assert personnages < deux and any(_code_racine(cx, ed.type_de(cx, o)) == "Événement" for o in deux)
    assert any(ed.type_de(cx, o) != "Événement" for o in deux - personnages)


def test_api_au_hasard_parmi_des_modeles(tmp_path):
    base = tmp_path / "test.db"
    importer(ouvrir(base), Export(ICI / "echantillon"))
    client = TestClient(creer_app(base, auteur="Kothor"))
    for _ in range(5):
        assert client.get("/api/au-hasard", params={"types": "Personnage"}).json()["type"] == "Personnage"


def test_choix_des_modeles_dans_la_barre_de_gauche():
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    assert "Fiches tirées parmi" in app and '"omnipotent:au-hasard-modeles"' in app
    assert "{#each racinesHasard as t (t.code)}" in app[app.index("choix-hasard"):]  # les modèles de la barre
    assert "api.auHasard(univers.choix, hasardValide.join(" in app


def test_tout_cocher_et_tout_decocher():
    """« Tout décocher » disparaît quand rien n'est coché, « Tout cocher » quand tout est coché (Kothor, 15/12)."""
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    assert "{#if hasardValide.length}<button class=\"lien\" onclick={() => majHasard([])}>Tout décocher" in app
    i = app.index("{#if hasardValide.length < racinesHasard.length}")
    assert "majHasard(racinesHasard.map((t) => t.code))}>Tout cocher</button>{/if}" in app[i:i + 200]


def test_bouton_reste_en_haut_et_sans_texte_gris():
    """Kothor, 15/12 : « Page aléatoire » reste en haut quand on fait défiler les modèles ; pas de texte gris
    « Rien de coché »."""
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    assert "Rien de coché" not in app
    css = (SRC / "style.css").read_text(encoding="utf-8")
    regle = css[css.index("aside .tete-barre {"):]
    regle = regle[:regle.index("}")]
    assert "position: sticky" in regle and "top:" in regle
    # le logo et le bouton sont tous deux dans la tête fixe de la barre
    tete = app[app.index('<div class="tete-barre"'):app.index("<nav>")]
    assert 'class="logo"' in tete and 'class="au-hasard"' in tete


def test_gauche_et_droite_defilent_chacune_pour_elle():
    """Kothor, 15/12 : parties gauche et droite décorrélées. La page entière ne défile jamais (le bandeau d'essai
    restait collé en haut et cachait le bouton) : la barre de gauche et la partie droite ont chacune leur
    défilement, et la molette au bout de l'une ne fait pas bouger l'autre."""
    css = (SRC / "style.css").read_text(encoding="utf-8")

    def regle(selecteur: str) -> str:
        r = css[css.index("\n" + selecteur + " {"):]
        return r[:r.index("}")]
    assert "height: 100vh" in regle("#app")
    assert "minmax(0, 1fr)" in regle(".cadre")
    for cote in ("aside", ".principal-zone"):
        assert "overflow-y: auto" in regle(cote) and "overscroll-behavior: contain" in regle(cote)
    assert "position: sticky" not in regle(".bandeau-essai")
    assert "flex-shrink: 0" in regle(".principal-zone > *")  # la frise du bas ne s'écrase pas
    liste = (SRC / "Liste.svelte").read_text(encoding="utf-8")
    assert "window.scrollTo" not in liste  # changer de page de liste remonte la partie droite


def test_menu_des_modeles_fixe_aussi():
    """Kothor, 15/12 : le menu des modèles reste lui aussi en haut, même si la barre est descendue."""
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    tete = app[app.index('<div class="tete-barre"'):app.index("<nav>")]
    assert 'class="choix-hasard"' in tete
    assert tete.rstrip().endswith("</div>") and tete.count("<div") == tete.count("</div>")


def test_rien_de_coche_tout_se_coche_avant_le_tirage():
    """Kothor, 15/12 : rien de coché puis clic sur « Page aléatoire » : tout se coche d'abord (un tirage sur
    tout avec des cases vides était bizarre). Jamais choisi : tout est coché."""
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    tirer = app[app.index("async function pageAleatoire()"):]
    tirer = tirer[:tirer.index("api.auHasard(")]
    assert "if (!hasardValide.length) majHasard(racinesHasard.map((t) => t.code));" in tirer
    assert "hasardParMode[mode] = racinesHasard.map((t) => t.code)" in app  # premier lancement : tout coché


def test_molette_sur_la_partie_fixe_fait_defiler_les_modeles():
    """Kothor, 15/12 : la molette sur le logo, le bouton ou le menu des modèles fait défiler la liste des modèles."""
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    assert '<div class="tete-barre" bind:this={teteBarre}>' in app
    assert 'tete.addEventListener("wheel", defiler, { passive: false })' in app
    assert "tete.parentElement.scrollBy(0, e.deltaY" in app
