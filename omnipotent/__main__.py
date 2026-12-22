"""Ligne de commande d'omnipotent.

    python -m omnipotent importer <export.zip> [autres]  importe (ou réimporte) l'export Notion
    python -m omnipotent recuperer                      récupère les données et reconstruit la base
    python -m omnipotent envoyer "message"              enregistre et envoie les changements
    python -m omnipotent synchroniser                   les deux à la suite, message automatique

    python -m omnipotent interface [--recuperer]        ouvre l'interface dans le navigateur

Lecture : chercher, lire, types, champs, types-relation, termes, historique.
Édition (avec historique ; auteur par défaut « Claude ») : creer, modifier, lier, delier,
supprimer (corbeille, restaurable), restaurer ; corbeille : liste des fiches supprimées ;
joindre <fiche> <fichier> (image, carte… envoyée avec les données), detacher.
Exemples :
    python -m omnipotent chercher "makhno" --type Personnage
    python -m omnipotent lire "Nestor Makhno"
    python -m omnipotent creer Personnage "Jean Dupont" --champ "Naissance=1850-03-02" --source https://…
    python -m omnipotent modifier <id> --ajout-note "…" --classer "categories-notion:Univers réels"
    python -m omnipotent lier <id> "Membres" <id>
Après des modifications : « envoyer "message" » pour les partager.

Corrections en masse (aperçu par défaut, --appliquer pour écrire ; résumé court ; journal TSV dans
journaux-corrections/) : modifier et supprimer sans fiche nommée (toutes celles du filtre), retyper ANCIEN
NOUVEAU et delier RELATION (tous les liens d'un type ; delier --si, --doublons), modele CIBLE --fondre M1,M2,
fusionner, pointer-citations. Catalogue : terme AXE TERME [--creer], type-lien CODE [--creer LIBELLE].
Filtres communs : --type, --classe, --sauf-classe, --nom-contient, --ids <fichier>, --vides. Exemple :
    python -m omnipotent modifier --declasser "categories-notion:Univers virtuels" --classe "categories-notion:Altercracy"

Copies de sauvegarde datées (dossier omnipotent-copies, à côté des données ; une par jour à l'ouverture
de l'interface) : copie, copies (liste), restaurer-copie <nom>.
Annuler un envoi, aussi depuis le cloud (aperçu, puis --appliquer, puis envoyer) :
    restaurer-copie --annuler-envoi VERSION

Présence (Claude, avant de modifier depuis le cloud) :
    python -m omnipotent presence                       qui travaille en ce moment, et où
    python -m omnipotent presence poser                 « Claude travaille dans le cloud » (vu sur le PC)
    python -m omnipotent presence retirer               à la fin du travail
Les commandes qui modifient avertissent si Kothor travaille sur le PC à ce moment-là.

Dossiers par défaut : données dans ../omnipotent-donnees (à côté du dossier du code),
base dans omnipotent.db (dans le dossier du code). Modifiables avec --donnees et --base.
"""

import argparse
import json
import sys
from pathlib import Path

from omnipotent import edition as ed
from omnipotent import presence as pr
from omnipotent.base import ouvrir
from omnipotent.commandes import (
    COMMANDES_EDITION,
    COMMANDES_MASSE,
    MODIFIENT,
    ajouter_commandes,
    executer_edition,
    executer_masse,
    filtre_de,
)
from omnipotent.synchro import (
    ENVOI_MASSIF,
    ErreurSynchro,
    envoyer,
    poser_presence,
    presences,
    recuperer,
    retirer_presence,
    synchroniser,
)

