"""Page Modèle à UNE liste de propriétés (Kothor, 18/12) : plus de blocs Obligatoires / Facultatives / Interdites.
Chaque propriété a un nombre à 4 choix (0 ou 1, exactement 1, 0 ou plus, 1 ou plus ; une valeur : les deux
premiers), un type (texte, nombre, date, oui / non, « fiches · tag X », le filtre enregistré, qu'un sous-modèle peut
seulement resserrer) ; deux propriétés d'un modèle n'ont jamais le même nom."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import cibles, donnees, modeles
from omnipotent import edition as ed
from omnipotent.__main__ import main
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"
PARENT = "Géographie:Élément parent"


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    ed.Edition(c, "Claude").creer_tags_de_modeles()
    return c


def _ligne(cx, modele, cle):
    return next(x for x in modeles.modele(cx, modele)["liens"] if x["lien"] == cle)


# -- nombre ----------------------------------------------------------------------------------------------------
def test_une_propriete_peut_etre_0_ou_1(cx):
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Lieu", proprietes=[{"nom": "Surnom", "type": "texte", "nombre": "0-1"}])
    x = _ligne(cx, "Lieu", "champ:Surnom")
    assert (x["regle"], x["declaree"], x["defauts"]) == ("facultatif", True, 0)
    assert _ligne(cx, "Région", "champ:Surnom")["declaree"] is False  # héritée
    e.regler_liens("Région", {"champ:Surnom": "obligatoire"})  # un sous-modèle peut la durcir
    assert _ligne(cx, "Région", "champ:Surnom")["regle"] == "obligatoire"
    e.regler_liens("Lieu", {"champ:Type": "facultatif"})  # une propriété déjà là devient « 0 ou 1 »
    assert _ligne(cx, "Lieu", "champ:Type")["regle"] == "facultatif"
    e.regler_liens("Lieu", {"champ:Type": "obligatoire"})  # et redevient « exactement 1 » (rien d'écrit)
    assert not cx.execute("SELECT 1 FROM regle_propriete WHERE nature='champ' AND code='Type'").fetchone()


def test_un_lien_0_ou_plus_est_declare(cx):
    e = ed.Edition(cx, "Kothor")
    assert _ligne(cx, "Lieu", PARENT)["propre"] is None  # utilisé, pas déclaré
    e.enregistrer_modele("Lieu", regles={PARENT: "facultatif"})
    x = _ligne(cx, "Lieu", PARENT)
    assert (x["regle"], x["propre"]) == ("facultatif", "facultatif")
    assert _ligne(cx, "Région", PARENT)["herite_de"] == "Lieu"
    e.enregistrer_modele("Lieu", regles={PARENT: None})  # × : plus déclaré
    assert _ligne(cx, "Lieu", PARENT)["propre"] is None


# -- « fiches · tag X » ----------------------------------------------------------------------------------------
def test_filtre_par_tag_enregistre_herite_et_resserre(cx, tmp_path):
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Lieu", cibles={PARENT: ["modele:Lieu"]})
    lieu = cibles.lignes(cx, "type:Lieu")[PARENT]
    assert lieu["tags"] == [{"id": "terme:modele:Lieu", "libelle": "Lieu", "modele": "Lieu"}] and lieu["propre"]
    region = cibles.lignes(cx, "type:Région")[PARENT]
    assert (region["propre"], region["de"]) == (False, "Lieu")
    e.regler_cibles("Région", {PARENT: ["modele:Région"]})  # resserrer : le tag d'un sous-modèle de Lieu
    assert cibles.lignes(cx, "type:Région")[PARENT]["tags"][0]["libelle"] == "Région"
    with pytest.raises(ed.ErreurEdition, match="seulement resserrer"):
        e.regler_cibles("Région", {PARENT: ["modele:Événement"]})
    e.regler_cibles("Région", {PARENT: None})  # reprendre celui du parent
    assert not cibles.lignes(cx, "type:Région")[PARENT]["propre"]
    # rangé dans le catalogue et dans l'historique du modèle
    donnees.ecrire(cx, tmp_path)
    assert "terme:modele:Lieu" in (tmp_path / "catalogues" / "cible_lien.jsonl").read_text(encoding="utf-8")
    assert any("fiches · tag modele:Lieu" in h["resume"] for h in ed.historique(cx, "type:Lieu"))


def test_api_donne_le_filtre_de_chaque_ligne(tmp_path):
    base = tmp_path / "t.db"
    c = ouvrir(base)
    importer(c, Export(ICI / "echantillon"))
    ed.Edition(c, "Claude").creer_tags_de_modeles()
    c.commit()
    client = TestClient(creer_app(base, auteur="Kothor"))
    r = client.post("/api/modeles/Lieu/enregistrer", json={"cibles": {PARENT: ["terme:modele:Lieu"]}})
    assert r.status_code == 200, r.text
    ligne = next(p for p in r.json()["liens"] if p["lien"] == PARENT)
    assert ligne["cibles"]["tags"][0]["libelle"] == "Lieu" and ligne["cibles"]["propre"]
    region = next(p for p in client.get("/api/modeles/Région").json()["liens"] if p["lien"] == PARENT)
    assert region["cibles"]["du_parent"][0]["libelle"] == "Lieu" and region["cibles"]["de_parent"] == "Lieu"


def test_nouvelle_propriete_fiches(cx):
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Lieu", proprietes=[{"nom": "Capitale de", "type": "fiches", "nombre": "0-1",
                                              "tags": ["modele:Faction"]}])
    x = _ligne(cx, "Lieu", "Capitale de")
    assert (x["regle"], x["propre"], x["maximum"]) == ("facultatif", "facultatif", 1)
    assert cibles.lignes(cx, "type:Lieu")["Capitale de"]["tags"][0]["libelle"] == "Faction"
    # le même nom sur un autre modèle : une propriété à lui, jamais celle de Lieu reprise (Kothor, 20/12)
    avant = cx.execute("SELECT count(*) FROM type_relation").fetchone()[0]
    e.enregistrer_modele("Personnage", proprietes=[{"nom": "Capitale de", "type": "fiches", "nombre": "1",
                                                    "tags": ["modele:Lieu"]}])
    assert cx.execute("SELECT count(*) FROM type_relation").fetchone()[0] == avant + 1
    y = _ligne(cx, "Personnage", "Personnage:Capitale de")
    assert (y["regle"], y["maximum"], y["libelle"]) == ("obligatoire", 1, "Capitale de")
    assert cibles.lignes(cx, "type:Lieu")["Capitale de"]["tags"][0]["libelle"] == "Faction"


def test_jamais_deux_proprietes_de_meme_nom(cx):
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Lieu", regles={PARENT: "facultatif"})
    for nom, type_ in (("élément parent", "texte"), ("TYPE", "fiches"), ("Type", "nombre")):
        with pytest.raises(ed.ErreurEdition, match="déjà une propriété"):
            e.enregistrer_modele("Lieu", proprietes=[{"nom": nom, "type": type_}])
    with pytest.raises(ed.ErreurEdition, match="déjà une propriété"):  # aussi depuis un sous-modèle
        e.enregistrer_modele("Région", proprietes=[{"nom": "Élément Parent", "type": "date"}])
    e.enregistrer_modele("Lieu", proprietes=[{"nom": "Surnom", "type": "texte"}])
    with pytest.raises(ed.ErreurEdition, match="déjà une propriété"):  # ni en renommant
        e.renommer_champ("Lieu", "Surnom", "Élément parent")
    e.renommer_champ("Lieu", "Surnom", "surnom")  # son propre nom : permis


def test_ligne_de_commande(tmp_path):
    base = str(tmp_path / "t.db")
    c = ouvrir(base)
    importer(c, Export(ICI / "echantillon"))
    ed.Edition(c, "Claude").creer_tags_de_modeles()
    c.commit()
    c.close()
    assert main(["--base", base, "modele", "Lieu", "--fiches-tag", f"{PARENT}=modele:Lieu,modele:Faction"]) == 0
    c = ouvrir(base)
    assert [t["libelle"] for t in cibles.lignes(c, "type:Lieu")[PARENT]["tags"]] == ["Faction", "Lieu"]
    c.close()
    assert main(["--base", base, "modele", "Lieu", "--fiches-tag", f"{PARENT}=herite"]) == 0
    assert cibles.lignes(ouvrir(base), "type:Lieu") == {}


# -- écran -----------------------------------------------------------------------------------------------------
def _js(corps: str):
    if not shutil.which("node"):
        pytest.skip("node absent")
    script = f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});" + corps
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    return json.loads(sortie.stdout)


def test_nombre_a_quatre_choix():
    lignes = [
        {"lien": "a", "nature": "lien", "regle": "obligatoire", "maximum": 1, "propre": "obligatoire"},
        {"lien": "b", "nature": "lien", "regle": "facultatif", "maximum": None, "propre": "facultatif"},
        {"lien": "c", "nature": "lien", "regle": "facultatif", "maximum": None, "fiches": 3},  # pas déclarée
        {"lien": "d", "nature": "champ", "regle": "facultatif", "valeur": "texte"},
        {"lien": "e", "nature": "champ", "regle": "obligatoire", "valeur": "booléen"},
        {"lien": "f", "nature": "lien", "regle": "interdit", "propre": "interdit", "fiches": 2},
    ]
    r = _js(f"const l = {json.dumps(lignes)};"
            "console.log(JSON.stringify([l.map(m.nombreDe), l.map((p) => m.choixNombre(p).length)]));")
    # une ligne que des fiches ont sans que le modèle l'écrive : « 0 ou plus » d'office (Kothor, 18/12)
    assert r == [["1", "0+", "0+", "0-1", None, ""], [4, 4, 4, 2, 0, 4]]


def test_un_sous_modele_peut_seulement_durcir():
    p = {"lien": "a", "nature": "lien", "regle": "obligatoire", "imposee": "obligatoire", "maximum_impose": 1}
    r = _js(f"const p = {json.dumps(p)};"
            "console.log(JSON.stringify(['0-1', '1', '0+', '1+'].map((v) => m.nombreImpossible(p, v))));")
    assert r[1] is None and all(r[i] for i in (0, 2, 3))


def test_noter_le_nombre():
    p = {"lien": "a", "nature": "lien", "regle": "facultatif", "maximum": None, "fiches": 2}
    r = _js(f"const p = {json.dumps(p)};"
            "const M = {type: 'Lieu', parent: null, liens: [p], encart: {lignes: []}};"
            "let att = m.noterNombre(m.attenteVide(), {...p, propre_enregistree: null}, '0+');"  # la déclarer
            "const r = [att.regles, att.limites];"
            "att = m.noterNombre(att, {...p, propre_enregistree: null}, '1');"
            "r.push(att.regles, att.limites, m.appliquerAttente(M, att).liens[0].maximum, m.resumeAttente(att));"
            "att = m.noterCibles(att, p, ['t1']);"
            "r.push(m.appliquerAttente(M, att, {t1: 'Faction'}).liens[0].cibles, m.corpsEnregistrement(att).cibles);"
            "console.log(JSON.stringify(r));")
    assert r[0] == {"a": "facultatif"} and r[1] == {}
    assert r[2] == {"a": "obligatoire"} and r[3] == {"a": 1} and r[4] == 1 and r[5] == ["1 propriété changée"]
    assert r[6]["tags"] == [{"id": "t1", "libelle": "Faction"}] and r[6]["propre"] and r[7] == {"a": ["t1"]}


def test_liste_unique_couleurs_et_noms():
    liens = [
        {"lien": "x", "libelle": "Date", "nature": "champ", "regle": "obligatoire", "declaree": True, "fiches": 0},
        {"lien": "i", "libelle": "Vieux", "nature": "lien", "regle": "interdit", "propre": "interdit", "fiches": 0},
        {"lien": "j", "libelle": "Fin", "nature": "lien", "regle": "interdit", "verrouillee": "Événement", "fiches": 0},
        {"lien": "~r", "libelle": "Membres", "nature": "lien", "sens": "entrant", "regle": "facultatif", "fiches": 5},
        {"lien": "h", "libelle": "Lieu", "nature": "lien", "regle": "obligatoire", "heritee": "obligatoire",
         "heritee_de": "Faction", "herite_de": "Faction", "maximum": 1, "maximum_propre": 1, "fiches": 4},
    ]
    r = _js(f"const l = {json.dumps(liens)};"
            "const v = m.liste(l);"
            "console.log(JSON.stringify([v.map((p) => p.lien), v.map((p) => m.couleur(p, true)),"
            " m.exclueParFamille(l).map((p) => p.lien),"
            " m.noterNouvelle(m.attenteVide(), l, 'membres', 'texte').erreur ?? null,"
            " m.noterNouvelle(m.attenteVide(), l, 'Vieux', 'texte').erreur ?? null,"
            " m.noterNouvelle(m.attenteVide(), l, 'Capitale', 'fiches', '0-1', ['t']).attente.proprietes]));")
    assert sorted(r[0]) == ["h", "x", "~r"]  # ni interdite sans fiche, ni règle de famille sans fiche
    couleurs = dict(zip(r[0], r[1], strict=True))
    assert couleurs["~r"] == {"classe": "deduite"} and couleurs["h"] == {"classe": "heritee"}  # plus de contour
    assert r[2] == ["j"]
    assert r[3] == "Le modèle a déjà une propriété « membres » : choisir un autre nom." and r[4] is None
    assert r[5] == [{"nom": "Capitale", "type": "fiches", "nombre": "0-1", "tags": ["t"]}]


def test_l_ecran_n_a_plus_qu_une_liste():
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "{#each CHOIX" not in page and "Facultatives" not in page.split("</script>", 1)[1]
    assert '<section class="bloc-regle proprietes-modele"' in page and "Une fiche peut en ajouter pour elle seule." in page
    assert "choixNombre(p)" in page and "noterNombre(" in page and "noterCibles(" in page
    assert '<option value="fiches">fiches</option>' in page and "Au moins" not in page


def test_nom_pris_dit_des_la_frappe_et_types_au_meme_style():
    """Kothor, 18/12 : le refus d'un nom déjà pris s'affiche dès qu'on l'a tapé (« Enregistrer » grisé) ; tous les types
    ont la même mise en page (comme la colonne Origine)."""
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "nomPris(attente, vue.liens, nouvelle.nom)" in page and "(remplie && !!refusNouvelle)" in page
    assert "refusBarre" in page  # dit dans la barre du bas (Kothor, 20/12)
    css = (SRC / "style.css").read_text(encoding="utf-8")
    assert ".type-ligne.deduit button.lien" not in css  # plus de gris italique pour un type déduit
    assert ".ligne-propriete .type-ligne { color: var(--discret); font-size: 0.85em;" in css
    if shutil.which("node"):
        sortie = subprocess.run(["node", "--input-type=module", "-e", """
          import { nomPris } from "./modeles.js";
          const liens = [{ nature: "champ", code: "Type", libelle: "Type" }];
          console.log(nomPris({}, liens, " type ") + "|" + nomPris({}, liens, "Surnom") + "|" + nomPris({}, liens, ""));
        """], cwd=SRC, capture_output=True, text=True, check=True).stdout.strip()
        assert sortie == "Le modèle a déjà une propriété « type » : choisir un autre nom.||"


def test_haut_du_bloc_proprietes_suit_le_defilement():
    """Kothor, 18/12 : le haut du bloc (titre, « + Ajouter une propriété », colonnes) reste visible en faisant
    défiler ; l'ajout est en haut, plus sous la liste."""
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    tete = page[page.index('<div class="tete-proprietes">'):]
    assert tete.index("{@render ajoutPropriete()}") < tete.index('ligne-propriete liste entete')
    assert page.count("{@render ajoutPropriete()}") == 1
    css = (SRC / "style.css").read_text(encoding="utf-8")
    assert ".tete-proprietes { position: sticky;" in css and ".bloc-regle.proprietes-modele { overflow: visible; }" in css


