"""Corrections en masse (omnipotent/masse.py) : fusionner, pointer-citations, et l'exécution commune de
toutes les corrections en masse (modifier, supprimer, delier, retyper sans fiche nommée, modele --fondre)."""

import argparse
import json
from pathlib import Path

from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.commandes.communs import champs, filtre_de, options_masse

COMMANDES = {"fusionner", "pointer-citations"}


def ajouter_commandes(sous) -> None:
    """Corrections en masse (omnipotent/masse.py) : options communes, puis celles de chaque commande."""
    def ajouter(nom: str, aide: str, filtre: bool = True) -> argparse.ArgumentParser:
        c = sous.add_parser(nom, help=aide)
        c.add_argument("--auteur", default="Claude")
        c.add_argument("--json", action="store_true", help="bilan en JSON")
        options_masse(c, filtre)
        return c

    c = ajouter("fusionner", "fondre des fiches en double : la gardée reçoit noms, note, liens, sources ; "
                "l'autre va à la corbeille", filtre=False)
    c.add_argument("gardee", nargs="?", metavar="GARDEE", help="fiche gardée (identifiant ou nom exact)")
    c.add_argument("fondues", nargs="*", metavar="FONDUE", help="fiche(s) fondue(s) dans la gardée")
    c.add_argument("--paires", metavar="FICHIER",
                   help="paires à fondre : « gardée<TAB>fondue » par ligne (# : commentaire)")
    c = ajouter("pointer-citations", "donner aux citations d'une source le repère de leur ligne dans le jeu de "
                "données joint (« obsid=… »)")
    c.add_argument("source", help="la fiche Source (identifiant ou nom exact), avec son jeu de données joint")
    c.add_argument("--colonne", help="colonne où chercher l'extrait de la citation (passages entre « »)")
    c.add_argument("--cle", help="colonne qui identifie une ligne, écrite dans le repère (défaut : --colonne)")
    c.add_argument("--date", dest="dates", action="append", default=[], metavar="COLONNE",
                   help="plusieurs lignes : garder celles où cette colonne commence par une date de la fiche "
                        "(début ou fin ; répétable)")
    c.add_argument("--repli", metavar="COLONNE",
                   help="plusieurs lignes qui ont la même valeur ici (ex. le même dirigeant) : repère sur elle")
    c.add_argument("--correspondances", metavar="FICHIER",
                   help="« fiche<TAB>repère » par ligne, utilisé avant l'extrait")
    c.add_argument("--remplacer", action="store_true", help="changer aussi les citations qui ont déjà un repère")
    c.add_argument("--fichier", metavar="LEGENDE",
                   help="plusieurs jeux joints à la source : lequel (sa légende) ; le repère commence par [LEGENDE]")



