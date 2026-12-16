"""Tags (les termes de classement, sauf les univers) : posés sur un modèle (obligatoire, interdit, facultatif) et
règles entre tags (voir omnipotent/tags.py)."""

import subprocess
import sys

import pytest

from omnipotent import donnees, masse, modeles, tags
from omnipotent import edition as ed
from omnipotent.base import ouvrir
from tests.test_divergence import _preparer


def _cadre(cx):
    e = ed.Edition(cx, "Kothor")
    e.creer_terme("cadre", "Histoire", nouvel_axe="Cadre")
    e.creer_terme("cadre", "Récit")
    e.creer_terme("cadre", "Datation")
    return e


@pytest.fixture
def cx():
    c = _preparer(ouvrir(":memory:"))
    _cadre(c)
    return c


def _fiches(cx, e, **kw):
    return set(masse.Filtre(**kw).fiches(cx, e))


def test_un_tag_obligatoire_vaut_pour_toutes_les_fiches_du_modele(cx):
    e = ed.Edition(cx, "Kothor")
    e.regler_tags_modele("Événement", {"cadre:Histoire": "obligatoire"})
    histoire = _fiches(cx, e, classes=["cadre:Histoire"])
    evenements = _fiches(cx, e, types=["Événement"])  # sous-modèles compris
    assert evenements and evenements <= histoire
    faction = e.creer("Faction", "Faction classée Histoire", classements=["cadre:Histoire"])
    assert histoire | {faction} == _fiches(cx, e, classes=["cadre:Histoire"])
    assert not _fiches(cx, e, types=["Événement"], sauf_classes=["cadre:Histoire"])
    # l'historique du modèle le dit
    resume = str(ed.historique(cx, modeles._type_id(cx, "Événement"))[0]["resume"])
    assert "tag « cadre:Histoire » : obligatoire" in resume


def test_un_sous_modele_peut_assouplir_sa_regle_l_emporte(cx):
    # Kothor, 16/12 : rien n'est bloqué ; la règle du sous-modèle l'emporte sur celle de son parent
    e = ed.Edition(cx, "Kothor")
    e.regler_tags_modele("Événement", {"cadre:Histoire": "obligatoire"})
    e.regler_tags_modele("Événement ponctuel", {"cadre:Histoire": "interdit"})
    h = tags.tag_id(cx, "cadre:Histoire")
    assert tags.du_modele(cx, modeles._type_id(cx, "Événement ponctuel"))[h][0] == "interdit"
    assert tags.du_modele(cx, modeles._type_id(cx, "Événement"))[h][0] == "obligatoire"


def test_un_tag_interdit_par_le_modele(cx):
    e = ed.Edition(cx, "Kothor")
    f = e.creer("Faction", "Faction déjà Récit", classements=["cadre:Récit"])
    e.regler_tags_modele("Faction", {"cadre:Récit": "interdit"})
    with pytest.raises(ed.ErreurEdition, match="interdit par le modèle « Faction »"):
        e.creer("Faction", "Faction refusée", classements=["cadre:Récit"])
    assert [d["message"] for d in modeles.defauts_fiche(cx, f) if d["propriete"].startswith("tag:")] == [
        "Tag « cadre:Récit » interdit par le modèle « Faction »"]


