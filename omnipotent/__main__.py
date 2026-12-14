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

from omnipotent import calendriers as cal
from omnipotent import edition as ed
from omnipotent import presence as pr
from omnipotent.base import ouvrir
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
    ihm.add_argument("--recuperer", action="store_true", help="récupérer les données à l'ouverture")
    ihm.add_argument("--sauvegarde-auto", type=float, default=3, metavar="MINUTES",
                     help="synchroniser les changements toutes les N minutes (0 : jamais)")
    pre = sous.add_parser("presence", help="qui travaille en ce moment (PC, cloud) ; poser ou retirer sa marque")
    pre.add_argument("action", nargs="?", choices=["voir", "poser", "retirer"], default="voir")
    pre.add_argument("--qui", default="Claude", help="nom affiché (par défaut : Claude)")
    sous.add_parser("organiser", help="ranger les catégories Notion par axe (univers…), dater et nommer les liens")
    pas = sous.add_parser("pastille", help="voir ou changer la pastille d'un univers (couleur, symbole)")
    pas.add_argument("univers", nargs="?", help="sans univers : liste les pastilles")
    pas.add_argument("pastille", nargs="?", help="« 🟣 », « #c0392b », « #c0392b ☭ » ; vide (\"\") : celle par défaut")
    cop = sous.add_parser("copie", help="faire une copie de sauvegarde datée des données (dossier omnipotent-copies)")
    cop.add_argument("--raison", default="à la demande")
    lis = sous.add_parser("copies", help="lister les copies de sauvegarde datées")
    res = sous.add_parser("restaurer-copie", help="remettre les données dans l'état d'une copie de sauvegarde")
    res.add_argument("nom", help="nom du fichier de la copie (voir « copies »), ex. copie-2026-12-13_175502.zip")
    for c in (cop, lis, res):
        c.add_argument("--dossier", help="dossier des copies (par défaut : omnipotent-copies, à côté des données)")
    rac = sous.add_parser("raccourci", help="Windows : raccourci « omnipotent » avec le logo")
    rac.add_argument("--sans-bureau", action="store_true", help="seulement dans le dossier d'omnipotent")
    _commandes_edition(sous)
    _commandes_masse(sous)
    a = p.parse_args(argv)
    try:
        if a.commande in MODIFIENT | {"envoyer", "synchroniser", "restaurer-copie"} or (
                (a.commande in COMMANDES_MASSE or a.commande == "modele") and a.appliquer):  # modifier, supprimer : même avec un filtre
            _avertir_si_occupe(a)
        if a.commande == "presence":
            return _presence(a)
        if a.commande == "modele" and a.fondre:
            return _masse(a)
        if a.commande in ("delier", "retyper"):  # un lien (3 ou 4 noms) ou tous ceux d'un type (1 ou 2)
            seul = {"delier": 3, "retyper": 4}[a.commande]
            if len(a.liens) == seul:
                a.objet = a.liens[0]
                if a.commande == "delier":
                    a.source, a.relation, a.cible = a.liens
                else:
                    a.source, a.ancien, a.cible, a.nouveau = a.liens
            elif len(a.liens) <= seul - 2 and not (a.commande == "retyper" and len(a.liens) != 2):
                return _masse(a)
            else:
                raise ed.ErreurEdition(
                    "delier SOURCE RELATION CIBLE (un lien) ou delier RELATION + filtre, --si ou --doublons"
                    if a.commande == "delier" else
                    "retyper SOURCE ANCIEN CIBLE NOUVEAU (un lien) ou retyper ANCIEN NOUVEAU (tous les liens du type)")
        if a.commande in ("modifier", "supprimer", "delier", "retyper"):
            if a.objet is None:  # sans fiche : toutes celles du filtre
                return _masse(a)
            if not _filtre_de(a).vide() or (a.commande == "delier" and (a.si or a.doublons)):
                raise ed.ErreurEdition("donner soit une fiche, soit un filtre (--type, --classe…), pas les deux"
                                      + (" ; pour changer le type de la fiche : --nouveau-type"
                                         if a.commande == "modifier" and a.types else ""))
        if a.commande in COMMANDES_EDITION:
            return _edition(a)
        if a.commande in COMMANDES_MASSE:
            return _masse(a)
        if a.commande == "interface":
            return _interface(a)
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
            c = copies.faire_copie(a.donnees, a.base, dossier, a.raison)
            effacees = copies.nettoyer(dossier)
            print(f"Copie faite : {dossier / c['nom']} ({c['fiches']} fiches, {_taille(c['taille'])})"
                  + (f" ; {len(effacees)} ancienne(s) effacée(s)" if effacees else ""))
        elif a.commande == "copies":
            liste = copies.lister(dossier)
            for c in liste:
                print(f"{c['nom']}  {c['fiches'] if c['fiches'] is not None else '?'} fiches  {_taille(c['taille'])}"
                      f"  {c['raison']}")
            print(f"{len(liste)} copie(s) dans {dossier}")
        else:
            r = copies.restaurer(a.donnees, a.base, dossier, a.nom)
            print(f"Données remises dans l'état de {a.nom} ({r['fiches']} fiche(s) remise(s)). État d'avant gardé dans "
                  f"{r['avant']['nom']}. Pour partager la restauration : « envoyer » (ou « synchroniser »).")
    except (copies.ErreurCopie, ErreurSynchro) as e:
        print(e, file=sys.stderr)
        return 1
    return 0


MODIFIENT = {"creer", "modifier", "citation", "lier", "delier", "supprimer", "restaurer", "pastille", "calendrier",
             "joindre", "detacher", "type-lien", "nouveau-champ", "retyper", "terme", "ligne"}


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


def _serveur_lance(url: str) -> dict | None:
    """État du serveur omnipotent déjà lancé sur cette adresse, ou None s'il n'y en a pas."""
    import json
    import urllib.request
    try:
        with urllib.request.urlopen(url + "api/etat", timeout=2) as r:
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


