"""Vues, suite : brouillons masqués (onglet « Mes brouillons »), pastilles des univers, très grandes dates lisibles."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from omnipotent import edition as ed
from omnipotent import vues
from omnipotent.__main__ import main
from omnipotent.api import creer_app
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import CONFIG, importer
from omnipotent.organisation import organiser
from tests.test_organisation import _concepts

ICI = Path(__file__).parent
FORMAT_JS = ICI.parent / "interface" / "src" / "format.js"


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    return c


def _noms(t):
    return [x["nom"] for x in t["lignes"]]


# -- brouillons --------------------------------------------------------------------------------------

def test_brouillons_masques_par_defaut_et_onglet_mes_brouillons(cx):
    e = ed.Edition(cx, "Kothor")
    e.creer("Personnage", "Brouillon imaginaire", etat="brouillon")
    e.creer("Personnage", "Fiche à relire imaginaire", etat="à relire")
    tout = vues.tableau(cx, "Personnage", limite=500)
    assert "Brouillon imaginaire" not in _noms(tout)
    assert "Fiche à relire imaginaire" in _noms(tout)
    assert tout["brouillons"] == 1
    mes = vues.tableau(cx, "Personnage", brouillons=True)
    assert _noms(mes) == ["Brouillon imaginaire"] and mes["total"] == 1 and mes["brouillons"] == 1


def test_un_filtre_sur_l_etat_montre_les_brouillons(cx):
    ed.Edition(cx, "Kothor").creer("Personnage", "Brouillon imaginaire", etat="brouillon")
    t = vues.tableau(cx, "Personnage", filtres=[{"sorte": "etat", "op": "egal", "valeur": "brouillon"}])
    assert _noms(t) == ["Brouillon imaginaire"]


def test_api_tableau_brouillons(tmp_path):
    base = tmp_path / "o.db"
    c = ouvrir(base)
    importer(c, Export(ICI / "echantillon"))
    ed.Edition(c, "Kothor").creer("Culture", "Culture brouillon", etat="brouillon")
    c.close()
    client = TestClient(creer_app(base, None, "Kothor"))
    r = client.post("/api/tableau", json={"type": "Culture", "limite": 500}).json()
    assert "Culture brouillon" not in _noms(r) and r["brouillons"] == 1
    r = client.post("/api/tableau", json={"type": "Culture", "brouillons": True}).json()
    assert _noms(r) == ["Culture brouillon"]


# -- pastilles des univers ---------------------------------------------------------------------------

@pytest.fixture
def cx_univers(cx):
    _concepts(cx)
    organiser(cx, {**CONFIG, "pastilles_univers": {"Univers réels": "#5d6d7e", "Thanarchy": "#c0392b ☭"}})
    panipo = ed.resoudre(cx, "Talike Panipo")
    for terme in ("Thanarchy", "Univers réels"):
        cx.execute("INSERT INTO classement (objet_id, terme_id) VALUES (?, ?)",
                   (panipo, f"terme:categories-notion:{terme}"))
    return cx


def test_pastilles_posees_par_organiser_sans_ecraser_un_choix(cx_univers):
    cx = cx_univers
    assert ed.pastilles_univers(cx) == {"Univers réels": "#5d6d7e", "Thanarchy": "#c0392b ☭"}
    ed.poser_pastille(cx, "Thanarchy", "#000000")
    r = organiser(cx, {**CONFIG, "pastilles_univers": {"Thanarchy": "#c0392b ☭"}})
    assert r["pastilles"] == 0 and ed.pastilles_univers(cx)["Thanarchy"] == "#000000"


def test_sans_pastille_enregistree_celle_de_notion_sinon_celle_du_parent(cx):
    _concepts(cx)
    organiser(cx, {**CONFIG, "pastilles_univers": {}})  # rien d'enregistré (ex. base d'une version d'essai)
    cx.execute("INSERT INTO terme (id, axe_id, parent_id, libelle) VALUES ('terme:x', 'axe:univers', "
               "'terme:categories-notion:Thanarchy', 'Sous-Thanarchy')")
    p = ed.pastilles_univers(cx)
    assert p["Thanarchy"] == CONFIG["pastilles_univers"]["Thanarchy"] == "🟣"  # icône de la page Notion
    assert p["Sous-Thanarchy"] == "🟣"  # héritée
    assert "Univers réels" not in p
    ed.poser_pastille(cx, "Thanarchy", "#123456")
    assert ed.pastilles_univers(cx)["Sous-Thanarchy"] == "#123456"
    ed.poser_pastille(cx, "Thanarchy", "")  # vide : retour à la pastille par défaut
    assert ed.pastilles_univers(cx)["Thanarchy"] == "🟣"
    assert {u["libelle"]: u["pastille"] for u in ed.lister_univers(cx)}["Thanarchy"] == "🟣"


def test_pastille_emoji_ou_couleur_acceptee(cx_univers):
    for p in ("🔵", "#9b59b6 ⇄", "purple"):
        ed.poser_pastille(cx_univers, "Thanarchy", p)
        assert ed.pastilles_univers(cx_univers)["Thanarchy"] == p


def test_pastille_illisible_ou_univers_inconnu_refuses(cx_univers):
    with pytest.raises(ed.ErreurEdition):
        ed.poser_pastille(cx_univers, "Thanarchy", "rouge vif et gras")
    with pytest.raises(ed.ErreurEdition):
        ed.poser_pastille(cx_univers, "Univers inexistant", "#fff")


def test_chaque_ligne_porte_ses_univers_avec_pastille(cx_univers):
    t = vues.tableau(cx_univers, "Personnage")
    panipo = next(x for x in t["lignes"] if x["nom"] == "Talike Panipo")
    assert panipo["univers"] == [{"libelle": "Thanarchy", "pastille": "#c0392b ☭"}]  # le plus précis
    assert all(x["univers"] == [] for x in t["lignes"] if x["nom"] != "Talike Panipo")
    # l'univers n'est plus une colonne par défaut (il est en pastille), mais reste disponible, une seule fois
    assert not any(c["sorte"] == "univers" for c in t["colonnes"])
    dispo = vues.colonnes_disponibles(cx_univers, "Personnage")
    assert [c["sorte"] for c in dispo].count("univers") == 1
    assert not any(c["sorte"] == "axe" and c["code"] == "univers" for c in dispo)
    t = vues.tableau(cx_univers, "Personnage", colonnes=[{"sorte": "univers"}],
                     filtres=[{"sorte": "univers", "op": "a", "valeur": "Univers réels"}])
    assert [(x["nom"], x["valeurs"]) for x in t["lignes"]] == [("Talike Panipo", [["Thanarchy"]])]


def test_pastille_en_tete_de_fiche_et_dans_l_encart(cx_univers):
    cx = cx_univers
    f = ed.fiche(cx, ed.resoudre(cx, "Talike Panipo"))
    assert f["pastilles"] == {"Thanarchy": "#c0392b ☭"}
    entree = next(x for x in f["encart"] if x["libelle"] == "Univers")
    assert entree["valeurs"] == [[{"texte": "Thanarchy", "pastille": "#c0392b ☭"}]]


def test_commande_pastille(tmp_path, capsys):
    base = tmp_path / "o.db"
    c = ouvrir(base)
    importer(c, Export(ICI / "echantillon"))
    _concepts(c)
    organiser(c, CONFIG)
    c.close()
    commun = ["--base", str(base), "--donnees", str(tmp_path / "absent")]
    assert main([*commun, "pastille", "Thanarchy", "#123456"]) == 0
    assert main([*commun, "pastille"]) == 0
    assert "Thanarchy : #123456" in capsys.readouterr().out
    assert main([*commun, "pastille", "Thanarchy", "pas une couleur du tout"]) == 1


# -- très grandes dates ------------------------------------------------------------------------------

@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_tres_grandes_dates_lisibles():
    textes = ["-2857106000", "-65000000", "-1500000", "-50000", "-9999", "1917-11-07", "1917-11", "2300000",
              "Année 3 du calendrier lunaire"]
    script = (f"import({json.dumps(FORMAT_JS.as_uri())}).then((f) => console.log(JSON.stringify("
              f"{json.dumps(textes)}.map((t) => f.dateFr(t).replace(/[\\u202f\\u00a0]/g, ' ')))))")
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True,
                            check=True).stdout
    assert json.loads(sortie) == [
        "il y a 2,86 milliards d'années", "il y a 65 millions d'années", "il y a 1,5 million d'années",
        "il y a 52 000 ans", "-9999", "7 novembre 1917", "novembre 1917", "an 2,3 millions",
        "Année 3 du calendrier lunaire"]


# -- la migration des pastilles s'applique en place --------------------------------------------------

def test_migration_pastille_en_place_sans_tout_relire(tmp_path, monkeypatch):
    """Sur le PC, la nouvelle version ajoute la colonne des pastilles à la base existante (sans la relire) ;
    une pastille changée dans le cloud arrive ensuite par la mise à jour partielle."""
    import omnipotent.base as b
    import omnipotent.synchro as s
    from tests.test_synchro import git

    git("init", "-q", "--bare", "-b", "main", str(tmp_path / "depot.git"))
    for poste in ("pc", "cloud"):
        git("clone", "-q", str(tmp_path / "depot.git"), str(tmp_path / poste))
    toutes = b.migrations()
    monkeypatch.setattr(b, "migrations", lambda: [m for m in toutes if m[0] < 7])  # ancienne version du code
    import omnipotent.organisation as org
    monkeypatch.setattr(org, "poser_pastilles", lambda cx, p: 0)
    monkeypatch.setattr(org, "poser_calculs", lambda cx, c: 0)  # ni les liens calculés (0008)
    monkeypatch.setattr(org, "poser_sans_reciproque", lambda cx, c: 0)  # ni les liens à sens unique (0009)
    cx = b.ouvrir(tmp_path / "cloud.db")
    importer(cx, Export(ICI / "echantillon"))
    _concepts(cx)
    organiser(cx, CONFIG)
    cx.close()
    s.envoyer(tmp_path / "cloud", tmp_path / "cloud.db", "Import initial", auteur="Claude")
    s.recuperer(tmp_path / "pc", tmp_path / "pc.db")
    assert b.ouvrir(tmp_path / "pc.db").execute("PRAGMA user_version").fetchone()[0] == 6
    monkeypatch.undo()  # nouvelle version du code (cette PR)

    def interdit(*a, **k):
        raise AssertionError("tout relire n'aurait pas dû être nécessaire")
    monkeypatch.setattr(s, "lire", interdit)
    pc = b.ouvrir(tmp_path / "pc.db")  # migration 0007 appliquée en place
    assert pc.execute("PRAGMA user_version").fetchone()[0] >= 7
    assert ed.pastilles_univers(pc)["Thanarchy"] == "🟣"  # icône Notion, sans rien relire
    nb = pc.execute("SELECT count(*) FROM objet").fetchone()[0]
    pc.close()
    assert not s.recuperer(tmp_path / "pc", tmp_path / "pc.db")  # rien de nouveau : rien à relire

    cloud = b.ouvrir(tmp_path / "cloud.db")
    ed.poser_pastille(cloud, "Thanarchy", "#123456")
    cloud.close()
    s.envoyer(tmp_path / "cloud", tmp_path / "cloud.db", "pastille", auteur="Claude")
    etapes = []
    assert s.recuperer(tmp_path / "pc", tmp_path / "pc.db", progres=lambda e, f, n: etapes.append(e))
    assert "Mise à jour des catalogues" in etapes
    pc = b.ouvrir(tmp_path / "pc.db")
    assert ed.pastilles_univers(pc)["Thanarchy"] == "#123456"
    assert pc.execute("SELECT count(*) FROM objet").fetchone()[0] == nb


# -- retours de Kothor sur la première version -------------------------------------------------------

def test_creer_un_brouillon_depuis_l_interface(tmp_path):
    base = tmp_path / "o.db"
    c = ouvrir(base)
    importer(c, Export(ICI / "echantillon"))
    c.close()
    client = TestClient(creer_app(base, None, "Kothor"))
    # exactement ce qu'envoie « Nouvelle fiche »
    r = client.post("/api/objets", json={"type": "Événement", "nom": "test", "note": None, "etat": "brouillon",
                                         "sources": [], "extrait": None})
    assert r.status_code == 200, r.text
    assert client.get(f"/api/objets/{r.json()['id']}").json()["etat_redaction"] == "brouillon"
    t = client.post("/api/tableau", json={"type": "Événement", "brouillons": True}).json()
    assert [x["nom"] for x in t["lignes"]] == ["test"]


def test_erreur_inattendue_lisible_au_lieu_de_internal_server_error(tmp_path, monkeypatch):
    base = tmp_path / "o.db"
    ouvrir(base).close()

    def panne(*a, **k):
        raise RuntimeError("panne imprévue")
    monkeypatch.setattr(ed.Edition, "creer", panne)
    client = TestClient(creer_app(base, None, "Kothor"), raise_server_exceptions=False)
    r = client.post("/api/objets", json={"type": "Événement", "nom": "test"})
    assert r.status_code == 500
    assert "RuntimeError" in r.json()["detail"] and "panne imprévue" in r.json()["detail"]


def test_pastille_devant_le_nom_de_la_fiche():
    fiche = (ICI.parent / "interface" / "src" / "Fiche.svelte").read_text(encoding="utf-8")
    assert re.search(r'<h1 class="titre-fiche">\{#each f\.univers[^}]*\}<Pastille', fiche)


def test_migration_par_plusieurs_requetes_a_la_fois_sans_verrouiller_la_base(tmp_path, monkeypatch):
    """À la première ouverture d'une nouvelle version (ex. « Essayer une PR »), l'interface envoie plusieurs
    requêtes à la fois : une seule migre la base, et elle reste ensuite modifiable (avant : « database is
    locked » en créant une fiche ou en changeant l'univers)."""
    import threading

    import omnipotent.base as b
    import omnipotent.organisation as org

    toutes = b.migrations()
    monkeypatch.setattr(b, "migrations", lambda: [m for m in toutes if m[0] < 7])
    monkeypatch.setattr(org, "poser_pastilles", lambda cx, p: 0)
    monkeypatch.setattr(org, "poser_calculs", lambda cx, c: 0)  # ni les liens calculés (0008)
    monkeypatch.setattr(org, "poser_sans_reciproque", lambda cx, c: 0)  # ni les liens à sens unique (0009)
    base = tmp_path / "o.db"
    c = b.ouvrir(base)
    importer(c, Export(ICI / "echantillon"))
    c.close()
    monkeypatch.undo()

    erreurs, connexions = [], []
    depart = threading.Barrier(8)

    def requete():
        depart.wait()
        try:
            connexions.append(b.ouvrir(base))  # gardées ouvertes, comme celles du serveur
        except Exception as e:  # noqa: BLE001
            erreurs.append(e)
    fils = [threading.Thread(target=requete) for _ in range(8)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    assert erreurs == []
    cx = b.ouvrir(base)
    cx.execute("PRAGMA busy_timeout = 2000")
    assert cx.execute("PRAGMA user_version").fetchone()[0] == max(n for n, _ in toutes)
    ed.Edition(cx, "Kothor").creer("Événement", "test", etat="brouillon")  # la base n'est pas verrouillée


def test_decoupage_des_migrations_en_instructions():
    from omnipotent.base import _instructions
    sql = "-- un commentaire ; avec point-virgule\nALTER TABLE t ADD COLUMN a TEXT;\n\nCREATE INDEX i ON t(a);\n-- fin\n"
    assert _instructions(sql) == ["-- un commentaire ; avec point-virgule\nALTER TABLE t ADD COLUMN a TEXT;",
                                  "CREATE INDEX i ON t(a);"]