def test_regles_entre_tags(cx):
    e = ed.Edition(cx, "Kothor")
    e.regler_tag("cadre:Histoire", {"cadre:Datation": "obligatoire", "cadre:Récit": "interdit"})
    regles = tags.regles_entre(cx)
    h, r = tags.tag_id(cx, "cadre:Histoire"), tags.tag_id(cx, "cadre:Récit")
    assert regles[r][h] == "interdit"  # « ne vont pas ensemble » : dans les deux sens
    # le modèle qui reçoit Histoire reçoit aussi Datation
    e.regler_tags_modele("Événement", {"cadre:Histoire": "obligatoire"})
    assert tags.tag_id(cx, "cadre:Datation") in tags.obligatoires(cx, modeles._type_id(cx, "Événement ponctuel"))
    assert _fiches(cx, e, types=["Événement"]) <= _fiches(cx, e, classes=["cadre:Datation"])
    # deux tags qui ne vont pas ensemble dans un même modèle : accepté, mais signalé
    e.regler_tags_modele("Événement ponctuel", {"cadre:Récit": "obligatoire"})
    assert any("ne va pas avec" in x for x in tags.ecarts_modele(cx, modeles._type_id(cx, "Événement ponctuel")))
    e.regler_tags_modele("Événement ponctuel", {"cadre:Récit": None})
    # un tag ne peut pas exiger et exclure le même
    with pytest.raises(ed.ErreurEdition, match="à la fois exiger et exclure"):
        e.regler_tag("cadre:Récit", {"cadre:Datation": "obligatoire", "cadre:Histoire": "obligatoire"})
    e.regler_tag("cadre:Histoire", {"cadre:Récit": "aucune"})
    assert r not in tags.regles_entre(cx) or h not in tags.regles_entre(cx)[r]


def test_une_regle_entre_tags_qui_rend_un_modele_incoherent_est_signalee(cx):
    e = ed.Edition(cx, "Kothor")
    e.regler_tags_modele("Événement", {"cadre:Histoire": "obligatoire", "cadre:Récit": "obligatoire"})
    e.regler_tag("cadre:Histoire", {"cadre:Récit": "interdit"})  # pas refusé (Kothor, 16/12)
    from omnipotent.edition import objets
    page = objets.tag(cx, tags.tag_id(cx, "cadre:Histoire"))
    assert [x["type"] for x in page["ecarts"]] == ["Événement"]  # le plus haut modèle seulement


def test_les_univers_ne_sont_pas_des_tags(cx):
    with pytest.raises(ed.ErreurEdition, match="univers ne sont pas des tags"):
        ed.Edition(cx, "Kothor").regler_tags_modele("Faction", {"univers:Univers réels": "obligatoire"})


def test_ranger_un_modele_garde_ses_tags(cx):
    e = ed.Edition(cx, "Kothor")
    e.regler_tags_modele("Événement", {"cadre:Histoire": "obligatoire"})
    e.deplacer_modele("Événement prolongé", None, famille="Entité")
    assert tags.du_modele(cx, modeles._type_id(cx, "Événement prolongé"))[tags.tag_id(cx, "cadre:Histoire")][0] \
        == "obligatoire"


def test_les_tags_passent_par_les_donnees(cx, tmp_path):
    e = ed.Edition(cx, "Kothor")
    e.regler_tags_modele("Événement", {"cadre:Histoire": "obligatoire"})
    e.regler_tag("cadre:Histoire", {"cadre:Datation": "obligatoire"})
    donnees.ecrire(cx, tmp_path)
    assert (tmp_path / "catalogues" / "tag_modele.jsonl").read_text(encoding="utf-8").strip()
    relu = donnees.lire(tmp_path)
    assert tags.obligatoires(relu, modeles._type_id(relu, "Événement")) == {
        tags.tag_id(relu, "cadre:Histoire"), tags.tag_id(relu, "cadre:Datation")}


def test_ligne_de_commande(tmp_path):
    base = tmp_path / "o.db"
    c = _preparer(ouvrir(base))
    _cadre(c)
    c.close()
    lancer = lambda *x: subprocess.run([sys.executable, "-m", "omnipotent", "--base", str(base), *x],
                                       capture_output=True, text=True, check=False)
    r = lancer("terme", "cadre", "Histoire", "--avec", "cadre:Datation=obligatoire")
    assert r.returncode == 0 and "obligatoire avec cadre:Datation" in r.stdout, r.stderr
    r = lancer("modele", "Événement", "--tag", "cadre:Histoire=obligatoire")
    assert r.returncode == 0, r.stderr
    assert "cadre:Histoire obligatoire" in r.stdout and "cadre:Datation obligatoire (exigé par un autre tag)" in r.stdout
    r = lancer("modele", "Événement ponctuel")
    assert "cadre:Histoire obligatoire (hérité de Événement)" in r.stdout
    r = lancer("modifier", "--classe", "cadre:Histoire", "--etat", "à relire")
    assert r.returncode == 0, r.stderr