def _interface(a) -> int:
    import threading
    import webbrowser

    import uvicorn

    from omnipotent.api import creer_app, version_code

    url = f"http://127.0.0.1:{a.port}/"
    lance = _serveur_lance(url)
    if lance is not None and lance.get("arret"):
        print("omnipotent est en train de se fermer : on attend la fin…")
        lance = None if _attendre_arret(url) else _serveur_lance(url)
    if lance is not None and lance.get("version") != version_code():
        print("omnipotent a été mis à jour : arrêt de l'ancienne version encore lancée…")
        if not _arreter_ancien(url):
            print("L'ancienne version n'a pas pu être arrêtée : cliquer sur « Quitter » puis relancer.")
            lance = _serveur_lance(url)
        else:
            lance = None
    if lance is not None:  # déjà lancée, à jour : on ouvre juste un onglet
        if not a.sans_navigateur:
            webbrowser.open(url)
        print(f"omnipotent tourne déjà sur {url}")
        return 0
    donnees = a.donnees if Path(a.donnees).exists() else None
    serveur = None

    def arreter() -> None:
        serveur.should_exit = True

    from omnipotent.essai import Essais, info_essai
    # « Essayer une PR » : seulement dans la version normale, installée avec git (pas dans un essai)
    essais = Essais(RACINE, Path(a.base), url) if (RACINE / ".git").exists() and info_essai() is None else None
    # une version d'essai (essais/pr-N dans le dossier du code) lit aussi les images des vraies données
    lecture = [] if info_essai() is None else [RACINE.parent.parent.parent / "omnipotent-donnees" / "fichiers"]
    app = creer_app(a.base, donnees, a.auteur, recuperer_au_demarrage=a.recuperer, arreter=arreter,
                    sauvegarde_auto=a.sauvegarde_auto * 60 or None, poste=_poste(a), essais=essais,
                    fichiers_lecture=lecture, copie_quotidienne=True)
    serveur = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=a.port, log_level="warning",
                                            log_config=None))
    print(f"Interface sur {url} (bouton « Quitter » ou Ctrl+C pour arrêter)")
    if not a.sans_navigateur:
        threading.Timer(1.0, webbrowser.open, (url,)).start()
    serveur.run()
    return 0


COMMANDES_EDITION = {"chercher", "lire", "types", "champs", "types-relation", "termes", "historique",
                     "creer", "modifier", "citation", "lier", "delier", "supprimer", "restaurer", "corbeille",
                     "calendriers", "calendrier", "date", "recalculer", "reciproques", "titrer-sources", "joindre",
                     "type-lien", "nouveau-champ", "retyper", "terme", "ligne",
                     "detacher", "modele", "divergence", "symetriser"}


