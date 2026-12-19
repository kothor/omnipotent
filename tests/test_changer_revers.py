"""Changer le nom sur l'autre fiche d'une propriété « fiches » déjà déclarée (Kothor, 18/12), depuis la colonne
Origine : un autre nom (lien double), le même (lien symétrique), aucun (lien simple : le retour n'est plus déclaré en
face, les liens des fiches restent). Retirer un côté d'un lien double laisse l'autre en lien simple."""

import pytest

from omnipotent import cibles, modeles
from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer
from tests.test_lien_double import ICI


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    ed.Edition(c, "Claude").creer_tags_de_modeles()
    return c


def _type(cx, code):
    return cx.execute("SELECT libelle, libelle_inverse, symetrique FROM type_relation WHERE code = ?",
                      (code,)).fetchone()


def _propre(cx, modele, cle):
    return next((x["propre"] for x in modeles.modele(cx, modele)["liens"] if x["lien"] == cle), None)


def _habitants(e):
    e.enregistrer_modele("Lieu", proprietes=[{"nom": "Habitants", "type": "fiches", "tags": ["modele:Personnage"],
                                             "revers": "Lieu de vie"}])


def test_renommer_l_autre_cote(cx):
    e = ed.Edition(cx, "Kothor")
    _habitants(e)
    e.enregistrer_modele("Lieu", revers={"Habitants": "Résidence"})
    assert tuple(_type(cx, "Habitants")) == ("Habitants", "Résidence", 0)
    assert _propre(cx, "Personnage", "~Habitants") == "facultatif"
    assert cibles.doubles(cx, "type:Personnage", ["~Habitants"])["~Habitants"]["modeles"] == ["Lieu"]
    # depuis l'autre côté aussi
    e.enregistrer_modele("Personnage", revers={"~Habitants": "Résidents"})
    assert tuple(_type(cx, "Habitants")) == ("Résidents", "Résidence", 0)


def test_vider_le_nom_donne_un_lien_simple(cx):
    e = ed.Edition(cx, "Kothor")
    _habitants(e)
    e.enregistrer_modele("Lieu", revers={"Habitants": ""})
    assert tuple(_type(cx, "Habitants")) == ("Habitants", None, 0)
    assert _propre(cx, "Personnage", "~Habitants") is None
    assert _propre(cx, "Lieu", "Habitants") == "facultatif"
    assert not cibles.doubles(cx, "type:Lieu", ["Habitants"])


def test_redonner_un_nom_a_un_lien_simple(cx):
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Lieu", proprietes=[{"nom": "Habitants", "type": "fiches", "tags": ["modele:Personnage"]}])
    e.enregistrer_modele("Lieu", revers={"Habitants": "Lieu de vie"})
    assert _type(cx, "Habitants")[1] == "Lieu de vie"
    assert _propre(cx, "Personnage", "~Habitants") == "facultatif"


def test_rendre_symetrique_puis_double(cx):
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Faction", proprietes=[{"nom": "Partenaires", "type": "fiches", "tags": ["modele:Faction"],
                                                "revers": "Partenaire de"}])
    e.enregistrer_modele("Faction", revers={"Partenaires": "partenaires"})
    assert tuple(_type(cx, "Partenaires")) == ("Partenaires", None, 1)
    assert _propre(cx, "Faction", "~Partenaires") is None  # un seul sens
    e.enregistrer_modele("Faction", revers={"Partenaires": "Partenaire de"})
    assert tuple(_type(cx, "Partenaires")) == ("Partenaires", "Partenaire de", 0)
    assert _propre(cx, "Faction", "~Partenaires") == "facultatif"


def test_refus_symetrique_si_des_fiches_se_lient_dans_les_deux_sens(cx):
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Faction", proprietes=[{"nom": "Partenaires", "type": "fiches", "tags": ["modele:Faction"],
                                                "revers": "Partenaire de"}])
    a, b = [i for (i,) in cx.execute("SELECT id FROM objet WHERE type_id = 'type:Faction' LIMIT 2")]
    e.lier(a, "Partenaires", b)
    e.lier(b, "Partenaires", a)
    with pytest.raises(ed.ErreurEdition, match="dans les deux sens .* ↔"):
        e.enregistrer_modele("Faction", revers={"Partenaires": "Partenaires"})
    with pytest.raises(ed.ErreurEdition, match="dans les deux sens"):  # depuis l'autre côté aussi
        e.enregistrer_modele("Faction", revers={"~Partenaires": "Partenaire de"})
    assert tuple(_type(cx, "Partenaires")) == ("Partenaires", "Partenaire de", 0)


