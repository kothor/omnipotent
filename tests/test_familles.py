"""Familles des modèles (Événement, Entité, Article) : la seule chose codée en dur d'un modèle (voir
omnipotent/familles.py). On n'hérite qu'au sein de sa famille ; ranger un modèle ailleurs garde ce qui
s'appliquait à lui."""

import json
import subprocess
import sys

import pytest

from omnipotent import divergence, familles, formes, masse, modeles, proprietes_calculees
from omnipotent import edition as ed
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer
from tests.test_evenements_prolonges import _cadre, _guerre


@pytest.fixture
def cx():
    c = _preparer(ouvrir(":memory:"))
    _cadre(c)
    return c


def _tid(cx, code):
    return modeles._type_id(cx, code)


def test_famille_posee_a_l_import_et_heritee(cx):
    assert familles.famille(cx, _tid(cx, "Événement")) == familles.EVENEMENT
    assert familles.famille(cx, _tid(cx, "Événement ponctuel")) == familles.EVENEMENT  # héritée
    assert familles.famille(cx, _tid(cx, "Faction")) == familles.ENTITE
    assert familles.famille(cx, _tid(cx, "Concept")) == familles.ARTICLE  # par défaut
    # posée sur la racine seulement
    assert cx.execute("SELECT famille FROM type WHERE code='Événement ponctuel'").fetchone()[0] is None
    types = {t["code"]: t for t in ed.lister_types(cx)}
    assert types["Personnage"]["famille"] == "entite" and types["Concept"]["famille"] == "article"


def test_lire_une_famille():
    assert familles.lire("Entité") == familles.lire("entite") == familles.ENTITE
    assert familles.lire(" événement ") == familles.EVENEMENT
    with pytest.raises(familles.ErreurFamille, match="Événement, Entité, Article"):
        familles.lire("Période")


def test_on_n_herite_qu_au_sein_de_sa_famille(cx):
    e = ed.Edition(cx, "Kothor")
    with pytest.raises(ed.ErreurEdition, match="on n'hérite qu'au sein de sa famille.*--famille Entité"):
        e.deplacer_modele("Événement ponctuel", "Faction")
    with pytest.raises(ed.ErreurEdition, match="on n'hérite qu'au sein de sa famille"):
        e.creer_modele("Bataille longue", "Événement", famille="Entité")
    with pytest.raises(ed.ErreurEdition, match="le ranger ailleurs"):
        e.regler_famille("Événement ponctuel", "Entité")  # un sous-modèle a la famille de son parent
    # demandé explicitement : la famille change, et celle des sous-modèles avec
    e.creer_modele("Mouvement", "Événement")
    e.creer_modele("Grève générale", "Mouvement")
    e.deplacer_modele("Mouvement", None, famille="Entité")
    assert familles.famille(cx, _tid(cx, "Grève générale")) == familles.ENTITE
    assert _tid(cx, "Grève générale") not in divergence._types_ponctuels(cx)
    assert _tid(cx, "Événement ponctuel") in divergence._types_ponctuels(cx)
    # créé sous un parent, un modèle prend sa famille
    e.creer_modele("Bataille longue", "Mouvement")
    assert familles.famille(cx, _tid(cx, "Bataille longue")) == familles.ENTITE


def test_changer_la_famille_d_un_modele_racine_et_historique(cx):
    e = ed.Edition(cx, "Kothor")
    e.regler_famille("Concept", "Entité")
    assert familles.famille(cx, _tid(cx, "Concept")) == familles.ENTITE
    with pytest.raises(ed.ErreurEdition, match="rien à modifier"):
        e.regler_famille("Concept", "entite")
    apres = json.loads(cx.execute("SELECT apres FROM historique WHERE ligne_id = ? ORDER BY id DESC LIMIT 1",
                                  (_tid(cx, "Concept"),)).fetchone()[0])
    assert apres["famille"] == "entite"
    assert "famille : Entité" in str(ed.historique(cx, _tid(cx, "Concept"))[0]["resume"])


def test_deplacer_garde_champs_regles_et_encart(cx):
    e = ed.Edition(cx, "Kothor")
    e.regler_lien("Événement", "Histoire:Géographie", "obligatoire")
    e.regler_encart("Événement", ["sorte:periode"])
    e.creer_modele("Mouvement", "Événement")
    g = e.creer("Mouvement", "Grève continue", champs={"début": "1995-11-24"})
    e.modifier(g, champs={"en cours": "oui"})
    assert formes.en_cours(cx, g)
    e.deplacer_modele("Mouvement", None, famille="Entité")
    prolonge = _tid(cx, "Mouvement")
    # le champ « en cours » est recopié sur le modèle, et la valeur de la fiche suit
    assert formes.a_le_champ(cx, prolonge, "en cours")
    assert formes.en_cours(cx, g)
    assert cx.execute("SELECT c.type_id FROM valeur v JOIN champ c ON c.id = v.champ_id WHERE v.objet_id = ? "
                      "AND c.code = 'en cours'", (g,)).fetchone()[0] == prolonge
    # la règle et l'encart qu'il tenait d'Événement restent
    assert modeles.regle(cx, "Mouvement", "Histoire:Géographie") == "obligatoire"
    assert [x["cle"] for x in modeles.encart_du_modele(cx, "Mouvement")["lignes"]] == ["sorte:periode"]
    assert "periode" in proprietes_calculees.propres(cx, prolonge)  # la propriété calculée suit (PR 8)
    # les règles de la famille ne sont pas recopiées : celles de la nouvelle famille valent (plus de date)
    assert modeles.regle(cx, "Mouvement", "champ:début") == "interdit"
    assert not modeles.regles_propres(cx, prolonge).get("champ:début")
    assert "champ:début" in {d["propriete"] for d in modeles.defauts_fiche(cx, g)}
    # rangé sous un parent qui a déjà le champ : la valeur passe au champ du parent
    e.creer_modele("Conflit armé", "Événement")
    guerre = e.creer("Conflit armé", "Guerre du Pacifique test")
    e.modifier(guerre, champs={"en cours": "oui"})
    e.deplacer_modele("Conflit armé", "Mouvement", famille="Entité")
    assert cx.execute("SELECT c.type_id FROM valeur v JOIN champ c ON c.id = v.champ_id WHERE v.objet_id = ? "
                      "AND c.code = 'en cours'", (guerre,)).fetchone()[0] == prolonge
    assert "en cours" not in {c["code"] for c in ed.lister_champs(cx, "Conflit armé")
                              if c["type"] == "Conflit armé"}  # pas de champ en double


