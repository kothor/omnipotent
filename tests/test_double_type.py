"""Double type (Kothor, 18/12) : une propriété « fiches » accepte aussi UNE valeur tapée (date, nombre ou texte) à la
place d'une fiche liée : Naissance, la date OU l'événement. La valeur compte dans le nombre de la propriété."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import modeles
from omnipotent.base import ouvrir
from omnipotent.edition import lecture, proprietes
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    ed.Edition(c, "Claude").creer_tags_de_modeles()
    return c


def _ligne(cx, modele, libelle):
    return next(x for x in modeles.modele(cx, modele)["liens"] if x["libelle"] == libelle)


def _personnage(cx):
    return cx.execute("SELECT o.id FROM objet o JOIN type t ON t.objet_id = o.type_id WHERE t.code = 'Personnage' "
                      "AND o.supprime_le IS NULL LIMIT 1").fetchone()[0]


def _evenement(cx):
    return cx.execute("SELECT o.id FROM objet o JOIN type t ON t.objet_id = o.type_id "
                      "WHERE t.code = 'Événement ponctuel' LIMIT 1").fetchone()[0]


def _bapteme(cx, nombre="1"):
    ed.Edition(cx, "Kothor").enregistrer_modele("Personnage", proprietes=[
        {"nom": "Baptême", "type": "fiches ou date", "tags": ["modele:Événement"], "nombre": nombre}])
    return _ligne(cx, "Personnage", "Baptême")


def test_fiches_ou_date_une_seule_ligne(cx):
    ligne = _bapteme(cx)
    assert (ligne["nature"], ligne["ou_valeur"], ligne["ou_valeur_propre"], ligne["maximum"]) == ("lien", "date", True, 1)
    # la date n'est pas une propriété à part (ni ligne, ni règle « obligatoire » à elle)
    assert not [x for x in modeles.modele(cx, "Personnage")["liens"] if x["nature"] == "champ" and x["code"] == "Baptême"]
    assert tuple(cx.execute("SELECT nature, lien_id IS NOT NULL FROM champ WHERE code = 'Baptême'").fetchone()) == ("date", 1)


def test_la_date_remplit_la_propriete_et_compte_dans_le_nombre(cx):
    _bapteme(cx)
    e, p = ed.Edition(cx, "Kothor"), _personnage(cx)
    assert [d["libelle"] for d in modeles.defauts_fiche(cx, p)] == ["Baptême"]  # exactement 1 : il manque
    e.modifier(p, champs={"Baptême": "1900-03-04"})
    assert modeles.defauts_fiche(cx, p) == []  # la date suffit
    assert _ligne(cx, "Personnage", "Baptême")["fiches"] == 1
    with pytest.raises(ed.ErreurEdition, match="au plus 1"):  # une date OU une fiche, pas les deux
        e.lier(p, _ligne(cx, "Personnage", "Baptême")["code"], _evenement(cx))


def test_une_fiche_liee_empeche_la_date(cx):
    ligne = _bapteme(cx, "0-1")
    e, p = ed.Edition(cx, "Kothor"), _personnage(cx)
    e.lier(p, ligne["code"], _evenement(cx))
    with pytest.raises(ed.ErreurEdition, match="au plus 1"):
        e.modifier(p, champs={"Baptême": "1900"})


def test_ajouter_et_enlever_la_valeur_d_une_propriete_existante(cx):
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Personnage", proprietes=[{"nom": "Baptême", "type": "fiches", "nombre": "0-1"}])
    cle = _ligne(cx, "Personnage", "Baptême")["lien"]
    e.enregistrer_modele("Personnage", valeurs={cle: "nombre"})
    assert _ligne(cx, "Personnage", "Baptême")["ou_valeur"] == "nombre"
    p = _personnage(cx)
    e.modifier(p, champs={"Baptême": "3"})
    with pytest.raises(ed.ErreurEdition, match="1 fiche a une valeur"):
        e.enregistrer_modele("Personnage", valeurs={cle: None})
    cx.execute("DELETE FROM valeur WHERE champ_id IN (SELECT id FROM champ WHERE code = 'Baptême')")
    e.enregistrer_modele("Personnage", valeurs={cle: None})
    assert _ligne(cx, "Personnage", "Baptême")["ou_valeur"] is None
    with pytest.raises(ed.ErreurEdition, match="double type inconnu"):
        e.enregistrer_modele("Personnage", valeurs={cle: "booléen"})


def test_ne_plus_declarer_le_lien_emporte_sa_valeur(cx):
    cle = _bapteme(cx, "0-1")["lien"]
    ed.Edition(cx, "Kothor").enregistrer_modele("Personnage", regles={cle: None})
    assert cx.execute("SELECT count(*) FROM champ WHERE code = 'Baptême'").fetchone()[0] == 0


def test_la_fiche_voit_la_valeur_dans_la_ligne_du_lien(cx):
    _bapteme(cx)
    e, p = ed.Edition(cx, "Kothor"), _personnage(cx)
    e.modifier(p, champs={"Baptême": "1900-03-04"})
    lignes = proprietes.de_la_fiche(cx, p, lecture.fiche(cx, p))
    b = next(x for x in lignes if x["libelle"] == "Baptême")
    assert (b["type"], b["ou_valeur"]["type"], b["ou_valeur"]["code"], b["manque"]) == ("fiches", "date", "Baptême", False)
    assert b["ou_valeur"]["valeur"]
    assert not [x for x in lignes if x["nature"] == "champ" and x["code"] == "Baptême"]


def test_ecrans():
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert '<option value={"fiches ou " + v}>fiches ou {TYPES_VALEUR[v]}</option>' in page
    assert 'class="plus-valeur"' in page and "retirerValeur(p)" in page  # ajouter / enlever sur la ligne
    fiche = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert "{#snippet champSaisi(code, nature, obligatoire)}" in fiche
    assert "{@render champSaisi(p.ou_valeur.code, p.ou_valeur.type, false)}" in fiche  # date OU « + une fiche »
    css = (SRC / "style.css").read_text(encoding="utf-8")
    assert ".ligne-propriete:hover .type-fiches select.plus-valeur" in css  # « + ou… » au survol seulement


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_attente_et_envoi_du_double_type():
    debut = f"const m = await import({json.dumps((SRC / 'modeles.js').as_uri())});"
    script = """
      const p = {lien: "Personnages:Naissance", ou_valeur: null, ou_valeur_enregistree: null};
      let att = m.noterValeur(m.attenteVide(), p, "date");
      const r = [m.corpsEnregistrement(att).valeurs, m.nombreEnAttente(att)];
      r.push(m.noterValeur(att, p, null).valeurs);
      const vue = m.appliquerAttente({liens: [{lien: "Personnages:Naissance", nature: "lien"}], encart: {lignes: []}}, att);
      r.push(vue.liens[0].ou_valeur, vue.liens[0].enAttente);
      r.push(m.estFiches("fiches ou date"), m.estFiches("date"));
      console.log(JSON.stringify(r));"""
    sortie = subprocess.run(["node", "--input-type=module", "-e", debut + script], capture_output=True, text=True,
                            check=True)
    assert json.loads(sortie.stdout) == [{"Personnages:Naissance": "date"}, 1, {}, "date", True, True, False]


def test_colonne_du_tableau_pas_du_meme_nom_que_le_lien(cx):
    """Kothor, 18/12 : jamais deux colonnes du même nom dans un tableau."""
    from omnipotent import vues
    _bapteme(cx)
    libelles = [c["libelle"] for c in vues.colonnes_disponibles(cx, "Personnage")]
    assert "Baptême (date tapée)" in libelles and libelles.count("Baptême") <= 1


def test_une_valeur_accepte_aussi_une_fiche():
    """Kothor, 20/12 : dans l'autre sens, une propriété date (texte, nombre) déclarée sur le modèle accepte aussi une
    fiche : elle devient « fiches ou date », même nom, même nombre ; les valeurs restent."""
    from pathlib import Path

    from omnipotent import edition as ed
    from omnipotent import modeles
    from omnipotent.base import ouvrir
    from omnipotent.notion.export import Export
    from omnipotent.notion.importer import importer
    c = ouvrir(":memory:")
    importer(c, Export(Path(__file__).parent / "echantillon"))
    e = ed.Edition(c, "Kothor")
    e.creer_tags_de_modeles()
    e.enregistrer_modele("Faction", proprietes=[{"nom": "Fondation", "type": "date", "nombre": "0-1"}])
    with pytest.raises(ed.ErreurEdition, match="choisir le modèle"):
        e.enregistrer_modele("Faction", fiches={"champ:Fondation": []})
    e.enregistrer_modele("Faction", fiches={"champ:Fondation": ["modele:Événement"]})
    ligne = next(x for x in modeles.modele(c, "Faction")["liens"] if x["lien"] == "Fondation")
    assert (ligne["nature"], ligne["ou_valeur"], ligne["regle"], ligne["maximum"]) == ("lien", "date", "facultatif", 1)
    assert not [x for x in modeles.modele(c, "Faction")["liens"] if x["lien"] == "champ:Fondation"]
    with pytest.raises(ed.ErreurEdition, match="déjà des fiches|pas déclarée"):
        e.enregistrer_modele("Faction", fiches={"champ:Fondation": ["modele:Événement"]})
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "ouFichesPossible(p)" in modele and "noterFiches(attente, p, [...choisis, x.cle])" in modele


def test_remplacer_la_fiche_liee_par_une_date_en_un_enregistrement(cx):
    """Kothor, 20/12 : sur la fiche, retirer l'événement lié puis taper une date à la place, puis « Enregistrer » :
    le lien retiré passe d'abord, la date n'est plus refusée (« au plus 1 »)."""
    ligne = _bapteme(cx, "0-1")
    e, p, ev = ed.Edition(cx, "Kothor"), _personnage(cx), _evenement(cx)
    e.lier(p, ligne["code"], ev)
    e.enregistrer(p, {"champs": {"Baptême": "1900-03-04"}}, delier=[{"relation": ligne["code"], "cible": ev}])
    assert cx.execute("SELECT count(*) FROM valeur v JOIN champ c ON c.id = v.champ_id "
                      "WHERE c.code = 'Baptême' AND v.objet_id = ?", (p,)).fetchone()[0] == 1
    assert not cx.execute("SELECT 1 FROM relation r JOIN type_relation t ON t.id = r.type_relation_id "
                          "WHERE t.libelle = 'Baptême' AND r.source_id = ?", (p,)).fetchone()
    assert _ligne(cx, "Personnage", "Baptême")["fiches"] == 1


def test_retirer_la_valeur_refuse_des_le_clic(cx):
    """Kothor, 20/12 : « des fiches ont une valeur pour Naissance » doit apparaître au clic sur le × de « ou date »,
    pas après « Enregistrer » : le modèle dit combien de fiches ont une valeur, l'écran refuse dans la barre."""
    ligne = _bapteme(cx, "0-1")
    assert ligne["ou_valeur_fiches"] == 0
    ed.Edition(cx, "Kothor").modifier(_personnage(cx), champs={"Baptême": "1900"})
    assert _ligne(cx, "Personnage", "Baptême")["ou_valeur_fiches"] == 1
    page = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "if (p.ou_valeur_fiches > 0) {" in page and "refusClic || " in page and "⚠ {refusBarre}" in page
