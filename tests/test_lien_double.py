"""Lien double (Kothor, 18/12) : à la création d'une propriété « fiches », un nom facultatif sur l'autre fiche ; le
revers devient alors une propriété des modèles d'en face. Et une fiche montre toujours toutes les fiches qui pointent
vers elle (« Pointent ici »), liens doubles compris."""

import shutil
import subprocess
from pathlib import Path

import pytest

from omnipotent import edition as ed
from omnipotent import modeles
from omnipotent.base import ouvrir
from omnipotent.notion.export import Export
from omnipotent.notion.importer import importer

ICI = Path(__file__).parent
SRC = ICI.parent / "interface" / "src"
# deux factions liées dans les deux sens (la seconde pointe aussi vers la première)
FEDERATION, UNION = "764a71e4-5528-5697-abd4-e0a27093ab97", "094de110-d045-5033-97a7-4d719e7d19a7"


@pytest.fixture
def cx():
    c = ouvrir(":memory:")
    importer(c, Export(ICI / "echantillon"))
    ed.Edition(c, "Claude").creer_tags_de_modeles()
    return c


def _ligne(cx, modele, cle):
    return next(x for x in modeles.modele(cx, modele)["liens"] if x["lien"] == cle)


def test_le_revers_devient_une_propriete_des_modeles_d_en_face(cx):
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Lieu", proprietes=[{"nom": "Habitants", "type": "fiches", "tags": ["modele:Personnage"],
                                             "revers": "Lieu de vie"}])
    assert cx.execute("SELECT libelle_inverse FROM type_relation WHERE code = 'Habitants'").fetchone()[0] == "Lieu de vie"
    revers = _ligne(cx, "Personnage", "~Habitants")
    assert (revers["libelle"], revers["regle"], revers["propre"]) == ("Lieu de vie", "facultatif", "facultatif")
    assert _ligne(cx, "Lieu", "Habitants")["propre"] == "facultatif"
    from omnipotent import cibles
    assert cibles.lignes(cx, "type:Personnage")["~Habitants"]["tags"][0]["libelle"] == "Lieu"  # fiches · tag Lieu


def test_sans_nom_lien_simple(cx):
    ed.Edition(cx, "Kothor").enregistrer_modele(
        "Lieu", proprietes=[{"nom": "Habitants", "type": "fiches", "tags": ["modele:Personnage"]}])
    assert cx.execute("SELECT libelle_inverse FROM type_relation WHERE code = 'Habitants'").fetchone()[0] is None
    assert _ligne(cx, "Personnage", "~Habitants")["propre"] is None  # pas déclaré en face


def test_refus_du_nom_sur_l_autre_fiche(cx):
    e = ed.Edition(cx, "Kothor")
    nouvelle = {"nom": "Habitants", "type": "fiches", "revers": "Lieu de vie"}
    with pytest.raises(ed.ErreurEdition, match="choisir le tag"):
        e.enregistrer_modele("Lieu", proprietes=[nouvelle])
    e.enregistrer_modele("Lieu", proprietes=[{**nouvelle, "tags": ["modele:Personnage"]}])
    with pytest.raises(ed.ErreurEdition, match="« Personnage » .* déjà une propriété « Lieu de vie »"):
        e.enregistrer_modele("Lieu", proprietes=[{"nom": "Visiteurs", "type": "fiches", "tags": ["modele:Personnage"],
                                                 "revers": "Lieu de vie"}])
    assert not cx.execute("SELECT 1 FROM type_relation WHERE code = 'Visiteurs'").fetchone()  # rien d'écrit


def test_meme_nom_des_deux_cotes_lien_symetrique(cx):
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Faction", proprietes=[{"nom": "Alliés", "type": "fiches", "tags": ["modele:Faction"],
                                                "revers": "alliés"}])
    sym, inverse = cx.execute("SELECT symetrique, libelle_inverse FROM type_relation WHERE code = 'Alliés'").fetchone()
    assert (sym, inverse) == (1, None)
    lignes = [x["lien"] for x in modeles.modele(cx, "Faction")["liens"] if x["code"] == "Alliés"]
    assert lignes == ["Alliés"]  # une seule ligne : pas de « ~Alliés »
    assert _ligne(cx, "Faction", "Alliés")["propre"] == "facultatif"
    e.enregistrer_modele("Lieu", proprietes=[{"nom": "Voisins", "type": "fiches", "tags": ["modele:Personnage"],
                                             "revers": "Voisins"}])  # vers un autre modèle : déclaré en face aussi
    assert _ligne(cx, "Personnage", "Voisins")["propre"] == "facultatif"