def test_refus_si_le_nom_est_pris_en_face_et_verification_sans_ecriture(cx):
    e = ed.Edition(cx, "Kothor")
    _habitants(e)
    e.enregistrer_modele("Lieu", proprietes=[{"nom": "Visiteurs", "type": "fiches", "tags": ["modele:Personnage"],
                                             "revers": "Lieux visités"}])
    avant = cx.total_changes
    assert "« Personnage »" in e.refus_changer_revers("Lieu", "Habitants", "Lieux visités")
    assert e.refus_changer_revers("Lieu", "Habitants", "Lieu de vie") == ""  # inchangé
    assert e.refus_changer_revers("Lieu", "Habitants", "Résidence") == ""
    assert e.refus_changer_revers("Lieu", "Habitants", "") == ""
    assert cx.total_changes == avant
    with pytest.raises(ed.ErreurEdition, match="déjà une propriété « Lieux visités »"):
        e.enregistrer_modele("Lieu", revers={"Habitants": "Lieux visités"})


def test_retirer_un_cote_laisse_l_autre_en_lien_simple(cx):
    e = ed.Edition(cx, "Kothor")
    _habitants(e)
    e.enregistrer_modele("Personnage", regles={"~Habitants": None})
    assert _propre(cx, "Personnage", "~Habitants") is None
    assert _propre(cx, "Lieu", "Habitants") == "facultatif"
    assert cibles.doubles(cx, "type:Lieu", ["Habitants"])["Habitants"]["modeles"] == []


def test_ecran_nom_sur_l_autre_fiche_dans_origine():
    import shutil
    import subprocess

    from tests.test_lien_double import SRC
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert 'class="revers-ligne"' in modele and "noterRevers(attente, p, e.currentTarget.value)" in modele
    assert "api.refusRevers(type, { cle, revers: changes[cle] })" in modele and "|| !!refusLigne}" in modele
    if not shutil.which("node"):
        return
    sortie = subprocess.run(["node", "--input-type=module", "-e", """
      import { noterRevers, corpsEnregistrement, resumeAttente, attenteVide, reversActuel, origineListe } from "./modeles.js";
      const p = { lien: "Dirigeants", libelle: "Dirigeants", nature: "lien", sens: "sortant", regle: "facultatif",
                  propre: "facultatif", double: { nom: "Dirige", modeles: ["Personnage"], symetrique: false } };
      console.log(reversActuel(p));
      let a = noterRevers(attenteVide(), p, " dirige ");
      console.log(JSON.stringify(a.revers));
      a = noterRevers(a, p, "");
      console.log(JSON.stringify(corpsEnregistrement(a).revers), resumeAttente(a).join());
      // un côté resté seul (l'autre retiré) : lien simple, plus « revers de »
      const e = { ...p, sens: "entrant", double: { nom: "Dirige", modeles: [], symetrique: false } };
      console.log(origineListe(e, { type: "Faction", ascendance: ["Faction"] }));
    """], cwd=SRC, capture_output=True, text=True, check=True).stdout.strip().splitlines()
    assert sortie == ["Dirige", "{}", '{"Dirigeants":""} 1 nom sur l\'autre fiche', "déclarée ici"]


def test_l_autre_cote_suit_les_modeles_vises(cx):
    """Cas limite (Kothor, 18/12) : changer les modèles visés d'un lien double déplace l'autre côté (retiré des
    modèles qui ne sont plus visés, déclaré sur les nouveaux) ; vers un parent, le nom de ce lien ne se gêne pas."""
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Lieu", proprietes=[{"nom": "Habitants", "type": "fiches", "revers": "Lieu de vie",
                                             "tags": ["modele:Personnage", "modele:Faction"]}])
    e.enregistrer_modele("Lieu", cibles={"Habitants": ["modele:Personnage"]})
    assert _propre(cx, "Faction", "~Habitants") is None
    e.enregistrer_modele("Lieu", cibles={"Habitants": ["modele:Personnage", "modele:Faction"]})
    assert _propre(cx, "Faction", "~Habitants") == "facultatif"
    # vers son propre modèle, puis vers son parent : le retour monte sur le parent sans refus de nom
    e.enregistrer_modele("Région", proprietes=[{"nom": "Filles", "type": "fiches", "tags": ["modele:Région"],
                                               "revers": "Mère"}])
    e.enregistrer_modele("Région", cibles={"Filles": ["modele:Lieu"]})
    assert _propre(cx, "Lieu", "~Filles") == "facultatif"
    e.enregistrer_modele("Région", cibles={"Filles": ["modele:Région"]})
    assert _propre(cx, "Lieu", "~Filles") is None and _propre(cx, "Région", "~Filles") == "facultatif"
    # symétrique : un modèle de plus le reçoit aussi
    e.enregistrer_modele("Faction", proprietes=[{"nom": "Alliés", "type": "fiches", "tags": ["modele:Faction"],
                                                "revers": "Alliés"}])
    e.enregistrer_modele("Faction", cibles={"Alliés": ["modele:Faction", "modele:Personnage"]})
    assert _propre(cx, "Personnage", "Alliés") == "facultatif"


