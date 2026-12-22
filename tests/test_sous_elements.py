"""Sous-éléments d'une fiche (Kothor, 15 et 22/12) : la hiérarchie « Élément parent » n'est plus une propriété comme
les autres. Tout passe par le rôle « parent » des types de lien (aucun nom en dur) : arbre des enfants sur la fiche
mère, fil des parents sous le titre, création, rattachement, déplacement et détachement, filtre « sous » des listes
et de la CLI."""

import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent import masse, vues
from omnipotent.api import creer_app
from omnipotent.base import ouvrir

try:
    from omnipotent.edition import hierarchie
except ImportError:  # code d'avant : chaque test échoue sur son premier appel, au lieu d'arrêter la collecte
    hierarchie = None
from tests.test_recettes_calculs import _preparer

SRC = Path(__file__).parent.parent / "interface" / "src"
PARENTS = ("Cultures:élément parent", "Factions:élément parent", "Géographie:Élément parent", "Histoire:élément parent")


def _avec_roles(cx):
    e = ed.Edition(cx, "Claude")
    for code in PARENTS:
        e.role_type_relation(code, "parent")
    return e


@pytest.fixture
def cx():
    c = _preparer(ouvrir(":memory:"))
    _avec_roles(c)
    return c


def _id(cx, nom):
    return cx.execute("SELECT objet_id FROM nom WHERE texte = ?", (nom,)).fetchone()[0]


def _noms(cx, ids):
    return [cx.execute("SELECT texte FROM nom WHERE objet_id = ?", (i,)).fetchone()[0] for i in ids]


def test_arbre_et_fil_des_parents(cx):
    con, soc = _id(cx, "CON (Nomolol)"), _id(cx, "SOC")
    r = hierarchie.sous_elements(cx, con, tout_compter=True)
    assert soc in [x["id"] for x in r["enfants"]]
    ligne = next(x for x in r["enfants"] if x["id"] == soc)
    assert ligne["enfants"] >= 1 and ligne["modele"]  # compte de ses propres enfants, modèle affiché
    assert r["en_tout"] >= r["total"] + 1
    assert hierarchie.chemins(cx, _id(cx, "Kupekugo")) == [[{"id": con, "nom": "CON (Nomolol)"},
                                                            {"id": soc, "nom": "SOC"}]]
    from omnipotent.edition import lecture
    f = lecture.fiche(cx, soc)
    assert f["parents"] == [[{"id": con, "nom": "CON (Nomolol)"}]]
    assert f["sous_elements"]["total"] >= 1 and f["sous_elements"]["possible"]
    assert set(f["sous_elements"]["types"]) == set(PARENTS)
    # la hiérarchie n'est plus une propriété « à plat » : ni dans les propriétés ni dans « Pointent ici »
    from omnipotent.edition import proprietes
    roles = {r[0] for r in cx.execute("SELECT code FROM type_relation WHERE role_temps = 'parent'")}
    assert not any(g["type_relation"] in roles for g in proprietes.pointent_ici(cx, con))


def test_rien_en_dur_sans_role_pas_de_hierarchie():
    c = _preparer(ouvrir(":memory:"))  # aucun type de lien au rôle parent
    soc = _id(c, "SOC")
    assert hierarchie.types_parent(c) == []
    assert hierarchie.sous_elements(c, soc)["total"] == 0
    assert hierarchie.chemins(c, soc) == []
    assert hierarchie.modeles_enfants(c, soc) == []
    assert not hierarchie.a_une_hierarchie(c, soc)


def test_creer_rattacher_deplacer_detacher(cx):
    e = ed.Edition(cx, "Claude")
    soc, con, kup = _id(cx, "SOC"), _id(cx, "CON (Nomolol)"), _id(cx, "Kupekugo")
    assert hierarchie.modeles_enfants(cx, soc)[0]["code"] == "Faction"  # celui de la mère d'abord
    nouvelle = e.creer_sous("SOC", "Faction", "Nouvelle section")
    assert hierarchie.parents(cx, nouvelle) == [soc]
    with pytest.raises(ed.ErreurEdition, match="boucle|sous elle-même|descend"):
        e.rattacher("CON (Nomolol)", "Kupekugo")
    with pytest.raises(ed.ErreurEdition):
        e.rattacher("Kupekugo", "SOC")  # déjà rangée là
    with pytest.raises(ed.ErreurEdition):
        e.rattacher("Kupekugo", "Guerre dozoni rosum")  # le modèle Faction ne se range pas sous une guerre
    e.deplacer_sous("Kupekugo", "SOC", "CON (Nomolol)")
    assert hierarchie.parents(cx, kup) == [con]
    e.detacher_de("Kupekugo", "CON (Nomolol)")
    assert hierarchie.parents(cx, kup) == []
    assert cx.execute("SELECT 1 FROM objet WHERE id = ?", (kup,)).fetchone()  # la fiche reste