def _commandes_edition(sous) -> None:
    def ajouter(nom: str, aide: str, ecriture: bool = False) -> argparse.ArgumentParser:
        c = sous.add_parser(nom, help=aide)
        c.add_argument("--json", action="store_true", help="sortie JSON")
        if ecriture:
            c.add_argument("--auteur", default="Claude")
            c.add_argument("--source", dest="sources", action="append", default=[], help="URL ou objet source (répétable)")
            c.add_argument("--extrait", help="passage cité de la source")
        return c

    c = ajouter("chercher", "recherche plein texte")
    c.add_argument("texte")
    c.add_argument("--type")
    c.add_argument("--limite", type=int, default=20)
    c = ajouter("lire", "afficher une fiche")
    c.add_argument("objet")
    c.add_argument("--tout", action="store_true", help="toutes les relations, sans limite")
    ajouter("types", "lister les types")
    ajouter("champs", "champs d'un type (hérités compris)").add_argument("type")
    ajouter("types-relation", "types de relation").add_argument("--pour", help="objet : ceux de son type")
    ajouter("termes", "termes d'un axe de classement (sans axe : la liste des axes)").add_argument("axe", nargs="?")
    c = ajouter("historique", "changements d'un objet")
    c.add_argument("objet")
    c.add_argument("--limite", type=int, default=20)

    def contenu(c: argparse.ArgumentParser) -> None:
        c.add_argument("--note", help="remplace la note (« - » : lire l'entrée standard)")
        c.add_argument("--note-fichier", help="remplace la note par le contenu d'un fichier")
        c.add_argument("--champ", action="append", default=[], metavar="CODE=VALEUR")
        c.add_argument("--creer-champ", action="store_true", help="déclarer un champ absent du type")
        c.add_argument("--classer", action="append", default=[], metavar="AXE:TERME")
        c.add_argument("--etat", choices=["brouillon", "à relire", "validée"])

    c = ajouter("creer", "créer un objet", ecriture=True)
    c.add_argument("type")
    c.add_argument("nom")
    contenu(c)
    c = ajouter("modifier", "modifier une fiche, ou toutes celles d'un filtre (aperçu, puis --appliquer)",
                ecriture=True)
    c.add_argument("objet", nargs="?", help="la fiche ; sans : les fiches du filtre (--type, --classe…)")
    c.add_argument("--nom", help="nouveau nom (une seule fiche)")
    c.add_argument("--nouveau-type", dest="nouveau_type", metavar="TYPE", help="changer de type")
    c.add_argument("--alias", action="append", default=[])
    c.add_argument("--retirer-alias", action="append", default=[])
    c.add_argument("--ajout-note", help="ajoute un paragraphe à la fin de la note")
    c.add_argument("--retirer-champ", action="append", default=[])
    c.add_argument("--declasser", action="append", default=[], metavar="AXE:TERME")
    c.add_argument("--statut", choices=ed.STATUTS, help="statut canonique (réel, canon, hypothèse, prédiction)")
    c.add_argument("--dater-pages-notion", action="store_true",
                   help="sans fiche : écrire sur la provenance « Export Notion » de chaque fiche (du filtre, ou toutes) "
                        "le jour de création de sa page Notion, lu dans l'identifiant de la page")
    contenu(c)
    _options_masse(c)
    c = ajouter("citation", "changer une citation d'une fiche (localisation, extrait, traduction, commentaire)")
    c.add_argument("objet")
    c.add_argument("rang", type=int, help="numéro de la citation dans la fiche (1 = la première, comme « lire »)")
    for champ in ed.Edition.CHAMPS_CITATION:
        c.add_argument(f"--{champ}", help="nouveau texte (vide : l'effacer)")
    c.add_argument("--ajout-commentaire", help="ajoute ce texte à la fin du commentaire")
    c.add_argument("--auteur", default="Claude")
    c = ajouter("lier", "ajouter une relation", ecriture=True)
    c.add_argument("source")
    c.add_argument("relation", help="code, libellé ou libellé inverse du type de relation")
    c.add_argument("cible")
    c = ajouter("delier", "retirer une relation, ou tous les liens d'un type sur les fiches d'un filtre "
                "(--si : ceux qu'un autre lien double ; --doublons : les liens en double)")
    c.add_argument("liens", nargs="*", metavar="SOURCE RELATION CIBLE | RELATION",
                   help="un lien : SOURCE RELATION CIBLE ; en masse : RELATION seule (« ~code » : liens entrants), "
                        "avec un filtre, --si ou --doublons (sans RELATION : tous les types)")
    c.add_argument("--auteur", default="Claude")
    c.add_argument("--si", action="append", default=[], metavar="TYPE",
                   help="retirer le lien quand ce lien-là relie déjà les mêmes fiches (« ~code » : dans l'autre "
                        "sens ; répétable)")
    c.add_argument("--doublons", action="store_true",
                   help="fondre les liens en double (même type, mêmes fiches) : sources et dates gardées")
    _options_masse(c)
    c = ajouter("type-lien", "créer un type de lien (--creer), changer ses noms, ou le retirer s'il ne sert pas "
                "(--supprimer) (catalogue)")
    c.add_argument("code", help="identifiant du type de lien, ex. « Empire colonial »")
    c.add_argument("--creer", metavar="LIBELLE", help="le créer, avec ce nom vu depuis la source, ex. « Empire "
                   "colonial de »")
    c.add_argument("--libelle", help="nouveau nom vu depuis la fiche qui porte le lien")
    c.add_argument("--supprimer", action="store_true",
                   help="le retirer du catalogue (seulement s'il ne sert à aucun lien ; ses règles partent avec lui)")
    c.add_argument("--inverse", help="nom vu depuis la cible, ex. « Empire colonial »")
    c.add_argument("--symetrique", action="store_true", help="se lit pareil dans les deux sens")
    c.add_argument("--sans-reciproque", action="store_true", help="refuser le même lien dans l'autre sens")
    c.add_argument("--role", choices=ed.ROLES_TEMPS,
                   help="rôle temporel : « debut » = lien vers l'événement qui commence la fiche et la date "
                        "(naissance, début d'un événement prolongé), « fin » = celui qui la termine, « lieu »…")
    c.add_argument("--auteur", default="Claude")
    c = ajouter("nouveau-champ", "créer un champ d'un modèle (catalogue)")
    c.add_argument("type", help="modèle (ses sous-modèles en héritent), ex. « Événement »")
    c.add_argument("code", help="nom du champ, ex. « en cours »")
    c.add_argument("--nature", choices=ed.NATURES_CHAMP, default="texte",
                   help="texte, nombre, date, ou booléen (case à cocher)")
    c.add_argument("--auteur", default="Claude")
    c = ajouter("terme", "créer un terme de classement (--creer), le renommer, le ranger sous un autre, changer sa "
                "définition (catalogue)")
    c.add_argument("axe", help="code de l'axe, ex. « univers »")
    c.add_argument("terme", help="libellé du terme, ex. « Univers réels »")
    c.add_argument("--creer", action="store_true", help="créer le terme (et l'axe avec --nouvel-axe)")
    c.add_argument("--nouvel-axe", metavar="LIBELLÉ", help="avec --creer : créer l'axe s'il n'existe pas, avec ce nom")
    c.add_argument("--renommer", metavar="NOUVEAU", help="nouveau libellé (les fiches classées le gardent)")
    c.add_argument("--parent", help="terme du même axe qui le regroupe ; « racine » : à la racine")
    c.add_argument("--definition", help="ce que le terme recouvre (vide : aucune)")
    c.add_argument("--auteur", default="Claude")
    c = ajouter("ligne", "faire d'un univers une ligne temporelle qui part d'une autre à une date")
    c.add_argument("univers", help="univers (terme de l'axe « univers »), ex. « Eternal Crisis »")
    c.add_argument("--parente", help="ligne dont elle part, ex. « Ligne principale »")
    c.add_argument("--divergence", metavar="DATE", help="date de divergence : AAAA, AAAA-MM ou AAAA-MM-JJ")
    c.add_argument("--aucune", action="store_true", help="ce n'est plus une ligne qui part d'une autre")
    c.add_argument("--auteur", default="Claude")
    c = ajouter("retyper", "changer le type d'un lien (ou de tous les liens d'un type) en gardant dates et sources")
    c.add_argument("liens", nargs="+", metavar="SOURCE ANCIEN CIBLE NOUVEAU | ANCIEN NOUVEAU",
                   help="un lien : SOURCE ANCIEN CIBLE NOUVEAU ; tous les liens d'un type (filtre possible) : "
                        "ANCIEN NOUVEAU ; « ~code » ou libellé inverse pour NOUVEAU : le lien est aussi retourné")
    c.add_argument("--auteur", default="Claude")
    _options_masse(c)
    for nom, aide in (("supprimer", "mettre une fiche à la corbeille (restaurable), ou toutes celles d'un filtre"),
                      ("restaurer", "sortir une fiche de la corbeille")):
        c = ajouter(nom, aide)
        c.add_argument("objet", nargs="?" if nom == "supprimer" else None,
                       help="la fiche" + (" ; sans : les fiches du filtre (--type, --classe…)"
                                          if nom == "supprimer" else ""))
        c.add_argument("--auteur", default="Claude")
        if nom == "supprimer":
            _options_masse(c)
    ajouter("corbeille", "fiches supprimées")
    c = ajouter("joindre", "joindre un fichier (image, carte…) à une fiche, ou un jeu de données "
                           "(CSV, TSV, TAB) à une source")
    c.add_argument("objet")
    c.add_argument("fichier", help="chemin du fichier sur le disque")
    c.add_argument("--legende", help="légende (par défaut : le nom du fichier)")
    c.add_argument("--auteur", default="Claude")
    c = ajouter("detacher", "retirer un fichier joint d'une fiche")
    c.add_argument("objet")
    c.add_argument("chemin", help="tel que « lire » l'affiche (fichier:ab/…)")
    c.add_argument("--auteur", default="Claude")
    c = ajouter("symetriser", "rendre symétrique un lien rangé à sens unique (Géographie:Parallèles…)")
    c.add_argument("lien", help="code du type de lien")
    c.add_argument("--appliquer", action="store_true", help="convertir (sinon : seulement compter)")
    c.add_argument("--auteur", default="Claude")
    ajouter("reciproques", "fiches liées dans les deux sens par un lien qui ne va que dans un sens (Membres…)")
    ajouter("recalculer", "recalculer les liens calculés (lieu de naissance, lieu de mort…)").add_argument(
        "--auteur", default="Claude")
    c = ajouter("titrer-sources", "sources web nommées par leur adresse : titre lisible déduit de l'adresse")
    c.add_argument("--appliquer", action="store_true", help="renommer (sinon : seulement montrer)")
    c.add_argument("--auteur", default="Claude")
    c = ajouter("modele", "modèle d'un type : liens obligatoires, facultatifs, interdits, et fiches en défaut")
    c.add_argument("type", nargs="?", help="code du type (Faction, Archipel…)")
    c.add_argument("--regle", action="append", default=[], metavar="LIEN=REGLE",
                   help="poser une règle : obligatoire, facultatif, interdit ou herite ; « ~code » = lien entrant")
    c.add_argument("--au-plus", action="append", default=[], metavar="PROPRIETE=N",
                   help="limiter le nombre de fois qu'une fiche peut avoir la propriété (ex. « Personnages:Naissance=1 ») ; "
                        "« herite » : plus de limite propre")
    c.add_argument("--au-moins", action="append", default=[], metavar="PROPRIETE=N",
                   help="au moins N fois : 0 = facultatif, 1 = obligatoire, 2 ou plus ; « herite » : plus de minimum propre")
    c.add_argument("--deduire", action="store_true",
                   help="règles de départ déduites des fiches (types racines sans règle) ; --appliquer pour les poser")
    c.add_argument("--appliquer", action="store_true")
    c.add_argument("--tout", action="store_true", help="montrer aussi les liens jamais utilisés")
    c.add_argument("--nouveau", metavar="NOM", help="créer un modèle (sous TYPE s'il est donné)")
    c.add_argument("--deplacer", metavar="PARENT", help="ranger le modèle TYPE sous PARENT (« racine » : à la racine)")
    c.add_argument("--reprendre-axe", metavar="AXE",
                   help="les termes de l'axe deviennent des sous-modèles de TYPE, et leurs fiches y passent "
                        "(bilan ; --appliquer pour le faire)")
    c.add_argument("--remplace", default="", metavar="T1,T2",
                   help="avec --reprendre-axe : modèles dont les fiches peuvent aussi passer dans un sous-modèle")
    c.add_argument("--sauf", default="", metavar="TERME,…", help="avec --reprendre-axe : termes gardés en classement")
    c.add_argument("--fondre", default="", metavar="M1,M2",
                   help="fondre ces modèles dans TYPE (créé au besoin ; peut être l'un d'eux) : chaque fiche garde son "
                        "ancien modèle en classement (axe « Sorte ») ; aperçu, puis --appliquer")
    c.add_argument("--sous", metavar="PARENT", help="avec --fondre : parent de TYPE s'il est créé (défaut : leur "
                   "parent commun)")
    c.add_argument("--axe", default="sorte", help="avec --fondre : axe du classement qui garde l'ancien modèle")
    c.add_argument("--forcer", action="store_true", help="avec --fondre : même si des règles se perdent")
    c.add_argument("--journal", default=str(RACINE / "journaux-corrections"), metavar="DOSSIER",
                   help="avec --fondre : dossier du journal TSV ; « - » : pas de journal")
    c.add_argument("--encart", metavar="P1,P2",
                   help="propriétés de l'encart, dans l'ordre (« axe:univers », « ~code », « sorte:periode »…) ; "
                        "« herite » : reprendre l'encart du modèle parent")
    c.add_argument("--auteur", default="Claude")
    ajouter("calendriers", "calendriers déclarés et univers qui les utilisent")
    c = ajouter("calendrier", "créer ou modifier un calendrier, le donner à des univers")
    c.add_argument("nom")
    c.add_argument("--definition", help="définition JSON (voir omnipotent/calendriers.py)")
    c.add_argument("--definition-fichier", help="définition JSON lue dans un fichier")
    c.add_argument("--pour", action="append", default=[], metavar="UNIVERS", help="univers qui l'utilise (répétable)")
    c.add_argument("--par-defaut", action="store_true", help="calendrier par défaut de ces univers")
    c.add_argument("--auteur", default="Claude")
    c = ajouter("date", "une date dans tous les calendriers (ceux d'une fiche avec --fiche)")
    c.add_argument("date", help="AAAA[-MM[-JJ]], ou dans un calendrier : « Julien:1917-10-25 »")
    c.add_argument("--fiche", help="seulement les calendriers de cette fiche")
    c = ajouter("divergence", "fiches qui existaient à la divergence d'une ligne temporelle (calculé par les dates), "
                "comparées au tag « Divergence : … »")
    c.add_argument("ligne", nargs="?", help="ligne temporelle (ex. Thanarchy) ; sans : les lignes connues")