def test_tag_ajoute_dans_la_colonne_type_et_nom_sans_lien():
    """Kothor, 18/12 10 h 52 : ajouter un tag doit être plus intuitif (bouton « + tag » dans la colonne Type,
    pastilles retirables) ; pas de lien sur le nom de la propriété."""
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert '<span class="type-fiches">' in page and "plus-tag" in page and "+ tag" in page
    assert "editeur-cibles" not in page
    assert '<span class="nom-propriete">{p.libelle}</span>' in page


def test_plus_tag_visible_seulement_au_survol_de_la_ligne():
    """Kothor, 18/12 10 h 59 : le bouton « + tag » apparaît quand la souris est sur la ligne, disparaît sinon."""
    css = (SRC / "style.css").read_text(encoding="utf-8")
    assert ".ligne-propriete .type-fiches button.plus-tag { visibility: hidden; }" in css
    assert ".ligne-propriete:hover .type-fiches button.plus-tag" in css


def test_plus_de_mention_tag_du_modele():
    """Kothor, 18/12 12 h 39 : enlever « tag du modèle » partout (origine du tag et suggestions de la recherche)."""
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert '"🔒 tag du modèle"' not in page and '"tag du modèle"' not in page


def test_pastilles_de_tag_neutres():
    """Kothor, 18/12 12 h 42 : les tags du filtre ne sont plus verts/orange (tous auraient été verts)."""
    css = (SRC / "style.css").read_text(encoding="utf-8")
    regle = css[css.index(".tag-filtre {"):css.index(".tag-filtre button.x")]
    assert "tag-propre" not in regle and "tag-herite" not in regle