def test_filtre_sous_listes_et_masse(cx):
    soc = _id(cx, "SOC")
    t = vues.tableau(cx, "Faction", filtres=[{"sorte": "lien", "code": "Factions:élément parent", "op": "sous",
                                              "valeur": "CON (Nomolol)"}])
    assert soc in [ligne["id"] for ligne in t["lignes"]]  # la mère elle-même ou ce qui est rangé dessous
    with pytest.raises(ed.ErreurEdition):
        vues.tableau(cx, "Faction", filtres=[{"sorte": "lien", "code": "Factions:élément parent", "op": "sous",
                                              "valeur": "Fiche qui n'existe pas"}])
    # apostrophe droite tapée au clavier ou typographique dans le nom : même fiche (Kothor, 22/12)
    ed.Edition(cx, "Claude").modifier("CON (Nomolol)", alias=["L’union d’essai"])
    for tape in ("L'union d'essai", "l’union d’essai "):
        t = vues.tableau(cx, "Faction", filtres=[{"sorte": "lien", "code": "Factions:élément parent", "op": "sous",
                                                  "valeur": tape}])
        assert soc in [ligne["id"] for ligne in t["lignes"]], tape
    f = masse.Filtre(sous=["CON (Nomolol)"])
    assert "sous « CON (Nomolol) »" in f.texte()
    ids = {r[0] for r in cx.execute(f"SELECT o.id FROM objet o WHERE {f.condition(cx, 'o')[0]}",
                                    f.condition(cx, "o")[1])}
    assert soc in ids and _id(cx, "Kupekugo") in ids and _id(cx, "CON (Nomolol)") not in ids


def test_nom_partage_entre_types_au_meme_role(cx):
    e = ed.Edition(cx, "Claude")
    for code in PARENTS:
        masse.renommer_type_lien(e, code, inverse="Sous-éléments", appliquer=True)
    noms = {r[0] for r in cx.execute("SELECT libelle_inverse FROM type_relation WHERE role_temps = 'parent'")}
    assert noms == {"Sous-éléments"}
    assert hierarchie.sous_elements(cx, _id(cx, "SOC"))["titre"] == "Sous-éléments"
    # un type sans ce rôle ne peut toujours pas prendre ce nom
    autre = cx.execute("SELECT code FROM type_relation WHERE role_temps IS NULL AND symetrique = 0").fetchone()[0]
    with pytest.raises(ed.ErreurEdition, match="nomme déjà"):
        masse.renommer_type_lien(e, autre, inverse="Sous-éléments", appliquer=True)


def test_api_tout_part_avec_enregistrer(tmp_path):
    """Les sous-éléments se changent dans le mode Modifier de la fiche mère (Kothor, 22/12) : écrits par son
    « Enregistrer », d'un bloc avec le reste (un refus n'écrit rien)."""
    base = tmp_path / "t.db"
    c = _preparer(ouvrir(base))
    _avec_roles(c)
    c.commit()
    c.close()
    client = TestClient(creer_app(base, auteur="Kothor"))
    c = ouvrir(base)
    soc, con, kup = _id(c, "SOC"), _id(c, "CON (Nomolol)"), _id(c, "Kupekugo")
    r = client.get(f"/api/objets/{con}/sous-elements", params={"tout_compter": True}).json()
    assert soc in [x["id"] for x in r["enfants"]]
    assert "Faction" in [m["code"] for m in client.get(f"/api/objets/{soc}/modeles-enfants").json()]
    # créer ici + déplacer Kupekugo sous CON, d'un seul « Enregistrer » de SOC
    rep = client.post(f"/api/objets/{soc}/enregistrer", json={"sous_elements": {
        "creer": [{"type": "Faction", "nom": "Section créée"}], "deplacer": [{"enfant": kup, "nouvelle": con}]}})
    assert rep.status_code == 200, rep.text
    sous_soc = client.get(f"/api/objets/{soc}/sous-elements").json()["enfants"]
    assert [x["nom"] for x in sous_soc] == ["Section créée"]
    assert client.get(f"/api/objets/{kup}").json()["parents"] == [[{"id": con, "nom": "CON (Nomolol)"}]]
    # rattacher + détacher
    cree = sous_soc[0]["id"]
    assert client.post(f"/api/objets/{con}/enregistrer", json={"sous_elements": {
        "rattacher": [cree], "detacher": [kup]}}).status_code == 200
    assert client.get(f"/api/objets/{kup}").json()["parents"] == []
    assert len(client.get(f"/api/objets/{cree}").json()["parents"]) == 2  # sous SOC et sous CON
    # refus (boucle) : rien n'est écrit, pas même le nom changé dans le même « Enregistrer »
    rep = client.post(f"/api/objets/{soc}/enregistrer", json={"nom": "SOC renommée",
                                                             "sous_elements": {"rattacher": [con]}})
    assert rep.status_code == 400
    assert client.get(f"/api/objets/{soc}").json()["noms"][0]["texte"] == "SOC"
    # créer sous une fiche de l'arbre (menu ⋯ d'une ligne) ; une fiche hors de l'arbre est refusée
    assert client.post(f"/api/objets/{con}/enregistrer", json={"sous_elements": {
        "creer": [{"type": "Faction", "nom": "Sous-section", "mere": soc}]}}).status_code == 200
    assert "Sous-section" in [x["nom"] for x in client.get(f"/api/objets/{soc}/sous-elements").json()["enfants"]]
    autre = _id(c, "Guerre dozoni rosum")
    assert client.post(f"/api/objets/{con}/enregistrer", json={"sous_elements": {
        "creer": [{"type": "Faction", "nom": "Hors arbre", "mere": autre}]}}).status_code == 400
    # plus d'écriture immédiate hors du mode Modifier
    assert client.post(f"/api/objets/{soc}/ranger", json={"enfant": kup}).status_code in (404, 405)