def test_pointent_ici_toutes_les_fiches(cx):
    f = ed.fiche(cx, UNION)
    noms = {o["id"] for g in f["pointent_ici"] for o in g["objets"]}
    assert FEDERATION in noms  # même si l'Union pointe aussi vers elle (avant : cachée des liens entrants)
    total = sum(g["total"] for g in f["pointent_ici"])
    assert total == cx.execute("SELECT count(*) FROM relation r JOIN objet s ON s.id = r.source_id "
                               "WHERE r.cible_id = ? AND s.supprime_le IS NULL", (UNION,)).fetchone()[0]


def test_ecrans():
    fiche = (SRC / "Fiche.svelte").read_text(encoding="utf-8")
    assert "<h2>Pointent ici</h2>" in fiche and "f.pointent_ici" in fiche
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "Nom sur l'autre fiche" in modele and "nouvelle.revers" in modele


@pytest.mark.skipif(not shutil.which("node"), reason="node absent")
def test_noter_le_revers_et_sa_couleur():
    script = """
      import { noterNouvelle, couleur, origineListe } from "./modeles.js";
      const vide = { proprietes: [] };
      const ok = noterNouvelle(vide, [], "Habitants", "fiches", "0+", ["terme:modele:Personnage"], " Lieu de  vie ");
      console.log(JSON.stringify(ok.attente.proprietes[0].revers));
      console.log(noterNouvelle(vide, [], "Habitants", "fiches", "0+", [], "Lieu de vie").erreur);
      console.log(JSON.stringify(noterNouvelle(vide, [], "Alliés", "fiches", "0+", ["t"], "Alliés").attente.proprietes[0].revers));
      const p = { nature: "lien", sens: "entrant", propre: "facultatif", regle: "facultatif", libelle: "Lieu de vie" };
      console.log(couleur(p, false).classe, "|", origineListe(p, { ascendance: ["Personnage"] }));
    """
    sortie = subprocess.run(["node", "--input-type=module", "-e", script], cwd=SRC, capture_output=True, text=True,
                            check=True).stdout.splitlines()
    assert sortie[0] == '"Lieu de vie"'
    assert "tag" in sortie[1] and sortie[2] == '"Alliés"'  # même nom : lien symétrique, accepté
    # le retour d'un lien double est déclaré sur son modèle : vert, comme le reste (Kothor, 18/12)
    assert sortie[3] == "propre | déclarée ici"


def test_refus_du_revers_dit_pendant_la_frappe(cx):
    """Kothor, 18/12 : le nom sur l'autre fiche déjà pris en face est refusé dès la frappe, sans « Enregistrer » ; la
    vérification n'écrit rien."""
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Lieu", proprietes=[{"nom": "Habitants", "type": "fiches", "tags": ["modele:Personnage"],
                                             "revers": "Lieu de vie"}])
    avant = cx.total_changes
    refus = e.refus_revers("Lieu", "Visiteurs", ["modele:Personnage"], "Lieu de vie")
    assert "« Personnage »" in refus and "« Lieu de vie »" in refus
    assert e.refus_revers("Lieu", "Visiteurs", ["modele:Personnage"], "Visité") == ""
    assert "choisir le tag" in e.refus_revers("Lieu", "Visiteurs", [], "Visité")
    assert e.refus_revers("Lieu", "Visiteurs", [], "") == ""
    assert cx.total_changes == avant


def test_enregistrer_ecrit_la_propriete_du_formulaire():
    """Kothor, 18/12 : plus de bouton « Ajouter » puis « Enregistrer » : la propriété en cours compte dans
    « Enregistrer », qui l'écrit avec le reste ; le refus du revers est demandé au serveur pendant la frappe."""
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert ">Ajouter</button>" not in modele and 'type="submit"' not in modele
    assert "nombreEnAttente(attente) + (remplie ? 1 : 0)" in modele
    assert "if (remplie && !creerPropriete()) return;" in modele
    assert "api.refusRevers(type, corps)" in modele
    api = (SRC / "api.js").read_text(encoding="utf-8")
    assert "/refus-revers" in api


def test_ligne_en_cours_en_grise_en_tete():
    """Kothor, 18/12 : la propriété en cours d'ajout est une ligne grisée en tête du tableau, qu'on remplit sur place
    (nom, type, tags, nombre, nom sur l'autre fiche) ; plus de champs au-dessus ; « Enregistrer » l'écrit."""
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    ligne = modele.index('class="ligne-propriete liste brouillon-propriete"')
    assert ligne < modele.index("{#each lignes as p, i (p.lien)}")
    for champ in ('class="nom-nouvelle" bind:value={nouvelle.nom}', 'class="revers-nouvelle" bind:value={nouvelle.revers}',
                  "bind:value={nouvelle.nombre}", "changerType(e.currentTarget.value)"):
        assert modele.index(champ) > ligne
    assert "nouvelle-propriete" not in modele  # plus de formulaire au-dessus du tableau
    css = (SRC / "style.css").read_text(encoding="utf-8")
    assert ".ligne-propriete.brouillon-propriete { background:" in css