def test_nom_d_un_autre_lien_refuse_des_la_frappe(cx):
    """Deux liens de la base n'ont pas le même nom (comme à leur création) : dit dès la frappe, et au changement."""
    e = ed.Edition(cx, "Kothor")
    pris = cx.execute("SELECT libelle FROM type_relation LIMIT 1").fetchone()[0]
    assert "nomme déjà un autre lien" in e.refus_revers("Lieu", "Habitants", ["modele:Personnage"], pris)
    _habitants(e)
    assert "nomme déjà un autre lien" in e.refus_changer_revers("Lieu", "Habitants", pris)


def test_l_historique_du_modele_d_en_face_le_dit(cx):
    """Un changement fait depuis l'autre modèle s'écrit aussi dans l'historique du modèle d'en face."""
    e = ed.Edition(cx, "Kothor")
    _habitants(e)
    n = lambda: cx.execute("SELECT count(*) FROM historique WHERE ligne_id = 'type:Personnage'").fetchone()[0]
    avant = n()
    e.enregistrer_modele("Lieu", revers={"Habitants": ""})
    assert n() == avant + 1
    e.enregistrer_modele("Lieu", revers={"Habitants": "Lieu de vie"})
    e.enregistrer_modele("Lieu", cibles={"Habitants": ["modele:Faction"]})
    assert n() == avant + 3


def test_renommer_une_propriete_declaree_ici(cx):
    """Kothor, 19/12 : renommer une propriété d'un clic sur son nom ; refus si le nom est pris sur le modèle, si c'est
    le nom sur l'autre fiche, ou si elle est déclarée ailleurs ; la vérification n'écrit rien."""
    e = ed.Edition(cx, "Kothor")
    _habitants(e)
    avant = cx.total_changes
    assert e.refus_renommer("Lieu", "Habitants", "Résidents") == ""
    assert "nom sur l'autre fiche" in e.refus_renommer("Lieu", "Habitants", "Lieu de vie")
    assert "déclarée sur ce modèle" in e.refus_renommer("Personnage", "Habitants", "X")
    assert cx.total_changes == avant
    e.enregistrer_modele("Lieu", noms={"Habitants": "Résidents"})
    assert tuple(_type(cx, "Habitants"))[:2] == ("Résidents", "Lieu de vie")
    e.enregistrer_modele("Personnage", noms={"~Habitants": "Lieu de résidence"})
    assert tuple(_type(cx, "Habitants"))[:2] == ("Résidents", "Lieu de résidence")
    e.enregistrer_modele("Lieu", proprietes=[{"nom": "Surface", "type": "nombre"}])
    with pytest.raises(ed.ErreurEdition, match="déjà une propriété"):
        e.enregistrer_modele("Lieu", noms={"champ:Surface": "Résidents"})
    e.enregistrer_modele("Lieu", noms={"champ:Surface": "Superficie"})
    assert cx.execute("SELECT libelle FROM champ WHERE code = 'Surface'").fetchone()[0] == "Superficie"