def test_modeles_deduits_en_pastilles_comme_les_tags():
    """Kothor, 18/12 12 h 43 : « il faut unifier » : plus de « (Modèle) » gris entre parenthèses, la même pastille."""
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert 'class="tag-filtre herite deduit"' in page
    assert '({p.vers.map(nomType).join(", ")})' not in page


def test_pastilles_de_tag_toutes_de_la_meme_couleur():
    """Kothor, 18/12 12 h 53 : un tag choisi n'est pas plus clair que les autres."""
    css = (SRC / "style.css").read_text(encoding="utf-8")
    assert ".tag-filtre.herite {" not in css


def test_sans_tag_ni_deduit_ecrit_toutes():
    """Kothor, 18/12 12 h 59 : une propriété « fiches » sans tag et sans fiche liée affiche « toutes »."""
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert '<span class="toutes" title="Aucun modèle : n\'importe quelle fiche">toutes</span>' in page
    css = (SRC / "style.css").read_text(encoding="utf-8")
    assert ".type-fiches .toutes { color: var(--voyant-orange); }" in css


def test_clic_sur_un_modele_du_type_ouvre_l_apercu_du_modele(cx):
    """Kothor, 18/12 13 h : un clic sur une pastille de la colonne Type l'ouvre dans l'aperçu latéral ; 22 h 10 :
    une propriété « fiches » vise des modèles, donc la pastille mène au MODÈLE, plus à son tag."""
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert 'href={x.modele ? "#/modele/" + encodeURIComponent(x.modele)' in page
    assert 'href={"#/modele/" + encodeURIComponent(v)}' in page
    from omnipotent import cibles
    ed.Edition(cx, "Kothor").regler_cibles("Personnage", {"Personnages:Naissance": ["modele:Événement"]})
    tag = cibles.lignes(cx, "type:Personnage")["Personnages:Naissance"]["tags"][0]
    assert tag["modele"] == "Événement"


def test_plus_de_pas_declaree():
    """Kothor, 18/12 18 h 31 : « pas déclarée » ne sert à rien ; un lien que des fiches ont est « 0 ou plus »,
    « déduite des fiches », pas gris ; le × seulement pour une propriété qu'aucune fiche n'utilise."""
    p = {"lien": "c", "nature": "lien", "regle": "facultatif", "maximum": None, "fiches": 3, "sens": "sortant"}
    r = _js(f"const p = {json.dumps(p)};"
            "console.log(JSON.stringify([m.couleur(p, false).classe, m.origineListe(p, {parent: null})]));")
    assert r == ["deduite", "déduite des fiches"]
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "— pas déclarée" not in page and "if (!p.nouvelle && p.fiches > 0) {" in page  # refusé au clic