def test_forme_selon_la_famille(cx):
    e = ed.Edition(cx, "Kothor")
    ecarts = lambda o: {d["propriete"]: d for d in formes.defauts(cx, o)}
    # un événement de la famille Événement n'a qu'une date
    ev = e.creer("Événement ponctuel", "Siège bref", champs={"début": "1848-03-15"})
    assert not ecarts(ev)
    with pytest.raises(ed.ErreurEdition, match="interdit"):  # pas d'événement de fin : règle de la famille
        e.lier(ev, "Histoire:Fin", e.creer("Événement ponctuel", "Fin du siège", champs={"début": "1848-03-20"}))
    # une entité est datée par ses événements, pas par une date
    assert not ecarts(_guerre(e))
    with pytest.raises(modeles.ErreurModele, match="interdit"):
        e.creer("Événement prolongé", "Crise datée", champs={"début": "1929"})
    assert "Pas d'événement de début" in ecarts(e.creer("Événement prolongé", "Crise sans date"))["forme:debut"][
        "message"]


def test_filtre_forme_pour_couper_un_modele_mixte(cx):
    e = ed.Edition(cx, "Kothor")
    e.creer_modele("Opération", famille="Article")  # une ancienne fiche mêlée : ni Événement, ni Entité
    e.creer_champ("Opération", "début", "date")
    breve = e.creer("Opération", "Bataille d'un jour", champs={"début": "1815-06-18"})
    longue = e.creer("Opération", "Bataille de quatre jours")
    e.lier(longue, "Histoire:Début", e.creer("Événement ponctuel", "Début de bataille", champs={"début": "1813-10-16"}))
    e.lier(longue, "Histoire:Fin", e.creer("Événement ponctuel", "Fin de bataille", champs={"début": "1813-10-19"}))
    ponctuel = masse.Filtre(["Opération"], forme="ponctuel")
    prolonge = masse.Filtre(["Opération"], forme="prolongé")
    assert ponctuel.fiches(cx, e) == [breve] and prolonge.fiches(cx, e) == [longue]
    with pytest.raises(ed.ErreurEdition, match="forme inconnue"):
        masse.Filtre(["Opération"], forme="rond").fiches(cx, e)
    # la coupe : les fiches longues passent dans un modèle de la famille Entité
    e.creer_modele("Opération prolongée", famille="Entité")
    b = masse.modifier(e, prolonge, type_code="Opération prolongée", appliquer=True)
    assert b.compte == 1
    assert cx.execute("SELECT t.code FROM objet o JOIN type t ON t.objet_id = o.type_id WHERE o.id=?",
                      (longue,)).fetchone()[0] == "Opération prolongée"
    assert ponctuel.fiches(cx, e) == [breve]


def test_le_nom_affiche_vient_de_la_fiche_du_modele(cx):
    """Plus de nom écrit dans le code : sans nom changé, un modèle s'affiche sous son code."""
    e = ed.Edition(cx, "Kothor")
    e.modifier(_tid(cx, "Événement"), nom="Événement")
    assert {t["code"]: t["libelle"] for t in ed.lister_types(cx)}["Événement"] == "Événement"


def test_ligne_de_commande(tmp_path):
    base = tmp_path / "o.db"
    _preparer(ouvrir(base)).close()
    lancer = lambda *x: subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(base), *x],
                                       capture_output=True, text=True, check=False)
    r = lancer("modele", "Événement prolongé", "--deplacer", "Faction")
    assert r.returncode != 0 and "--famille Entité" in r.stderr + r.stdout
    r = lancer("modele", "Événement prolongé", "--deplacer", "racine", "--famille", "Entité")
    assert r.returncode == 0 and "famille Entité" in r.stdout
    r = lancer("modele", "Événement", "--regle", "champ:début=facultatif")
    assert r.returncode != 0 and "verrouillée" in r.stderr + r.stdout
    r = lancer("modele", "Événement")
    assert "règle fondamentale de la famille Événement" in r.stdout
    r = lancer("modele", "Concept", "--famille", "Événement")
    assert r.returncode == 0 and "famille Événement" in r.stdout
    r = lancer("modele", "--nouveau", "Récit court", "--famille", "Article")
    assert r.returncode == 0 and "famille Article" in r.stdout
    r = lancer("modifier", "--type", "Événement", "--forme", "prolongé", "--etat", "à relire")
    assert r.returncode == 0, r.stderr