def test_une_propriete_fiches_vise_des_modeles(cx):
    """Kothor, 18/12 : comme Notion, une propriété « fiches » vise des modèles (un ou plusieurs, sous-modèles
    compris) : un tag qui n'est pas celui d'un modèle est refusé ; le choix à l'écran ne propose que des modèles."""
    e = ed.Edition(cx, "Kothor")
    autre = cx.execute("SELECT id FROM terme WHERE modele_id IS NULL AND axe_id != 'axe:univers' LIMIT 1").fetchone()[0]
    with pytest.raises(ed.ErreurEdition, match="n'est pas un modèle"):
        e.enregistrer_modele("Lieu", proprietes=[{"nom": "Habitants", "type": "fiches", "tags": [autre]}])
    e.enregistrer_modele("Lieu", proprietes=[{"nom": "Habitants", "type": "fiches",
                                             "tags": ["modele:Personnage", "modele:Faction"]}])
    modele = (SRC / "Modele.svelte").read_text(encoding="utf-8")
    assert "tousTags.filter((x) => x.modele && !deja.includes(x.id)" in modele and ">+ modèle</button>" in modele


def test_origine_dit_le_lien_double_des_deux_cotes(cx):
    """Kothor, 18/12 : la colonne Origine dit le nom et le modèle de l'autre côté d'un lien double."""
    from omnipotent import cibles
    ed.Edition(cx, "Kothor").enregistrer_modele(
        "Lieu", proprietes=[{"nom": "Habitants", "type": "fiches", "tags": ["modele:Personnage"], "revers": "Lieu de vie"}])
    ici = cibles.doubles(cx, "type:Lieu", ["Habitants"])["Habitants"]
    assert (ici["nom"], ici["modeles"]) == ("Lieu de vie", ["Personnage"])
    en_face = cibles.doubles(cx, "type:Personnage", ["~Habitants"])["~Habitants"]
    assert (en_face["nom"], en_face["modeles"]) == ("Habitants", ["Lieu"])
    if shutil.which("node"):
        sortie = subprocess.run(["node", "--input-type=module", "-e", """
          import { origineListe } from "./modeles.js";
          const m = { type: "Lieu", ascendance: ["Lieu"] };
          const d = { nom: "Lieu de vie", modeles: ["Personnage"], symetrique: false };
          console.log(origineListe({ nature: "lien", sens: "sortant", regle: "facultatif", propre: "facultatif", double: d }, m));
          const r = { nom: "Habitants", modeles: ["Lieu"], symetrique: false };
          console.log(origineListe({ nature: "lien", sens: "entrant", regle: "facultatif", propre: "facultatif", double: r }, m));
        """], cwd=SRC, capture_output=True, text=True, check=True).stdout.strip().splitlines()
        assert sortie == ["déclarée ici · lien double : « Lieu de vie » sur Personnage",
                          "déclarée ici · lien double : « Habitants » sur Lieu"]


def test_origine_lien_symetrique_et_plusieurs_modeles(cx):
    """Kothor, 18/12 : Alliés ↔ Alliés vers son propre modèle se dit « lien symétrique » ; un lien double vers
    plusieurs modèles les nomme tous."""
    from omnipotent import cibles
    e = ed.Edition(cx, "Kothor")
    e.enregistrer_modele("Faction", proprietes=[{"nom": "Alliés", "type": "fiches", "tags": ["modele:Faction"],
                                                "revers": "Alliés"}])
    assert cibles.doubles(cx, "type:Faction", ["Alliés"])["Alliés"]["symetrique"] is True
    e.enregistrer_modele("Lieu", proprietes=[{"nom": "Habitants", "type": "fiches", "revers": "Lieu de vie",
                                             "tags": ["modele:Personnage", "modele:Faction"]}])
    assert sorted(cibles.doubles(cx, "type:Lieu", ["Habitants"])["Habitants"]["modeles"]) == ["Faction", "Personnage"]
    if shutil.which("node"):
        sortie = subprocess.run(["node", "--input-type=module", "-e", """
          import { origineListe } from "./modeles.js";
          const m = { type: "Faction", ascendance: ["Faction"] };
          const s = { nom: "Alliés", modeles: [], symetrique: true };
          console.log(origineListe({ nature: "lien", sens: "sortant", regle: "facultatif", propre: "facultatif", double: s }, m));
        """], cwd=SRC, capture_output=True, text=True, check=True).stdout.strip()
        assert sortie == "déclarée ici · lien symétrique"