def test_cli_filtre_sous(tmp_path):
    base = tmp_path / "t.db"
    c = _preparer(ouvrir(base))
    _avec_roles(c)
    c.commit()
    c.close()
    r = subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(base), "--donnees",
                        str(tmp_path / "sans-donnees"), "modifier", "--sous", "CON (Nomolol)", "--etat", "à relire",
                        "--journal", "-"], capture_output=True, text=True, encoding="utf-8", check=False)
    assert r.returncode == 0, r.stderr + r.stdout
    assert "sous « CON (Nomolol) »" in r.stdout + r.stderr


def test_ecran():
    fiche = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert "<SousElements" in fiche and "fil-parents" in fiche
    bloc = (SRC / "SousElements.svelte").read_text(encoding="utf-8")
    for texte in ("Tout déplier", "Rattacher une fiche…", "+ Créer un sous-élément", "Déplacer sous une autre fiche…",
                  "Détacher", "Voir les", "à créer", "à rattacher"):
        assert texte in bloc, texte
    # les changements ne s'écrivent qu'avec « Enregistrer » : aucun appel d'écriture dans le bloc, boutons en mode Modifier
    assert "api.ranger" not in bloc and "api.creerSousElement" not in bloc and "{#if edition}" in bloc
    assert "sous_elements" in fiche and "form.sousElements" in fiche
    # créer : seulement depuis le menu ⋯ d'une fiche de l'arbre, pas de bouton direct (Kothor, 22/12)
    assert "+ Nouveau sous-élément" not in bloc and "ouvrirCreation(o)" in bloc
    # pas une 2e fois « Sous-éléments » dans le mode Modifier : les liens entrants au rôle parent n'y sont plus à plat
    assert "f.sous_elements?.types?.includes(g.type_relation)" in fiche
    assert "Élément parent" not in bloc.split("</script>")[0]  # aucun nom de lien en dur dans le code
    liste = (SRC / "Liste.svelte").read_text(encoding="utf-8")
    assert '["sous",' in liste
    # la fiche du haut se choisit dans la recherche (noms proposés), pas en tapant son nom exact (Kothor, 22/12)
    assert 'f.op === "sous"' in liste and "f.valeur = r.id" in liste


def test_recherche_distingue_les_homonymes(cx):
    """Deux fiches de même nom et même modèle (deux « Europe de l’ouest ») : la recherche dit sous quoi chacune est
    rangée, pour choisir la bonne (Kothor, 22/12)."""
    from omnipotent.edition.recherche import chercher
    e = ed.Edition(cx, "Claude")
    e.creer_sous("SOC", "Faction", "Section jumelle")
    e.creer_sous("CON (Nomolol)", "Faction", "Section jumelle")
    trouves = [r for r in chercher(cx, "Section jumelle") if r["nom"] == "Section jumelle"]
    assert sorted(r["sous"] for r in trouves) == ["CON (Nomolol)", "SOC"]
    assert "sous" not in next(r for r in chercher(cx, "Kupekugo") if r["nom"] == "Kupekugo")
    assert "r.sous" in (SRC / "Recherche.svelte").read_text(encoding="utf-8")