def _options_masse(c: argparse.ArgumentParser, filtre: bool = True) -> None:
    """Options communes des corrections en masse : aperçu ou --appliquer, journal, et le filtre des fiches."""
    c.add_argument("--appliquer", action="store_true", help="écrire (sinon : aperçu, rien n'est écrit)")
    c.add_argument("--exemples", type=int, default=5, metavar="N", help="noms de fiches montrés (défaut : 5)")
    c.add_argument("--journal", default=str(RACINE / "journaux-corrections"), metavar="DOSSIER",
                   help="dossier du journal TSV (une ligne par changement) ; « - » : pas de journal")
    if filtre:
        g = c.add_argument_group("filtre (fiches visées ; pour les liens : la fiche qui porte le lien)")
        g.add_argument("--type", dest="types", action="append", default=[], metavar="CODE",
                       help="type, sous-types compris (répétable)")
        g.add_argument("--classe", dest="classes", action="append", default=[], metavar="AXE:TERME",
                       help="classée ainsi (répétable : toutes)")
        g.add_argument("--sauf-classe", dest="sauf_classes", action="append", default=[], metavar="AXE:TERME")
        g.add_argument("--nom-contient", metavar="TEXTE",
                       help="un des noms contient ce texte (majuscules indifférentes)")
        g.add_argument("--ids", metavar="FICHIER",
                       help="identifiants, un par ligne (ou 1re colonne d'un TSV, ex. un journal)")
        g.add_argument("--vides", action="store_true", help="ni note, ni champ, ni lien")


