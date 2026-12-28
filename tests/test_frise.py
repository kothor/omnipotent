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


def test_vue_de_depart_calee_sur_la_fiche_ouverte(cx):
    e = ed.Edition(cx, "Claude")
    e.creer_type_relation("Lignée:Hérite de", "Hérite de (essai)", "Héritage (essai)", role="precedent")
    ancien = _regime(e, "Ancien régime d'essai", "481", "1789")
    suivant = _regime(e, "Suivant d'essai", "1789", "1889")
    actuel = _regime(e, "Actuel d'essai", "1889")
    e.lier(suivant, "Lignée:Hérite de", ancien)
    e.lier(actuel, "Lignée:Hérite de", suivant)
    f = ed.frise(cx, suivant)
    assert 1770 < f["axe"]["de"] < 1780 and 1900 < f["axe"]["a"] < 1910  # la fiche et 14 % de chaque côté
    assert f["etendue"]["de"] < 482 and f["etendue"]["a"] > 2020         # « Tout voir » : toute la lignée
    assert not any(b.get("coupe") for b in f["blocs"])
    # une fiche encore là aujourd'hui : presque rien après aujourd'hui
    vue = ed.frise(cx, actuel)["axe"]
    ouverte = next(b for b in ed.frise(cx, actuel)["blocs"] if b["ouverte"])
    assert ouverte["a1"] < vue["a"] < ouverte["a1"] + 5
    # une origine qui commence peu avant la fiche est dans la vue
    proche = _regime(e, "Proche d'essai", "1770", "1789")
    e.lier(suivant, "Lignée:Hérite de", proche)
    assert ed.frise(cx, suivant)["axe"]["de"] < 1770


def test_liens_de_la_lignee_et_poids(cx):
    p = _pays(cx)
    f = ed.frise(cx, p["republique"])
    noms = {b["id"]: b["nom"] for b in f["blocs"]}
    assert {(noms[x["de"]], noms[x["vers"]], x["interlude"]) for x in f["liens"]} == {
        ("Royaume d'essai", "République d'essai", False), ("République d'essai", "Empire d'essai", False),
        ("République d'essai", "Commune d'essai", False), ("République d'essai", "Terreur d'essai", True)}
    e = ed.Edition(cx, "Claude")
    e.creer_type_relation("Essai:Concerne", "Concerne (essai)", "Concernée par (essai)")
    autre = e.creer("Événement", "Petit fait d'essai", champs={"début": "1805"}, classements=REEL)
    for x in (p["bataille"], autre):
        e.lier(x, "Essai:Concerne", p["republique"])
    e.lier(p["commune"], "Essai:Concerne", p["bataille"])  # la bataille est citée par une autre fiche : plus lourde
    poids = {x["nom"]: x["poids"] for x in ed.frise(cx, p["republique"])["evenements"]}
    assert poids["Bataille d'essai"] > poids["Petit fait d'essai"]


def test_un_evenement_a_une_seule_date_est_un_point(cx):
    p = _pays(cx)
    f = ed.frise(cx, p["bataille"])
    bloc = next(b for b in f["blocs"] if b["ouverte"])
    assert bloc["ponctuel"] and bloc["a0"] == bloc["a1"]
    assert 1790 < f["axe"]["de"] < 1800 and 1810 < f["axe"]["a"] < 1820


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
    # la vue de départ laisse de côté le très long premier régime ; « etendue » va jusqu'au bout (pour dézoomer)
    assert f["etendue"]["de"] < 481 and f["axe"]["de"] > 1700


def test_zoom_deplacement_et_curseur_dans_l_interface():
    frise = (SRC / "Frise.svelte").read_text(encoding="utf-8")
    # molette (avec ou sans Ctrl) : zoom, sans laisser le navigateur défiler ni zoomer la page
    assert 'addEventListener("wheel", zoomer, { passive: false })' in frise and "e.preventDefault()" in frise
    assert "onpointerdown={appuyer}" in frise and "onpointermove={bouger}" in frise  # glisser
    assert 'class="frise-mini"' in frise and 'class="frise-fenetre"' in frise        # mini-frise
    assert 'class="frise-curseur"' in frise and 'class="frise-bulle"' in frise       # trait vertical
    assert 'title={titre(p)}' in frise                        # nom entier et dates au survol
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


def test_une_seule_ligne_de_dates_et_molette_maj_ctrl():
    frise = (SRC / "Frise.svelte").read_text(encoding="utf-8")
    assert frise.count("frise-axe") == 1  # les dates une seule fois, en haut
    style = (SRC / "style.css").read_text(encoding="utf-8")
    assert "position: sticky" in style[style.index(".frise-axe {"):].split("}")[0]  # visible quand on descend
    zoom = frise[frise.index("function zoomer(e)"):]
    zoom = zoom[: zoom.index("\n  }\n")]
    assert "e.ctrlKey" in zoom and "dock.scrollTop" in zoom  # Ctrl + molette : haut / bas
    assert "e.shiftKey" in zoom  # Maj + molette : gauche / droite
    assert "Vue de départ" in frise and "Tout voir" in frise and "aria-expanded={aide}" in frise