def test_ecran_renommer_et_origine_sans_nom_en_double():
    import shutil
    import subprocess

    from tests.test_lien_double import SRC
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert 'class="renommer-propriete"' in modele and "noterNom(attente, p, e.currentTarget.value)" in modele
    assert "renommer: true" in modele
    if not shutil.which("node"):
        return
    sortie = subprocess.run(["node", "--input-type=module", "-e", """
      import { origineListe, noterNom, attenteVide, corpsEnregistrement } from "./modeles.js";
      const p = { lien: "Dirigeants", libelle: "Dirigeants", nature: "lien", sens: "sortant", regle: "facultatif",
                  propre: "facultatif", double: { nom: "Dirige", modeles: ["Personnage"], symetrique: false } };
      console.log(origineListe(p, { type: "Faction", ascendance: ["Faction"] }, (x) => x, true));
      console.log(JSON.stringify(corpsEnregistrement(noterNom(attenteVide(), p, "Chefs")).noms));
      console.log(JSON.stringify(noterNom(attenteVide(), p, " Dirigeants ").noms));
    """], cwd=SRC, capture_output=True, text=True, check=True).stdout.strip().splitlines()
    assert sortie == ["déclarée ici · lien double sur Personnage", '{"Dirigeants":"Chefs"}', "{}"]


def test_sorte_du_lien_dite_pendant_la_frappe():
    """Kothor, 19/12 : en tapant le nom sur l'autre fiche, l'écran dit déjà ce que ce sera."""
    import shutil
    import subprocess

    from tests.test_lien_double import SRC
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "sorteLien(nouvelle.nom, nouvelle.revers)" in modele and "sorteLien(p.libelle, p.revers_attente)" in modele
    if not shutil.which("node"):
        return
    sortie = subprocess.run(["node", "--input-type=module", "-e", """
      import { sorteLien } from "./modeles.js";
      console.log([sorteLien("Alliés", ""), sorteLien("Alliés", " alliés "), sorteLien("Alliés", "Allié de")].join("|"));
    """], cwd=SRC, capture_output=True, text=True, check=True).stdout.strip()
    assert sortie == "→ lien simple|→ lien symétrique|→ lien double"


def test_lien_double_vers_son_propre_modele_garde_son_nom_d_en_face(cx):
    """Kothor, 19/12 : Alliés (symétrique) passé en double « Allié de » vers Faction : après « Enregistrer », le nom
    d'en face reste visible (avant : champ vidé, l'autre côté étant sur le même modèle)."""
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Faction", proprietes=[{"nom": "Alliés", "type": "fiches", "tags": ["modele:Faction"],
                                                "revers": "Alliés"}])
    e.enregistrer_modele("Faction", revers={"Alliés": "Allié de"})
    d = cibles.doubles(cx, "type:Faction", ["Alliés", "~Alliés"])
    assert d["Alliés"]["nom"] == "Allié de" and d["Alliés"]["modeles"] == ["Faction"]
    assert d["~Alliés"]["nom"] == "Alliés" and d["~Alliés"]["modeles"] == ["Faction"]


def test_rendre_symetrique_depuis_le_cote_retour(cx):
    """Kothor, 19/12 : peu importe quel côté a été déclaré en premier : depuis « Allié » (le retour de « Alliés »),
    taper « Allié » le rend symétrique, sous ce nom, avec le nombre de cette ligne."""
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Faction", proprietes=[{"nom": "Alliés", "type": "fiches", "tags": ["modele:Faction"],
                                                "revers": "Allié"}])
    e.enregistrer_modele("Faction", limites={"~Alliés": 1})
    assert e.refus_changer_revers("Faction", "~Alliés", "Allié") == ""
    e.enregistrer_modele("Faction", revers={"~Alliés": "Allié"})
    assert tuple(_type(cx, "Alliés")) == ("Allié", None, 1)
    assert _propre(cx, "Faction", "Alliés") == "facultatif" and _propre(cx, "Faction", "~Alliés") is None
    ligne = next(x for x in modeles.modele(cx, "Faction")["liens"] if x["lien"] == "Alliés")
    assert ligne["maximum"] == 1
    # vers un autre modèle : le côté d'où on le fait reste, l'autre côté reçoit le même lien symétrique
    _habitants(e)
    e.enregistrer_modele("Lieu", limites={"Habitants": 1})
    e.enregistrer_modele("Personnage", revers={"~Habitants": "Lieu de vie"})
    assert next(x for x in modeles.modele(cx, "Lieu")["liens"] if x["lien"] == "Habitants")["maximum"] == 1
    assert tuple(_type(cx, "Habitants")) == ("Lieu de vie", None, 1)
    assert _propre(cx, "Personnage", "Habitants") == "facultatif" and _propre(cx, "Lieu", "Habitants") == "facultatif"