def _filtre_de(a):
    from omnipotent import masse
    return masse.Filtre(a.types, a.classes, a.sauf_classes, a.nom_contient,
                        masse.lire_ids(a.ids) if a.ids else None, a.vides)


COMMANDES_MASSE = {"fusionner", "pointer-citations"}


def _commandes_masse(sous) -> None:
    """Corrections en masse (omnipotent/masse.py) : options communes, puis celles de chaque commande."""
    def ajouter(nom: str, aide: str, filtre: bool = True) -> argparse.ArgumentParser:
        c = sous.add_parser(nom, help=aide)
        c.add_argument("--auteur", default="Claude")
        c.add_argument("--json", action="store_true", help="bilan en JSON")
        _options_masse(c, filtre)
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


def _masse(a) -> int:
    from datetime import datetime

    from omnipotent import masse
    if not Path(a.base).exists():
        raise ed.ErreurEdition(f"pas de base {a.base} : lancer d'abord « recuperer »")
    e = ed.Edition(ouvrir(a.base), a.auteur)
    f = None
    if a.commande not in ("fusionner", "pointer-citations", "modele"):
        f = _filtre_de(a)
    if a.commande == "modifier" and a.dater_pages_notion:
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
        b = masse.modifier(e, f, a.classer, a.declasser, a.etat, a.nouveau_type, _champs(a), a.retirer_champ,
                           a.ajout_note, a.sources, a.extrait, a.creer_champ, a.statut, a.appliquer)
    elif a.commande == "supprimer":
        b = masse.supprimer(e, f, a.appliquer)
    elif a.commande == "retyper":
        b = masse.retyper_liens(e, a.liens[0], a.liens[1], f, a.appliquer)
    elif a.commande == "delier":
        lien = a.liens[0] if a.liens else None
        if a.si or a.doublons:
            if a.si and a.doublons:
                raise ed.ErreurEdition("--si ou --doublons, pas les deux")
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
        f = _filtre_de(a)
        b = masse.pointer_citations(e, a.source, [Path(a.donnees) / fichiers.DOSSIER], a.colonne, a.cle, a.dates,
                                    a.repli, masse.lire_correspondances(a.correspondances)
                                    if a.correspondances else None, a.remplacer, f, a.appliquer, a.fichier)
    elif a.commande == "modele":
        anciens = [x.strip() for x in a.fondre.split(",") if x.strip()]
        if not a.type:
            raise ed.ErreurEdition("modele CIBLE --fondre M1,M2 : donner le modèle qui les reçoit")
        b = masse.fondre_modeles(e, anciens, a.type, a.sous, a.axe, a.forcer, a.appliquer)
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


def _note(a) -> str | None:
    if a.note_fichier:
        return Path(a.note_fichier).read_text(encoding="utf-8")
    if a.note == "-":
        return sys.stdin.read()
    return a.note


def _champs(a) -> dict[str, str]:
    res = {}
    for x in a.champ:
        if "=" not in x:
            raise ed.ErreurEdition(f"--champ attend CODE=VALEUR, reçu « {x} »")
        code, valeur = x.split("=", 1)
        res[code.strip()] = valeur.strip()
    return res