def test_mini_frise_fixe_molette_et_calendrier_choisi():
    frise = (SRC / "Frise.svelte").read_text(encoding="utf-8")
    style = (SRC / "style.css").read_text(encoding="utf-8")
    app = (SRC / "App.svelte").read_text(encoding="utf-8")
    cal = (SRC / "calendriers.js").read_text(encoding="utf-8")
    # la mini-frise est dans la ligne du titre, qui reste en haut quand on descend
    assert frise.index('class="frise-titre"') < frise.index('class="frise-mini"') < frise.index('class="frise-masquer"')
    assert "position: sticky" in style[style.index(".frise-tete {"):].split("}")[0]
    assert 'addEventListener("wheel", defilerMini' in frise  # molette sur la mini-frise : gauche / droite
    assert "export function reperesDansLeCalendrierActif" in cal and "reperesDansLeCalendrierActif(" in frise
    assert "{#key `${version}|${calendrier.choix}`}<Frise" in app  # redessinée quand on change de calendrier


def test_le_haut_de_la_frise_ne_se_decale_pas_en_defilant():
    # chaque ligne fixe se colle exactement là où elle est déjà : pas de marge entre elles, pas de « -6px »
    style = (SRC / "style.css").read_text(encoding="utf-8")
    regle = {n: style[style.index(n + " {"):].split("}")[0] for n in (".frise-tete", ".frise-axe")}
    assert all("position: sticky" in r and "top: -" not in r for r in regle.values())
    assert "top: 0" in regle[".frise-tete"] and "margin-bottom" not in regle[".frise-tete"]
    assert "top: var(--frise-tete);" in regle[".frise-axe"]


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


def test_la_hauteur_ne_change_pas_quand_on_se_deplace():
    frise = (SRC / "Frise.svelte").read_text(encoding="utf-8")
    effet = frise[frise.index("let fige = $state(null)"):]
    cle = effet[effet.index("void ["):effet.index("];")]
    # remesurée quand on déplie, ouvre l'aide ou change de fiche ; jamais quand la partie visible change
    assert "choixLignes" in cle and "aide" in cle and "vue" not in cle and "cadre" not in cle
    assert 'style:height={fige !== null && !replie ? fige + "px" : null}' in frise
    assert "vuesTypes(f.axe, f.etendue)" in frise  # la place de chaque ligne est réservée dès l'ouverture
    assert "if (dansLaVue(d)) (parType" not in frise  # les lignes des modèles ne vont et viennent pas


def test_ouvrir_la_naissance_garde_la_frise_du_personnage(cx):
    e = ed.Edition(cx, "Claude")
    nom = "Personne d'essai"
    p = e.creer("Personnage", nom, classements=REEL)
    naissance = e.creer("Événement", f"Naissance ({nom})", champs={"début": "1900"}, classements=REEL)
    mort = e.creer("Événement", f"Mort ({nom})", champs={"début": "1960"}, classements=REEL)
    e.lier(p, "Personnages:Naissance", naissance)
    e.lier(p, "Personnages:Mort", mort)
    sienne = ed.frise_a_montrer(cx, p)
    assert (sienne["id"], sienne["fiche"]) == (p, p)
    for ev in (naissance, mort):  # la même frise, avec la fiche où l'on est
        assert ed.frise_a_montrer(cx, ev) == {**sienne, "fiche": ev}


def test_un_evenement_qui_ferme_une_fiche_et_en_ouvre_une_autre(cx):
    e = ed.Edition(cx, "Claude")
    e.creer_type_relation("Essai:Concerne", "Concerne (essai)", "Concernée par (essai)")
    avant, apres = _regime(e, "Avant d'essai", "1800"), _regime(e, "Après d'essai", "1850")
    charniere = ed.frise_a_montrer(cx, apres)["evenements"][0]["id"]
    e.lier(avant, "Factions:Disparition", charniere)
    for i in range(3):  # même si la fiche fermée est plus lourde, c'est celle qu'il ouvre
        e.lier(e.creer("Événement", f"Fait {i} d'essai", champs={"début": "1810"}, classements=REEL), "Essai:Concerne", avant)
    assert ed.frise_a_montrer(cx, charniere)["id"] == apres
    # un événement ordinaire garde sa propre frise
    fait = ed.resoudre(cx, "Fait 0 d'essai")
    assert ed.frise_a_montrer(cx, fait)["id"] == fait


def test_ouvrir_un_evenement_de_la_frise_ne_la_change_pas():
    frise = (SRC / "Frise.svelte").read_text(encoding="utf-8")
    effet = frise[frise.index("const la = untrack(() => f);"):]
    assert effet.index("surLaFrise(la, ici)") < effet.index("return;") < effet.index("api.frise(hote)")
    assert "class:ouverte={l.b.id === id}" in frise and "class:ici={p.e.id === id}" in frise  # la couleur suit la fiche ouverte
    assert ".frise-nom.ici {" in (SRC / "style.css").read_text(encoding="utf-8")