RACINE = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    if sys.stdout is None or sys.stderr is None:
        # lancé sans fenêtre (pythonw, depuis omnipotent.bat) : les messages vont dans omnipotent.log
        journal = open(RACINE / "omnipotent.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stderr = journal
    p = argparse.ArgumentParser(prog="omnipotent")
    p.add_argument("--donnees", default=str(RACINE.parent / "omnipotent-donnees"))
    p.add_argument("--base", default=str(RACINE / "omnipotent.db"))
    p.add_argument("--poste", help="nom de ce poste pour la présence (par défaut : « pc » pour l'interface, "
                                   "« cloud » pour la ligne de commande)")
    sous = p.add_subparsers(dest="commande", required=True)
    imp = sous.add_parser("importer", help="importer un export Notion")
    imp.add_argument("export", nargs="+", help="un ou plusieurs exports ; une page en double est prise dans le premier")
    imp.add_argument("--rapport", default="rapport-import.md")
    imp.add_argument("--date", default="2026-12-12", help="date de l'export (AAAA-MM-JJ), pour sa source "
                                                        "« Export Notion du … » ; par défaut, l'export complet")
    cmp = sous.add_parser("comparer", help="vérifier que la base n'a rien perdu par rapport à l'export Notion")
    cmp.add_argument("export", nargs="+", help="les mêmes exports que pour importer")
    cmp.add_argument("--rapport", default="rapport-comparaison.md")
    sous.add_parser("recuperer", help="récupérer les données et reconstruire la base")
    env = sous.add_parser("envoyer", help="enregistrer et envoyer les changements")
    env.add_argument("message")
    env.add_argument("--auteur", default="Kothor")
    env.add_argument("--massif", action="store_true", help=f"accepter un envoi de plus de {ENVOI_MASSIF} fiches")
    env.add_argument("--remplacer-tout", action="store_true",
                     help="laisser la base réécrire des fiches qu'elle n'a pas changées (réimport voulu)")
    syn = sous.add_parser("synchroniser", help="récupérer puis envoyer, message écrit automatiquement")
    syn.add_argument("--message", help="sinon : la liste des fiches changées")
    syn.add_argument("--auteur", default="Kothor")
    syn.add_argument("--massif", action="store_true", help=f"accepter un envoi de plus de {ENVOI_MASSIF} fiches")
    syn.add_argument("--remplacer-tout", action="store_true",
                     help="laisser la base réécrire des fiches qu'elle n'a pas changées (réimport voulu)")
    ihm = sous.add_parser("interface", help="ouvrir l'interface dans le navigateur")
    ihm.add_argument("--port", type=int, default=8765)
    ihm.add_argument("--auteur", default="Kothor")
    ihm.add_argument("--sans-navigateur", action="store_true")
    ihm.add_argument("--installer-composants", action="store_true",
                     help="(mise à jour) installer les composants après l'arrêt de l'ancienne version")
    ihm.add_argument("--recuperer", action="store_true", help="récupérer les données à l'ouverture")
    ihm.add_argument("--sauvegarde-auto", type=float, default=3, metavar="MINUTES",
                     help="synchroniser les changements toutes les N minutes (0 : jamais)")
    sous.add_parser("mettre-a-jour", help="(omnipotent.bat, à l'ouverture) prendre la nouvelle version du code, "
                                          "une fois l'interface construite sur GitHub")
    pre = sous.add_parser("presence", help="qui travaille en ce moment (PC, cloud) ; poser ou retirer sa marque")
    pre.add_argument("action", nargs="?", choices=["voir", "poser", "retirer"], default="voir")
    pre.add_argument("--qui", default="Claude", help="nom affiché (par défaut : Claude)")
    sous.add_parser("organiser", help="ranger les catégories Notion par axe (univers…), dater et nommer les liens")
    pas = sous.add_parser("pastille", help="voir ou changer la pastille d'un univers (couleur, symbole)")
    pas.add_argument("univers", nargs="?", help="sans univers : liste les pastilles")
    pas.add_argument("pastille", nargs="?", help="« 🟣 », « #c0392b », « #c0392b ☭ » ; vide (\"\") : celle par défaut")
    cop = sous.add_parser("copie", help="faire une copie de sauvegarde datée des données (dossier omnipotent-copies)")
    cop.add_argument("--raison", default="à la demande")
    cop.add_argument("--nom", default="", help="nom de la copie, à part de sa date : une copie nommée est gardée "
                                                "(le ménage ne l'efface jamais ; 10 au plus)")
    lis = sous.add_parser("copies", help="lister les copies de sauvegarde datées")
    res = sous.add_parser("restaurer-copie", help="remettre les données dans l'état d'une copie de sauvegarde, "
                                                  "ou annuler un envoi (--annuler-envoi, aussi depuis le cloud)")
    res.add_argument("nom", nargs="?",
                     help="nom du fichier de la copie (voir « copies »), ex. copie-2026-12-13_175502.zip")
    res.add_argument("--annuler-envoi", metavar="VERSION",
                     help="remettre comme avant ce qu'un envoi a changé (version donnée par « envoyer »), fiche par "
                          "fiche, en gardant ce qui a changé depuis ; aperçu sauf avec --appliquer")
    res.add_argument("--appliquer", action="store_true", help="avec --annuler-envoi : écrire (sinon : aperçu)")
    res.add_argument("--auteur", default="Claude", help="avec --annuler-envoi : auteur dans l'historique")
    res.add_argument("--journal", default="journaux-corrections",
                     help="avec --annuler-envoi : dossier du journal TSV (« - » : aucun)")
    for c in (cop, lis, res):
        c.add_argument("--dossier", help="dossier des copies (par défaut : omnipotent-copies, à côté des données)")
    rac = sous.add_parser("raccourci", help="Windows : raccourci « omnipotent » avec le logo")
    rac.add_argument("--sans-bureau", action="store_true", help="seulement dans le dossier d'omnipotent")
    ajouter_commandes(sous)
    a = p.parse_args(argv)
    a.brut = list(sys.argv[1:] if argv is None else argv)  # pour relancer la même interface après une mise à jour
    try:
        if a.commande in MODIFIENT | {"envoyer", "synchroniser", "restaurer-copie"} or (
                (a.commande in COMMANDES_MASSE or a.commande == "modele") and a.appliquer):  # modifier, supprimer : même avec un filtre
            _avertir_si_occupe(a)
        if a.commande == "presence":
            return _presence(a)
        if a.commande == "modele" and a.fondre:
            return executer_masse(a)
        if a.commande in ("delier", "retyper"):  # un lien (3 ou 4 noms) ou tous ceux d'un type (1 ou 2)
            seul = {"delier": 3, "retyper": 4}[a.commande]
            if len(a.liens) == seul:
                a.objet = a.liens[0]
                if a.commande == "delier":
                    a.source, a.relation, a.cible = a.liens
                else:
                    a.source, a.ancien, a.cible, a.nouveau = a.liens
            elif len(a.liens) <= seul - 2 and not (a.commande == "retyper" and len(a.liens) != 2):
                return executer_masse(a)
            else:
                raise ed.ErreurEdition(
                    "delier SOURCE RELATION CIBLE (un lien) ou delier RELATION + filtre, --si ou --doublons"
                    if a.commande == "delier" else
                    "retyper SOURCE ANCIEN CIBLE NOUVEAU (un lien) ou retyper ANCIEN NOUVEAU (tous les liens du type)")
        if getattr(a, "fichier_lot", None):  # creer, modifier : tout un lot
            return executer_masse(a)
        if a.commande in ("modifier", "supprimer", "delier", "retyper"):
            if a.objet is None:  # sans fiche : toutes celles du filtre
                return executer_masse(a)
            if not filtre_de(a).vide() or (a.commande == "delier" and (a.si or a.doublons)):
                raise ed.ErreurEdition("donner soit une fiche, soit un filtre (--type, --classe…), pas les deux"
                                      + (" ; pour changer le type de la fiche : --nouveau-type"
                                         if a.commande == "modifier" and a.types else ""))
        if a.commande in COMMANDES_EDITION:
            return executer_edition(a)
        if a.commande in COMMANDES_MASSE:
            return executer_masse(a)
        if a.commande == "interface":
            return _interface(a)
        if a.commande == "mettre-a-jour":
            from omnipotent.mise_a_jour import au_lancement
            au_lancement(RACINE, afficher=lambda texte: print(texte, flush=True))
            return 0  # jamais d'échec : omnipotent s'ouvre quand même, avec la version actuelle
        if a.commande == "organiser":
            from omnipotent.base import ouvrir as ouvrir_base
            from omnipotent.notion.importer import CONFIG
            from omnipotent.organisation import organiser
            r = organiser(ouvrir_base(a.base), CONFIG)
            print("Axes : " + ", ".join(f"{k} ({v} termes)" for k, v in sorted(r["axes"].items())) if r["axes"]
                  else "Catégories déjà rangées.")
            print(f"Types de lien datés : {r['roles']}")
            print(f"Libellés de lien changés : {r['libelles']}")
            print(f"Liens calculés déclarés : {r['calculs']}")
            print(f"Encarts de types changés : {r['encarts']}")
            print(f"Pastilles d'univers posées : {r['pastilles']}")
            return 0
        if a.commande == "pastille":
            return _pastille(a)
        if a.commande == "restaurer-copie" and a.annuler_envoi:
            return _annuler_envoi(a)
        if a.commande == "restaurer-copie" and not a.nom:
            raise ErreurSynchro("restaurer-copie <nom de la copie> ou restaurer-copie --annuler-envoi VERSION")
        if a.commande in ("copie", "copies", "restaurer-copie"):
            return _copies(a)
        if a.commande == "raccourci":
            from omnipotent.raccourci import ErreurRaccourci, creer_raccourcis
            try:
                for chemin in creer_raccourcis(bureau=not a.sans_bureau):
                    print(f"Raccourci créé : {chemin}")
            except ErreurRaccourci as e:
                print(e, file=sys.stderr)
                return 1
            return 0
        if a.commande == "importer":
            from omnipotent.notion.export import Export
            from omnipotent.notion.importer import importer
            # les images de l'export sont rangées avec les données (dossier « fichiers »), qui les synchronise
            r = importer(ouvrir(a.base), Export(*a.export), dossier_fichiers=Path(a.donnees) / "fichiers",
                         date_export=a.date)
            # la base ne correspond plus à une version des données : le prochain envoi réécrira tout
            Path(a.base + ".version").unlink(missing_ok=True)
            Path(a.rapport).write_text(r.markdown(), encoding="utf-8")
            print(r.resume(), f"— images : {r.images} — rapport : {a.rapport}")
        elif a.commande == "comparer":
            from omnipotent.notion.comparer import comparer
            from omnipotent.notion.export import Export
            r = comparer(ouvrir(a.base), Export(*a.export))
            Path(a.rapport).write_text(r.markdown(), encoding="utf-8")
            print(f"{sum(r.fiches.values())} fiches comparées, {r.manques()} écart(s) — rapport : {a.rapport}")
            return 1 if r.manques() else 0
        elif a.commande == "recuperer":
            print("Base reconstruite." if recuperer(a.donnees, a.base) else "Déjà à jour.")
            for m in presences(a.donnees):
                if m["active"] and m.get("poste") != _poste(a):
                    print(f"{m['libelle']} depuis {m['depuis']}.")
        elif a.commande == "synchroniser":
            r = synchroniser(a.donnees, a.base, a.auteur, a.message, poste=_poste(a),
                             maximum=None if a.massif else ENVOI_MASSIF, tout_remplacer=a.remplacer_tout)
            print(("Récupéré. " if r["recupere"] else "") + (f"Envoyé : {r['message']}" if r["envoye"]
                                                              else "Rien à envoyer."))
        elif a.commande == "envoyer":
            bilan: dict = {}
            if envoyer(a.donnees, a.base, a.message, a.auteur, _poste(a), None if a.massif else ENVOI_MASSIF,
                       a.remplacer_tout, bilan):
                print("Changements envoyés. " + bilan["texte"])
                if bilan["verifie"] is False:
                    return 1
            else:
                print("Aucun changement à envoyer.")
    except (ErreurSynchro, ed.ErreurEdition) as e:
        print(e, file=sys.stderr)
        return 1
    return 0


def _taille(octets: int) -> str:
    return f"{octets / 1e6:.0f} Mo" if octets >= 1e6 else f"{octets / 1e3:.0f} ko"


def _copies(a) -> int:
    from omnipotent import copies
    dossier = Path(a.dossier) if a.dossier else copies.dossier_par_defaut(a.donnees)
    try:
        if a.commande == "copie":
            c = copies.faire_copie(a.donnees, a.base, dossier, a.raison, titre=a.nom)
            effacees = copies.nettoyer(dossier)
            print(f"Copie faite : {dossier / c['nom']} ({c['fiches']} fiches, {_taille(c['taille'])})"
                  + (f" ; {len(effacees)} ancienne(s) effacée(s)" if effacees else ""))
        elif a.commande == "copies":
            liste = copies.lister(dossier)
            for c in liste:
                print(f"{c['nom']}  {c['fiches'] if c['fiches'] is not None else '?'} fiches  {_taille(c['taille'])}"
                      f"  {c['raison']}" + (f"  « {c['titre']} » (gardée)" if c["titre"] else ""))
            print(f"{len(liste)} copie(s) dans {dossier}")
        else:
            r = copies.restaurer(a.donnees, a.base, dossier, a.nom)
            print(f"Données remises dans l'état de {a.nom} ({r['fiches']} fiche(s) remise(s)). État d'avant gardé dans "
                  f"{r['avant']['nom']}. Pour partager la restauration : « envoyer » (ou « synchroniser »).")
    except (copies.ErreurCopie, ErreurSynchro) as e:
        print(e, file=sys.stderr)
        return 1
    return 0



def _annuler_envoi(a) -> int:
    from datetime import datetime

    from omnipotent import annulation
    if a.nom:
        print("donner soit une copie, soit --annuler-envoi VERSION, pas les deux", file=sys.stderr)
        return 1
    bilan = annulation.annuler_envoi(a.donnees, a.base, a.annuler_envoi, a.auteur, a.appliquer)
    print(annulation.texte_bilan(bilan, a.appliquer))
    texte = annulation.journal(bilan)
    if texte and a.journal != "-":
        dossier = Path(a.journal)
        dossier.mkdir(parents=True, exist_ok=True)
        chemin = dossier / f"{datetime.now().astimezone():%Y-%m-%d_%H%M%S}_annuler-envoi.tsv"
        chemin.write_text("id\tnom\tchangement\n" + texte, encoding="utf-8")
        print(f"Journal : {chemin}")
    if a.appliquer and (bilan["remises"] or bilan["corbeille"]):
        print(f"Pour partager : python -m omnipotent envoyer \"Annule l'envoi {bilan['envoi']['version'][:10]}\" "
              f"--auteur {a.auteur}")
    return 0


def _pastille(a) -> int:
    from omnipotent import edition as ed
    from omnipotent.base import ouvrir as ouvrir_base
    cx = ouvrir_base(a.base)
    if a.univers and a.pastille is not None:
        try:
            ed.poser_pastille(cx, a.univers, a.pastille)
        except ed.ErreurEdition as e:
            print(e, file=sys.stderr)
            return 1
        print("Pastille changée. Pour l'envoyer : python -m omnipotent envoyer \"pastille\" --auteur Claude")
        return 0
    for u in ed.lister_univers(cx):
        if not a.univers or u["libelle"] == a.univers:
            print(f"{'  ' * u['profondeur']}{u['libelle']} : {u['pastille'] or '(aucune)'}")
    return 0


def _poste(a) -> str:
    return a.poste or ("pc" if a.commande == "interface" else "cloud")


def _avertir_si_occupe(a) -> None:
    """Avant de modifier : prévient si un autre poste travaille en ce moment (marque à jour sur GitHub)."""
    if not Path(a.donnees).exists():
        return
    texte = pr.avertissement(presences(a.donnees, distant=True), _poste(a))
    if texte:
        print(texte, file=sys.stderr)


def _presence(a) -> int:
    if not Path(a.donnees).exists():
        raise ErreurSynchro(f"pas de dossier de données {a.donnees}")
    poste = _poste(a)
    if a.action == "poser":
        texte = pr.avertissement(presences(a.donnees, distant=True), poste)
        m = poser_presence(a.donnees, a.base, poste, a.qui)
        if texte:
            print(texte, file=sys.stderr)
        print(f"Marque posée : {m['libelle']} depuis {m['depuis']}"
              + ("." if m["envoye"] else " (pas encore envoyée : elle partira avec le prochain envoi)."))
    elif a.action == "retirer":
        print("Marque retirée." if retirer_presence(a.donnees, a.base, poste, a.qui) else "Pas de marque à retirer.")
    else:
        toutes = presences(a.donnees, distant=True)
        for m in toutes:
            etat = "" if m["active"] else " — périmée (plus de signe de vie depuis plusieurs heures)"
            print(f"{m['libelle']} depuis {m['depuis']} (dernier signe de vie : {m.get('vu_le')}){etat}")
        if not toutes:
            print("Aucune marque de présence : personne ne travaille en ce moment.")
    return 0


def _serveur_lance(url: str, delai: float = 2) -> dict | None:
    """État du serveur omnipotent déjà lancé sur cette adresse, ou None s'il n'y en a pas."""
    import urllib.request
    try:
        with urllib.request.urlopen(url + "api/etat", timeout=delai) as r:
            return json.load(r) if r.status == 200 else None
    except (OSError, ValueError):
        return None


def _attendre_arret(url: str, attente: float = 180) -> bool:
    """Attend qu'un serveur en train de se fermer (après « Quitter ») ait fini. True s'il est arrêté."""
    import time
    fin = time.monotonic() + attente
    while time.monotonic() < fin:
        if _serveur_lance(url) is None:
            time.sleep(0.5)  # laisser le port se libérer
            return True
        time.sleep(0.5)
    return False


def _arreter_ancien(url: str, attente_synchro: float = 600, attente_arret: float = 180) -> bool:
    """Arrête un serveur lancé avec un code plus ancien, après sa synchronisation en cours.

    Rien n'est perdu : les modifications sont dans la base locale et partent à la prochaine
    synchronisation. Renvoie False si le serveur n'a pas pu être arrêté.
    """
    import time
    import urllib.request
    fin = time.monotonic() + attente_synchro
    while (e := _serveur_lance(url)) and e.get("travail", {}).get("en_cours") and time.monotonic() < fin:
        time.sleep(1)
    try:
        urllib.request.urlopen(urllib.request.Request(url + "api/arreter", method="POST"), timeout=5)
    except OSError:
        return False
    return _attendre_arret(url, attente_arret)


def _reserver_port(port: int):
    """Prend le port de l'interface tout de suite, avant de rien lancer : un seul omnipotent à la fois.

    Renvoie la prise réservée (donnée ensuite au serveur), ou None si le port est déjà pris (un omnipotent
    tourne, ou démarre). Comme uvicorn : sous Windows, aucune option (un port pris refuse un second omnipotent, et
    se reprend juste après un arrêt) ; ailleurs, SO_REUSEADDR (reprendre le port malgré les connexions en TIME_WAIT,
    jamais deux à l'écoute)."""
    import socket
    prise = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if sys.platform != "win32":
        prise.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        prise.bind(("127.0.0.1", port))
        prise.listen(128)  # les demandes attendent (au lieu d'être refusées) pendant le démarrage
    except OSError:
        prise.close()
        return None
    return prise


def _attendre_reponse(url: str, attente: float = 180) -> dict | None:
    """Le port est pris : attend que l'omnipotent qui le tient réponde (il peut démarrer, ou être occupé par une
    synchronisation). None s'il ne répond pas (le port est peut-être pris par un autre programme)."""
    import time
    fin = time.monotonic() + attente
    while time.monotonic() < fin:
        if (e := _serveur_lance(url, delai=10)) is not None:
            return e
        time.sleep(1)
    return None


def _reserver_port_en_attendant(port: int, attente: float = 30):
    """Après l'arrêt d'un omnipotent : le port se libère en un instant, parfois un peu plus."""
    import time
    fin = time.monotonic() + attente
    while (prise := _reserver_port(port)) is None and time.monotonic() < fin:
        time.sleep(0.5)
    return prise


def _interface(a) -> int:
    import threading
    import webbrowser

    from omnipotent.mise_a_jour import MiseAJour, installer_composants, version_code

    url = f"http://127.0.0.1:{a.port}/"
    # un seul omnipotent à la fois : le port est pris d'abord ; s'il l'est déjà, rien n'est lancé (ni récupération,
    # ni marque de présence, ni copie, ni essai) tant qu'on ne sait pas ce qui le tient
    prise = _reserver_port(a.port)
    if prise is None:
        lance = _attendre_reponse(url)
        if lance is None:
            print(f"Le port {a.port} est pris, mais omnipotent n'y répond pas : un autre programme l'utilise "
                  "peut-être. Redémarrer le PC, ou lancer avec --port.")
            return 1
        if lance.get("arret"):
            print("omnipotent est en train de se fermer : on attend la fin…")
            if not _attendre_arret(url):
                print("omnipotent ne s'est pas fermé : réessayer dans un instant.")
                return 1
        elif lance.get("version") != version_code():
            print("omnipotent a été mis à jour : arrêt de l'ancienne version encore lancée…")
            if not _arreter_ancien(url):
                print("L'ancienne version n'a pas pu être arrêtée : cliquer sur « Quitter » puis relancer.")
                return 1
        else:  # déjà lancé, à jour : on ouvre juste un onglet (qui se signale à l'onglet déjà ouvert)
            if not a.sans_navigateur:
                webbrowser.open(url)
            print(f"omnipotent tourne déjà sur {url}")
            return 0
        prise = _reserver_port_en_attendant(a.port)
        if prise is None:
            print(f"Le port {a.port} ne s'est pas libéré : réessayer dans un instant.")
            return 1
    if a.installer_composants:  # mise à jour : l'ancienne version est arrêtée, ses fichiers sont libres
        print("Installation des nouveaux composants…")
        installer_composants(RACINE)
    import uvicorn  # après l'installation éventuelle des composants

    from omnipotent.api import creer_app

    donnees = a.donnees if Path(a.donnees).exists() else None
    serveur = None

    def arreter() -> None:
        serveur.should_exit = True

    from omnipotent.essai import Essais, info_essai, lieux_essai
    # « Essayer une PR » : seulement dans la version normale, installée avec git (pas dans un essai)
    normale = (RACINE / ".git").exists() and info_essai() is None
    essais = Essais(RACINE, Path(a.base), url) if normale else None
    if essais is not None:  # un essai lancé avant un redémarrage d'omnipotent tourne peut-être encore
        threading.Thread(target=essais.retrouver, daemon=True).start()
    # mise à jour du code depuis l'interface : la nouvelle version est relancée avec les mêmes options
    relance = [sys.executable, "-m", "omnipotent", *a.brut]
    if "--sans-navigateur" not in relance:
        relance.append("--sans-navigateur")  # la page ouverte se recharge seule
    mise_a_jour = MiseAJour(RACINE, relance, version=version_code()) if normale else None
    # une version d'essai (essais/pr-N ou essais/test dans le dossier du code) lit aussi les images des vraies données
    lecture, temoins = [], None
    if info_essai() is not None:
        from omnipotent import copies
        dossier_essai, voisins = lieux_essai(RACINE)
        lecture = [voisins / "omnipotent-donnees" / "fichiers"]
        # … et montre des copies témoins (sans les fiches) des vraies copies, qui ne sont que lues
        temoins = copies.preparer_temoins(dossier_essai / copies.TEMOINS, voisins / copies.DOSSIER)
    app = creer_app(a.base, donnees, a.auteur, recuperer_au_demarrage=a.recuperer, arreter=arreter,
                    sauvegarde_auto=a.sauvegarde_auto * 60 or None, poste=_poste(a), essais=essais,
                    fichiers_lecture=lecture, copie_quotidienne=True, mise_a_jour=mise_a_jour,
                    copies_temoins=temoins)
    serveur = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=a.port, log_level="warning",
                                            log_config=None))
    print(f"Interface sur {url} (bouton « Quitter » ou Ctrl+C pour arrêter)")
    if not a.sans_navigateur:
        threading.Timer(1.0, webbrowser.open, (url,)).start()
    serveur.run(sockets=[prise])
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        traceback.print_exc()  # dans omnipotent.log quand il n'y a pas de fenêtre
        raise
