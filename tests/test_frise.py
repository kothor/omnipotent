"""Frise du temps en bas de l'écran : l'histoire de la fiche ouverte (lignée par les liens de rôle « precedent »
et « interlude », durées, événements), son API, la commande qui pose le rôle d'un type de lien existant, et sa
place dans l'interface (voir omnipotent/edition/frise.py)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent.__main__ import main
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer

SRC = Path(__file__).parent.parent / "interface" / "src"
REEL = ["univers:Univers réels"]


def _regime(e, nom, debut, fin=None):
    f = e.creer("Faction", nom, classements=REEL)
    e.lier(f, "Factions:Apparition", e.creer("Événement", f"Début de {nom}", champs={"début": debut}))
    if fin:
        e.lier(f, "Factions:Disparition", e.creer("Événement", f"Fin de {nom}", champs={"début": fin}))
    return f


def _duree(e, modele, nom, debut, fin):
    """Une entité (guerre, période…) datée par ses événements de début et de fin."""
    x = e.creer(modele, nom, classements=REEL)
    e.lier(x, "Histoire:Début", e.creer("Événement", f"Début de {nom}", champs={"début": debut}))
    e.lier(x, "Histoire:Fin", e.creer("Événement", f"Fin de {nom}", champs={"début": fin}))
    return x


def _pays(cx):
    """Trois régimes qui se suivent, un interlude, une branche (scission) ; une guerre et une bataille (non liées)."""
    e = ed.Edition(cx, "Claude")
    e.creer_type_relation("Lignée:Hérite de", "Hérite de (essai)", "Héritage (essai)", role="precedent")
    e.creer_type_relation("Lignée:Scission de", "Scission de (essai)", "Scissions (essai)", role="precedent")
    e.creer_type_relation("Lignée:Interlude", "Interlude (essai)", "Interlude de (essai)", role="interlude")
    royaume = _regime(e, "Royaume d'essai", "1600", "1789-07-14")
    republique = _regime(e, "République d'essai", "1789-07-14", "1851-12-02")
    empire = _regime(e, "Empire d'essai", "1851-12-02")
    terreur = _regime(e, "Terreur d'essai", "1793-05-31", "1794-07-27")
    commune = _regime(e, "Commune d'essai", "1800-03-18", "1800-05-21")
    e.lier(republique, "Lignée:Hérite de", royaume)
    e.lier(empire, "Lignée:Hérite de", republique)
    e.lier(republique, "Lignée:Interlude", terreur)
    e.lier(commune, "Lignée:Scission de", republique)
    guerre = _duree(e, "Période", "Guerre d'essai", "1800", "1815")
    bataille = e.creer("Événement", "Bataille d'essai", champs={"début": "1805-12-02"}, classements=REEL)
    return {"royaume": royaume, "republique": republique, "empire": empire, "terreur": terreur, "commune": commune,
            "guerre": guerre, "bataille": bataille}


@pytest.fixture
def cx():
    return _preparer(ouvrir(":memory:"))


def test_lignee_des_regimes_avec_interlude_et_branche(cx):
    p = _pays(cx)
    f = ed.frise(cx, p["republique"])
    blocs = {b["nom"]: b for b in f["blocs"]}
    assert set(blocs) == {"Royaume d'essai", "République d'essai", "Empire d'essai", "Terreur d'essai",
                          "Commune d'essai"}
    assert blocs["République d'essai"]["ouverte"] and not blocs["Royaume d'essai"]["ouverte"]
    assert blocs["Terreur d'essai"]["interlude"] and not blocs["Commune d'essai"]["interlude"]
    assert (blocs["République d'essai"]["debut"], blocs["République d'essai"]["fin"]) == ("1789-07-14", "1851-12-02")
    # les régimes qui se suivent sur la même ligne ; l'interlude et la branche en dessous
    assert {blocs[n]["voie"] for n in ("Royaume d'essai", "République d'essai", "Empire d'essai")} == {0}
    assert blocs["Terreur d'essai"]["voie"] > 0
    # le dernier n'a pas de fin : jusqu'à aujourd'hui, marqué « fin inconnue »
    assert blocs["Empire d'essai"]["fin_inconnue"] and blocs["Empire d'essai"]["a1"] > 2000
    # depuis n'importe quel régime, la même lignée
    assert {b["nom"] for b in ed.frise(cx, p["empire"])["blocs"]} == set(blocs)
    # changements de régime : les événements d'apparition et de disparition, marqués « passage »
    passages = {e["nom"] for e in f["evenements"] if e["passage"]}
    assert {"Fin de Royaume d'essai", "Début de Empire d'essai"} <= passages


def test_durees_et_evenements_lies(cx):
    p = _pays(cx)
    e = ed.Edition(cx, "Claude")
    e.creer_type_relation("Essai:Concerne", "Concerne (essai)", "Concernée par (essai)")
    e.lier(p["guerre"], "Essai:Concerne", p["republique"])
    e.lier(p["bataille"], "Essai:Concerne", p["republique"])
    f = ed.frise(cx, p["republique"])
    assert [d["nom"] for d in f["durees"]] == ["Guerre d'essai"]
    assert "Bataille d'essai" in {x["nom"] for x in f["evenements"] if not x["passage"]}
    # depuis la guerre (un événement) : la faction qu'elle touche est sur la frise
    g = ed.frise(cx, p["guerre"])
    assert "République d'essai" in {d["nom"] for d in g["durees"]}


def test_fiche_sans_lignee_seule_sur_sa_ligne(cx):
    f = ed.frise(cx, ed.resoudre(cx, "Talike Panipo"))  # personnage de l'échantillon : né en 1888, mort en 1934
    assert [(b["nom"], b["debut"][:4], b["fin"][:4]) for b in f["blocs"]] == [("Talike Panipo", "1888", "1934")]
    assert f["durees"] == [] and f["axe"]["de"] < 1888.9 and f["axe"]["a"] > 1934
    vide = ed.frise(cx, ed.resoudre(cx, "Faction sans date"))
    assert vide["blocs"] == [] and vide["axe"] is None


def test_un_tres_long_premier_regime_est_coupe(cx):
    e = ed.Edition(cx, "Claude")
    e.creer_type_relation("Lignée:Hérite de", "Hérite de (essai)", "Héritage (essai)", role="precedent")
    ancien = _regime(e, "Ancien régime d'essai", "481", "1789")
    suivant = _regime(e, "Suivant d'essai", "1789", "1850")
    e.lier(suivant, "Lignée:Hérite de", ancien)
    f = ed.frise(cx, suivant)
    premier = next(b for b in f["blocs"] if b["nom"] == "Ancien régime d'essai")
    assert premier.get("coupe") and 1700 < f["axe"]["de"] < 1789


def test_poser_le_role_d_un_type_de_lien_existant(tmp_path):
    base = str(tmp_path / "o.db")
    _preparer(ouvrir(base)).close()
    donnees = str(tmp_path / "donnees")
    role = "SELECT role_temps FROM type_relation WHERE code='Factions:Membres'"
    assert main(["--base", base, "--donnees", donnees, "type-lien", "Factions:Membres", "--role", "precedent"]) == 0
    assert ouvrir(base).execute(role).fetchone()[0] == "precedent"
    assert main(["--base", base, "--donnees", donnees, "type-lien", "Factions:Membres", "--role", "aucun"]) == 0
    assert ouvrir(base).execute(role).fetchone()[0] is None
    e = ed.Edition(ouvrir(base), "Claude")
    with pytest.raises(ed.ErreurEdition, match="rôle inconnu"):
        e.role_type_relation("Factions:Membres", "milieu")
    with pytest.raises(ed.ErreurEdition, match="inconnu"):
        e.role_type_relation("Pas un lien", "precedent")


def test_api_frise(tmp_path):
    base = tmp_path / "o.db"
    cx = _preparer(ouvrir(base))
    p = _pays(cx)
    cx.close()
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.get(f"/api/objets/{p['empire']}/frise")
    assert r.status_code == 200
    assert {b["nom"] for b in r.json()["blocs"]} >= {"Royaume d'essai", "Empire d'essai"}


def test_frise_en_bas_de_l_interface():
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    assert 'import Frise from "./Frise.svelte"' in app and "<Frise id={ficheFrise}" in app
    # toute la largeur, sous la barre de gauche, la page et l'aperçu (Kothor, 18/12)
    assert app.index("<Apercu />") < app.index("<Frise id={ficheFrise}")
    style = (SRC / "style.css").read_text(encoding="utf-8")
    assert "grid-template-rows: minmax(0, 1fr) auto;" in style
    assert ".cadre > aside, .principal-zone, .apercu { grid-row: 1; }" in style  # les trois colonnes dans l'ordre
    assert "grid-column: 1 / -1; grid-row: 2;" in style[style.index(".frise-dock {"):].split("}")[0]
    assert "frise: (id) =>" in (SRC / "api.js").read_text(encoding="utf-8")
    frise = (SRC / "Frise.svelte").read_text(encoding="utf-8")
    assert "api.frise(" in frise and 'aller("objet"' in frise


def test_periodes_en_bandes_de_fond_par_un_role_de_lien(cx):
    """Les fiches reliées à la lignée par un lien de rôle « periode » sont des bandes de fond, pas des durées."""
    p = _pays(cx)
    e = ed.Edition(cx, "Claude")
    e.creer_type_relation("Essai:Période de", "Période de (essai)", "Périodes (essai)", role="periode")
    e.creer_type_relation("Essai:Concerne", "Concerne (essai)", "Concernée par (essai)")
    periode = _duree(e, "Période", "Période d'essai (1815–1848)", "1815", "1848")
    e.lier(periode, "Essai:Période de", p["royaume"])  # liée à un AUTRE régime de la lignée
    e.lier(p["guerre"], "Essai:Concerne", p["empire"])
    f = ed.frise(cx, p["republique"])
    assert [x["nom"] for x in f["periodes"]] == ["Période d'essai (1815–1848)"]
    assert "Période d'essai (1815–1848)" not in {d["nom"] for d in f["durees"]}
    # ce qui est lié aux autres régimes de la lignée est aussi sur la frise
    assert "Guerre d'essai" in {d["nom"] for d in f["durees"]}


def test_lignes_par_modele_et_etendue_pour_dezoomer(cx):
    e = ed.Edition(cx, "Claude")
    e.creer_type_relation("Lignée:Hérite de", "Hérite de (essai)", "Héritage (essai)", role="precedent")
    e.creer_type_relation("Essai:Concerne", "Concerne (essai)", "Concernée par (essai)")
    ancien = _regime(e, "Ancien régime d'essai", "481", "1789")
    suivant = _regime(e, "Suivant d'essai", "1789", "1850")
    e.lier(suivant, "Lignée:Hérite de", ancien)
    # deux durées qui se chevauchent, de deux modèles différents : chacune sur la 1re ligne de son modèle
    e.deplacer_modele("Événement prolongé", None, famille="Entité")  # une durée est une entité
    for modele, nom in (("Événement prolongé", "Crise d'essai"), ("Période", "Guerre longue d'essai")):
        e.lier(_duree(e, modele, nom, "1800", "1810"), "Essai:Concerne", suivant)
    f = ed.frise(cx, suivant)
    assert {(d["type"], d["voie"]) for d in f["durees"]} == {("Événement prolongé", 0), ("Période", 0)}
    # la vue de départ coupe le très long premier régime ; « etendue » va jusqu'au bout (pour dézoomer)
    assert f["etendue"]["de"] < 481 and f["axe"]["de"] > 1700


def test_zoom_deplacement_et_curseur_dans_l_interface():
    frise = (SRC / "Frise.svelte").read_text(encoding="utf-8")
    # molette (avec ou sans Ctrl) : zoom, sans laisser le navigateur défiler ni zoomer la page
    assert 'addEventListener("wheel", zoomer, { passive: false })' in frise and "e.preventDefault()" in frise
    assert "onpointerdown={appuyer}" in frise and "onpointermove={bouger}" in frise  # glisser
    assert 'class="frise-mini"' in frise and 'class="frise-fenetre"' in frise        # mini-frise
    assert 'class="frise-curseur"' in frise and 'class="frise-bulle"' in frise       # trait vertical
    assert 'class="frise-bande"' in frise                                            # périodes en fond
    assert "{#each groupes as g (g.type)}" in frise                                  # une ligne par modèle


def test_hauteur_reglable_en_glissant_le_bord_du_haut():
    frise = (SRC / "Frise.svelte").read_text(encoding="utf-8")
    style = (SRC / "style.css").read_text(encoding="utf-8")
    assert 'class="frise-bord"' in frise and "onpointermove={bougerBord}" in frise
    assert "omnipotent:frise-hauteur" in frise  # gardée d'une fois sur l'autre
    assert "ondblclick={bordParDefaut}" in frise
    assert ".frise-bord {" in style and "ns-resize" in style


def test_hauteur_limitee_a_la_moitie_de_l_ecran_et_bouton_masquer():
    frise = (SRC / "Frise.svelte").read_text(encoding="utf-8")
    style = (SRC / "style.css").read_text(encoding="utf-8")
    assert "HAUTEUR_MAX = 0.5" in frise
    dock = style[style.index(".frise-dock {"):]
    assert "max-height: 50vh" in dock[: dock.index("}")]
    assert 'class="frise-masquer"' in frise and "omnipotent:frise-masquee" in frise  # choix gardé
    assert ".frise-masquer {" in style and "margin-left: auto" in style  # en haut à droite


def test_dates_en_haut_et_en_bas_et_molette_maj_ctrl():
    frise = (SRC / "Frise.svelte").read_text(encoding="utf-8")
    assert frise.count('class="frise-voie frise-axe') == 2  # dates en haut et en bas
    style = (SRC / "style.css").read_text(encoding="utf-8")
    for ligne in (".frise-axe-haut {", ".frise-axe-bas {"):  # toujours visibles quand on fait défiler la frise
        assert ligne in style and "position: sticky" in style[style.index(ligne):].split("}")[0]
    zoom = frise[frise.index("function zoomer(e)"):]
    zoom = zoom[: zoom.index("\n  }\n")]
    assert "e.ctrlKey" in zoom and "dock.scrollTop" in zoom  # Ctrl + molette : haut / bas
    assert "e.shiftKey" in zoom  # Maj + molette : gauche / droite


def test_mini_frise_fixe_molette_et_calendrier_choisi():
    frise = (SRC / "Frise.svelte").read_text(encoding="utf-8")
    style = (SRC / "style.css").read_text(encoding="utf-8")
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    cal = (SRC / "calendriers.js").read_text(encoding="utf-8")
    mini = style[style.index(".frise-mini-ligne {"):]
    assert "position: sticky" in mini[: mini.index("}")]  # la mini-frise reste en haut quand on descend
    assert 'addEventListener("wheel", defilerMini' in frise  # molette sur la mini-frise : gauche / droite
    assert "export function reperesDansLeCalendrierActif" in cal and "reperesDansLeCalendrierActif(" in frise
    assert "{#key `${version}|${calendrier.choix}`}<Frise" in app  # redessinée quand on change de calendrier


def test_le_haut_de_la_frise_ne_se_decale_pas_en_defilant():
    # chaque ligne fixe se colle exactement là où elle est déjà : pas de marge entre elles, pas de « -6px »
    style = (SRC / "style.css").read_text(encoding="utf-8")
    frise = style[style.index(".frise-dock {"): style.index(".frise-mini span")]
    collees = [r for r in frise.split("}") if "position: sticky" in r]
    assert len(collees) >= 5 and not any("top: -" in r or "bottom: -" in r for r in collees)
    tete = frise[frise.index(".frise-tete {"):]
    assert "top: 0" in tete[: tete.index("}")] and "margin-bottom" not in tete[: tete.index("}")]
    mini = frise[frise.index(".frise-mini-ligne {"):]
    assert "top: var(--frise-tete);" in mini[: mini.index("}")]


def test_rien_de_date_frise_repliee_et_bouton_grise():
    frise = (SRC / "Frise.svelte").read_text(encoding="utf-8")
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    assert "const vide = $derived(!id || (f !== null && !f.axe && !erreur));" in frise
    assert "const replie = $derived(masquee || vide);" in frise and "{#if replie}" in frise
    assert "disabled={vide}" in frise  # bouton « Afficher » grisé, pas cliquable
    assert "omnipotent:frise-datee" not in frise  # pas d'ancienne fiche datée gardée en mémoire
    # la frise ne suit que la fiche ouverte : ailleurs (accueil, recherche, modèles…) rien, et rien en mémoire
    assert 'const ficheFrise = $derived(route.page === "objet" && route.param ? route.param : "");' in app
    assert "omnipotent:frise\"" not in app
    assert "{#if etat?.base_presente && !attente}" in app  # repliée mais présente, même sans fiche


def test_la_frise_ne_monte_pas_plus_haut_que_ses_lignes():
    frise = (SRC / "Frise.svelte").read_text(encoding="utf-8")
    assert 'style:max-height={hauteur !== null && !replie ? hauteur + "px" : null}' in frise
    assert "style:height=" not in frise