def _modele(cx, a) -> tuple[object, str]:
    from omnipotent import modeles

    if a.deduire:
        sortie = ed.Edition(cx, a.auteur).deduire_regles(a.appliquer)
        lignes = [f"{t} : {sum(r == 'facultatif' for r in regles.values())} liens facultatifs, "
                  f"{sum(r == 'interdit' for r in regles.values())} interdits" for t, regles in sortie.items()]
        fin = "règles posées." if a.appliquer else "rien n'est posé (relancer avec --appliquer)."
        return sortie, "\n".join(lignes + [f"{len(sortie)} types racines : {fin}"])
    if a.nouveau:
        o = ed.Edition(cx, a.auteur).creer_modele(a.nouveau, a.type)
        return {"id": o}, f"Modèle « {a.nouveau} » créé" + (f" sous {a.type}." if a.type else " (racine).")
    if a.reprendre_axe:
        if not a.type:
            raise ed.ErreurEdition("préciser le modèle parent (ex. : modele Événement --reprendre-axe sorte)")
        liste = lambda x: [y.strip() for y in x.split(",") if y.strip()]
        b = ed.Edition(cx, a.auteur).reprendre_axe(a.reprendre_axe, a.type, liste(a.remplace), liste(a.sauf),
                                                   a.appliquer)
        lignes = [f"Axe « {b['axe']} » → sous-modèles de {b['sous']}",
                  f"{len(b['modeles_crees'])} modèles à créer : " + ", ".join(
                      f"{m['modele']}" + (f" (sous {m['parent']})" if m["parent"] != b["sous"] else "")
                      for m in b["modeles_crees"]),
                  f"{b['total_deplacees']} fiches changent de modèle : " + ", ".join(
                      f"{k} {n}" for k, n in b["fiches_deplacees"].items()),
                  f"{b['total_plusieurs_termes']} fiches gardées (plusieurs termes) : "
                  + ", ".join(b["plusieurs_termes"][:10]),
                  f"{b['total_durables_sans_fin']} fiches gardées (durent sans date de fin) : "
                  + ", ".join(b["durables_sans_fin"][:10]),
                  "Gardées car d'un autre modèle : " + (", ".join(f"{k} {n}" for k, n in b["autres_modeles"].items())
                                                       or "aucune"),
                  "Termes gardés en classement : " + (", ".join(f"{k} {n}" for k, n in b["termes_gardes"].items())
                                                      or "aucun"),
                  "Fait." if a.appliquer else "Rien n'est écrit (relancer avec --appliquer)."]
        return b, "\n".join(lignes)
    if not a.type:
        raise ed.ErreurEdition("préciser le type (ou --deduire)")
    if a.deplacer:
        parent = None if a.deplacer.casefold() == "racine" else a.deplacer
        ed.Edition(cx, a.auteur).deplacer_modele(a.type, parent)
    if a.regle:
        regles = {}
        for x in a.regle:
            if "=" not in x:
                raise ed.ErreurEdition(f"--regle attend LIEN=REGLE, reçu « {x} »")
            lien, regle = (y.strip() for y in x.rsplit("=", 1))
            regles[lien] = None if regle in ("herite", "hérité", "héritée") else regle
        ed.Edition(cx, a.auteur).regler_liens(a.type, regles)
    def bornes(valeurs: list[str], option: str) -> dict:
        res = {}
        for x in valeurs:
            cle, _, n = (y.strip() for y in x.rpartition("="))
            if not cle:
                raise ed.ErreurEdition(f"{option} attend PROPRIETE=N, reçu « {x} »")
            if n in ("herite", "hérité", "hérite"):
                res[cle] = None
            elif n.isdigit():
                res[cle] = int(n)
            else:
                raise ed.ErreurEdition(f"{option} : « {n} » n'est pas un nombre entier")
        return res

    if a.au_plus or a.au_moins:
        ed.Edition(cx, a.auteur).limiter(a.type, bornes(a.au_plus, "--au-plus"), bornes(a.au_moins, "--au-moins"))
    if a.encart is not None:
        herite = a.encart.strip() in ("herite", "hérité", "hérite")
        cles = None if herite else [x.strip() for x in a.encart.split(",") if x.strip()]
        ed.Edition(cx, a.auteur).regler_encart(a.type, cles)
    try:
        m = modeles.modele(cx, a.type)
    except modeles.ErreurModele as e:
        raise ed.ErreurEdition(str(e)) from None
    lignes = [f"Modèle de {m['type']}" + (f" (hérite de {m['parent']})" if m["parent"] else "")
              + f" : {m['fiches']} fiches, {m['regles_en_defaut']} règles non respectées ({m['defauts']} défauts)"]
    for x in m["liens"]:
        if not (a.tout or x["fiches"] or x["propre"] or x["regle"] != "facultatif" or x.get("maximum")):
            continue
        origine = "posée ici" if x["propre"] else f"héritée de {x['herite_de']}" if x["herite_de"] else "par défaut"
        lignes.append(f"{x['lien']} « {x['libelle']} » : {x['regle']} ({origine})"
                      + (f", au moins {x['minimum']}" if x.get("minimum", 0) > 1 else "")
                      + (f", au plus {x['maximum']}" if x.get("maximum") else "") + f" — {x['fiches']} fiches"
                      + (f", {x['defauts']} EN DÉFAUT" if x["defauts"] else "")
                      + (f" (dont {x['trop']} au-delà de la limite)" if x.get("trop") else "")
                      + (f" (dont {x['trop_peu']} sous le minimum)" if x.get("trop_peu") else ""))
    enc = m["encart"]
    lignes.append("Encart" + (f" (hérité de {enc['herite_de']})" if enc["herite_de"] else "") + " : "
                  + (", ".join(f"{x['libelle']} [{x['cle']}]" for x in enc["lignes"]) or "vide"))
    return m, "\n".join(lignes)