def executer(a) -> int:
    from omnipotent import masse
    if not Path(a.base).exists():
        raise ed.ErreurEdition(f"pas de base {a.base} : lancer d'abord « recuperer »")
    e = ed.Edition(ouvrir(a.base), a.auteur)
    f = None
    if getattr(a, "fichier_lot", None):
        return _rendre(a, _lot(a, e))
    if a.commande not in ("fusionner", "pointer-citations", "modele"):
        f = filtre_de(a)
    seules = {"--dater-pages-notion": a.commande == "modifier" and a.dater_pages_notion,
              "--ranger-citations": a.commande == "modifier" and a.ranger_citations}
    if sum(seules.values()) > 1:
        raise ed.ErreurEdition("--dater-pages-notion et --ranger-citations se donnent séparément")
    if a.commande == "modifier" and a.ranger_citations:
        autres = [a.classer, a.declasser, a.etat, a.nouveau_type, a.champ, a.retirer_champ, a.ajout_note, a.sources,
                  a.statut, a.nom, a.alias, a.note, a.note_fichier]
        if any(autres):
            raise ed.ErreurEdition("--ranger-citations se donne seul (pas avec d'autres changements)")
        from omnipotent.masse_ranger import ranger_citations
        b = ranger_citations(e, f, a.appliquer)
    elif a.commande == "modifier" and a.dater_pages_notion:
        autres = [a.classer, a.declasser, a.etat, a.nouveau_type, a.champ, a.retirer_champ, a.ajout_note, a.sources,
                  a.statut, a.nom, a.alias, a.note, a.note_fichier]
        if any(autres):
            raise ed.ErreurEdition("--dater-pages-notion se donne seul (pas avec d'autres changements)")
        b = masse.dater_pages_notion(e, f, a.appliquer)
    elif a.commande == "modifier":
        for option, nom in ((a.nom, "--nom"), (a.alias, "--alias"), (a.retirer_alias, "--retirer-alias"),
                            (a.note, "--note"), (a.note_fichier, "--note-fichier")):
            if option:
                raise ed.ErreurEdition(f"{nom} se donne pour une seule fiche (nommer la fiche) ; pour filtrer "
                                       "les fiches par leur nom : --nom-contient")
        b = masse.modifier(e, f, a.classer, a.declasser, a.etat, a.nouveau_type, champs(a), a.retirer_champ,
                           a.ajout_note, a.sources, a.extrait, a.creer_champ, a.statut, a.appliquer)
    elif a.commande == "supprimer":
        b = masse.supprimer(e, f, a.appliquer)
    elif a.commande == "retyper":
        b = masse.retyper_liens(e, a.liens[0], a.liens[1], f, a.appliquer)
    elif a.commande == "delier":
        lien = a.liens[0] if a.liens else None
        if sum(map(bool, (a.si, a.doublons, a.englobes))) > 1:
            raise ed.ErreurEdition("--si, --doublons ou --englobes : un seul à la fois")
        if a.englobes:
            b = masse.retirer_englobes(e, lien, f, a.appliquer)
        elif a.si or a.doublons:
            b = masse.dedoublonner(e, lien, a.si, f, a.appliquer)
        elif lien:
            b = masse.retirer_liens(e, lien, f, a.appliquer)
        else:
            raise ed.ErreurEdition("donner le type de lien à retirer (ou --doublons)")
    elif a.commande == "fusionner":
        paires = masse.lire_paires(a.paires) if a.paires else []
        if a.gardee:
            if not a.fondues:
                raise ed.ErreurEdition("donner la fiche gardée puis la ou les fiches fondues")
            paires += [(a.gardee, x) for x in a.fondues]
        if not paires:
            raise ed.ErreurEdition("donner « GARDEE FONDUE » ou --paires FICHIER")
        b = masse.fusionner(e, paires, a.appliquer)
    elif a.commande == "pointer-citations":
        from omnipotent import fichiers
        f = filtre_de(a)
        b = masse.pointer_citations(e, a.source, [Path(a.donnees) / fichiers.DOSSIER], a.colonne, a.cle, a.dates,
                                    a.repli, masse.lire_correspondances(a.correspondances)
                                    if a.correspondances else None, a.remplacer, f, a.appliquer, a.fichier)
    elif a.commande == "modele":
        anciens = [x.strip() for x in a.fondre.split(",") if x.strip()]
        if not a.type:
            raise ed.ErreurEdition("modele CIBLE --fondre M1,M2 : donner le modèle qui les reçoit")
        b = masse.fondre_modeles(e, anciens, a.type, a.sous, a.axe, a.forcer, a.appliquer)
    return _rendre(a, b)


def _lot(a, e):
    """« creer » ou « modifier » avec --fichier : tout est dans le fichier."""
    from omnipotent import fichiers
    from omnipotent.lot import appliquer_lot
    seules = {"commande", "base", "donnees", "poste", "brut", "auteur", "json", "appliquer", "exemples", "journal",
              "fichier_lot"}
    if autres := sorted(k for k, v in vars(a).items() if k not in seules and v):
        raise ed.ErreurEdition(f"--fichier se donne seul, tout est dans le fichier (en trop : {', '.join(autres)})")
    return appliquer_lot(e, a.fichier_lot, a.appliquer, a.commande, Path(a.donnees) / fichiers.DOSSIER)


def _rendre(a, b) -> int:
    """Écrit le journal et affiche le bilan."""
    from datetime import datetime

    from omnipotent import masse
    journal = None
    if a.journal != "-" and (b.lignes or b.refus):
        journal = masse.ecrire_journal(b, Path(a.journal), datetime.now().astimezone().strftime("%Y-%m-%d_%H%M%S"))
    if a.json:
        print(json.dumps(b.en_dict() | {"journal": str(journal) if journal else None}, ensure_ascii=False))
    else:
        print(b.resume(getattr(a, "exemples", 5)) + (f"\nJournal : {journal}" if journal else ""))
        if a.appliquer and b.compte:
            print("Pour partager : python -m omnipotent envoyer \"<message>\" --auteur Claude"
                  + (" --massif" if b.fiches > 500 else ""))
    return 0