def _edition(a) -> int:
    if not Path(a.base).exists():
        raise ed.ErreurEdition(f"pas de base {a.base} : lancer d'abord « recuperer »")
    cx = ouvrir(a.base)
    sortie = None
    texte = None
    if a.commande == "chercher":
        sortie = ed.chercher(cx, a.texte, a.type, a.limite)
        texte = "\n".join(f"{r['id']}  [{r['type']}] {r['nom']}" for r in sortie) or "Aucun résultat."
    elif a.commande == "lire":
        sortie = ed.fiche(cx, ed.resoudre(cx, a.objet), None if a.tout else 50)
        texte = ed.fiche_en_texte(sortie)
    elif a.commande == "types":
        sortie = ed.lister_types(cx)
        texte = "\n".join(f"{t['code']}" + (f" (sous-type de {t['parent']})" if t["parent"] else "")
                          + f" : {t['objets']}" for t in sortie)
    elif a.commande == "champs":
        sortie = ed.lister_champs(cx, a.type)
        texte = "\n".join(f"{c['code']} ({c['nature']}, déclaré sur {c['type']})" for c in sortie)
    elif a.commande == "types-relation":
        sortie = ed.lister_types_relation(cx, a.pour)
        texte = "\n".join(f"{t['code']} : « {t['libelle']} »"
                          + (f" / inverse « {t['libelle_inverse']} »" if t["libelle_inverse"] else "")
                          + (" (symétrique)" if t["symetrique"] else "") + f" — {t['usages']} liens"
                          for t in sortie if t["usages"] or not a.pour)
    elif a.commande == "reciproques":
        sortie = ed.reciproques(cx)
        texte = "\n".join(f"{p['libelle']} : « {p['a']['nom']} » ↔ « {p['b']['nom']} »  ({p['a']['id']} {p['b']['id']})"
                          for p in sortie) + f"\n{len(sortie)} paire(s) à corriger." if sortie else "Aucune paire à corriger."
    elif a.commande == "termes":
        if a.axe:
            sortie = ed.lister_termes(cx, a.axe)
            texte = "\n".join(sortie) or "Aucun terme (liste des axes : « termes » sans argument)."
        else:
            sortie = [dict(r) for r in cx.execute("SELECT code, libelle FROM axe ORDER BY code")]
            texte = "\n".join(f"{x['code']} : {x['libelle']}" for x in sortie)
    elif a.commande == "corbeille":
        sortie = ed.corbeille(cx)
        texte = "\n".join(f"{r['supprime_le']}  {r['id']}  [{r['type']}] {r['nom']}" for r in sortie) or "Corbeille vide."
    elif a.commande == "calendriers":
        sortie = cal.lister(cx)
        texte = "\n".join(f"{c['nom']}" + (f" : {', '.join(c['univers'])}" if c["univers"] else " (aucun univers)")
                          for c in sortie) or "Aucun calendrier déclaré (le grégorien sert partout)."
    elif a.commande == "divergence":
        from omnipotent import divergence as dv
        if not a.ligne:
            sortie = dv.lignes(cx)
            texte = "\n".join(f"{li['libelle']} : part de {li['parente']} le {li['date'] or '? (date inconnue)'}"
                              for li in sortie) or "Aucune ligne temporelle ne part d'une autre."
        else:
            sortie = dv.comparer_au_tag(cx, a.ligne)
            if sortie["date"] is None:
                lignes = [f"{sortie['ligne']} : date de divergence inconnue, rien ne peut être calculé."]
            else:
                compte = {}
                for v in dv.etats(cx, sortie["ligne"]).values():
                    compte[v] = compte.get(v, 0) + 1
                sortie["calcul"] = compte
                lignes = [f"{sortie['ligne']} (divergence le {sortie['date']}) : " + ", ".join(
                    f"{n} {k}" for k, n in sorted(compte.items()))]
            if sortie["tag"]:
                lignes.append(f"Tag « {sortie['tag']} » : {sortie['tagues']} fiches, dont "
                              f"{len(sortie['non_reproduits'])} que le calcul ne retrouve pas :")
                lignes += [f"  {x['calcul']} · [{x['type']}] {x['nom']}  {x['id']}" for x in sortie["non_reproduits"]]
                if sortie["en_plus"]:
                    lignes.append("Calculées « oui » sans le tag : " + ", ".join(
                        f"{n} {t}" for t, n in sortie["en_plus"].items()))
            texte = "\n".join(lignes)
    elif a.commande == "date":
        try:
            secondes, precision = cal.lire_date(cx, a.date)
            liste = (cal.de_la_fiche(cx, ed.resoudre(cx, a.fiche)) if a.fiche else
                     [cal.trouver(cx, c["nom"])[1] for c in cal.lister(cx)])
            if not a.fiche and not any(c.nom.casefold() in ("grégorien", "gregorien") for c in liste):
                liste.insert(0, cal.gregorien())  # le grégorien intégré, s'il n'est pas déclaré
        except ValueError as e:
            raise ed.ErreurEdition(str(e)) from None
        sortie = [{"calendrier": c.nom, "texte": c.afficher(secondes, precision)} for c in liste]
        texte = "\n".join(f"{x['calendrier']} : {x['texte']}" for x in sortie)
    elif a.commande == "symetriser":
        sortie = ed.Edition(cx, a.auteur).symetriser(a.lien, a.appliquer)
        texte = (f"{sortie['lien']} : {sortie['doublons_retires']} liens en double retirés, "
                 f"{sortie['liens_retournes']} retournés, {sortie['fiches']} fiches"
                 + ("" if a.appliquer else " (rien n'est fait : relancer avec --appliquer)"))
    elif a.commande == "modele":
        sortie, texte = _modele(cx, a)
    elif a.commande == "historique":
        sortie = ed.historique(cx, ed.resoudre(cx, a.objet), a.limite)
        texte = "\n".join(f"{h['le']} {h['auteur']} : {h['resume']}" for h in sortie)
    else:
        e = ed.Edition(cx, a.auteur)
        if a.commande == "creer":
            o = e.creer(a.type, a.nom, _note(a), _champs(a), a.classer, a.sources, a.extrait,
                        a.etat or "validée", a.creer_champ)
            texte = f"Créé : {o}"
        elif a.commande == "modifier":
            if a.dater_pages_notion:
                raise ed.ErreurEdition("--dater-pages-notion se donne sans fiche (toutes les fiches, ou celles du "
                                       "filtre)")
            o = e.modifier(a.objet, nom=a.nom, alias=a.alias, retirer_alias=a.retirer_alias, note=_note(a),
                           ajout_note=a.ajout_note, champs=_champs(a), retirer_champs=a.retirer_champ,
                           classer=a.classer, declasser=a.declasser, etat=a.etat, type_code=a.nouveau_type,
                           sources=a.sources, extrait=a.extrait, creer_champ=a.creer_champ, statut=a.statut)
            texte = f"Modifié : {o}"
        elif a.commande == "titrer-sources":
            sortie = e.titrer_sources(a.appliquer)
            lignes = [f"{r['avant']}  →  {r['apres']}" for r in sortie[:30]]
            if len(sortie) > 30:
                lignes.append(f"… et {len(sortie) - 30} autres")
            verbe = "renommées" if a.appliquer else "à renommer (relancer avec --appliquer)"
            texte = "\n".join(lignes + [f"{len(sortie)} sources {verbe}."])
            print(json.dumps(sortie, ensure_ascii=False, indent=1) if a.json else texte)
            return 0
        elif a.commande == "supprimer":
            o = e.supprimer(a.objet)
            texte = f"Mis à la corbeille : {o} (« restaurer » pour annuler)"
        elif a.commande == "restaurer":
            o = e.restaurer(a.objet)
            texte = f"Restauré : {o}"
        elif a.commande == "joindre":
            from omnipotent import fichiers
            source = Path(a.fichier)
            if not source.is_file():
                raise ed.ErreurEdition(f"fichier introuvable : {source}")
            try:
                chemin = fichiers.ranger(Path(a.donnees) / fichiers.DOSSIER, source.read_bytes(), source.name,
                                         tableaux=True)
            except fichiers.ErreurFichier as err:
                raise ed.ErreurEdition(str(err)) from None
            o = e.joindre(a.objet, chemin, source.name, a.legende)
            texte = (f"Jeu de données joint (ses citations désignent une ligne par « colonne=valeur ») : "
                     f"fichier:{chemin}" if fichiers.est_tableau(source.name)
                     else f"Image jointe (affichée dans l'encart) : fichier:{chemin}")
        elif a.commande == "detacher":
            o = e.detacher(a.objet, a.chemin.removeprefix("fichier:"))
            texte = f"Fichier retiré (sur {o})"
        elif a.commande == "recalculer":
            n = e.recalculer()
            print(json.dumps({"fiches_changees": n}) if a.json else
                  f"Liens calculés : {n} fiche(s) changée(s)." if n else "Liens calculés : tout était déjà juste.")
            return 0
        elif a.commande == "calendrier":
            texte_def = Path(a.definition_fichier).read_text(encoding="utf-8") if a.definition_fichier else a.definition
            try:
                definition = json.loads(texte_def) if texte_def else None
            except ValueError as err:
                raise ed.ErreurEdition(f"--definition : JSON illisible ({err})") from None
            o = e.calendrier(a.nom, definition, a.pour, a.par_defaut)
            texte = f"Calendrier enregistré : {o}"
        elif a.commande == "type-lien":
            from omnipotent import masse
            if a.supprimer:
                if a.creer or a.libelle or a.inverse or a.symetrique or a.sans_reciproque or a.role:
                    raise ed.ErreurEdition("--supprimer s'emploie seul")
                r = e.supprimer_type_relation(a.code)
                o = r["id"]
                texte = f"Type de lien retiré du catalogue : {o}" + (
                    f" ({r['regles']} règle(s) de modèles retirée(s))" if r["regles"] else "") + " (à envoyer)"
            elif a.creer:
                if a.libelle:
                    raise ed.ErreurEdition("--creer donne déjà le nom vu depuis la source (pas de --libelle)")
                o = e.creer_type_relation(a.code, a.creer, a.inverse, a.symetrique, a.sans_reciproque, a.role)
                texte = f"Type de lien créé : {o} (catalogue : à envoyer)"
            else:
                if a.symetrique or a.sans_reciproque or a.role:
                    raise ed.ErreurEdition("--symetrique, --sans-reciproque et --role : seulement avec --creer")
                if not (a.libelle or a.inverse):
                    raise ed.ErreurEdition("rien à changer : --libelle, --inverse (ou --creer LIBELLE pour le créer)")
                b = masse.renommer_type_lien(e, a.code, a.libelle, a.inverse, appliquer=True)
                o, texte = a.code, b.resume(0)
        elif a.commande == "nouveau-champ":
            o = e.creer_champ(a.type, a.code, a.nature)
            texte = f"Champ créé : {o} (catalogue : à envoyer)"
        elif a.commande == "terme" and a.creer:
            if a.renommer is not None:
                raise ed.ErreurEdition("--creer et --renommer : créer directement le terme sous son nom")
            o = e.creer_terme(a.axe, a.terme, a.parent, a.definition, a.nouvel_axe)
            texte = f"Terme créé : {o} (catalogue : à envoyer)"
        elif a.commande == "terme":
            if a.nouvel_axe:
                raise ed.ErreurEdition("--nouvel-axe : seulement avec --creer")
            if a.renommer is None and a.parent is None and a.definition is None:
                raise ed.ErreurEdition("rien à changer : --renommer, --parent ou --definition")
            o = e.modifier_terme(a.axe, a.terme, a.renommer, a.parent, a.definition)
            texte = f"Terme modifié : {o} (catalogue : à envoyer)"
        elif a.commande == "ligne":
            if a.parente is None and a.divergence is None and not a.aucune:
                raise ed.ErreurEdition("rien à changer : --parente, --divergence ou --aucune")
            o = e.regler_ligne(a.univers, a.parente, a.divergence, a.aucune)
            texte = f"Ligne temporelle réglée : {a.univers.strip()} (fiche {o})"
        elif a.commande == "retyper":
            fiches = e.retyper(a.source, a.ancien, a.cible, a.nouveau)
            o = fiches[-1]
            texte = "Lien changé (fiches : " + ", ".join(fiches) + ")"
        elif a.commande == "citation":
            o = e.modifier_citation(a.objet, a.rang, a.ajout_commentaire,
                                    **{k: getattr(a, k) for k in ed.Edition.CHAMPS_CITATION})
            texte = f"Citation n° {a.rang} modifiée (sur {o})"
        elif a.commande == "lier":
            o = e.lier(a.source, a.relation, a.cible, a.sources, a.extrait)
            texte = f"Lien ajouté (sur {o})"
        else:
            o = e.delier(a.source, a.relation, a.cible)
            texte = f"Lien retiré (sur {o})"
        sortie = {"id": o}
    print(json.dumps(sortie, ensure_ascii=False, indent=1) if a.json else texte)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        traceback.print_exc()  # dans omnipotent.log quand il n'y a pas de fenêtre
        raise
