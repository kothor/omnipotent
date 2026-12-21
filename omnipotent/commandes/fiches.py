"""Commandes d'écriture sur les fiches : créer, modifier, citations, corbeille, fichiers joints, liens calculés, titres des sources."""

import argparse
import json
from pathlib import Path

from omnipotent import edition as ed
from omnipotent.commandes.communs import champs, note, options_masse, parseur

COMMANDES = {'creer', 'modifier', 'citation', 'supprimer', 'restaurer', 'joindre', 'detacher', 'recalculer', 'titrer-sources'}


def ajouter_commandes(sous) -> None:
    def ajouter(nom: str, aide: str, ecriture: bool = False):
        return parseur(sous, nom, aide, ecriture)

    def contenu(c: argparse.ArgumentParser) -> None:
        c.add_argument("--note", help="remplace la note (« - » : lire l'entrée standard)")
        c.add_argument("--note-fichier", help="remplace la note par le contenu d'un fichier")
        c.add_argument("--champ", action="append", default=[], metavar="CODE=VALEUR")
        c.add_argument("--creer-champ", action="store_true", help="déclarer un champ absent du type")
        c.add_argument("--classer", action="append", default=[], metavar="TAG",
                       help="poser un tag (son nom seul) ou un univers (« univers:Nom »)")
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
    c.add_argument("--propriete", action="append", default=[], metavar="NOM=TYPE",
                   help="une seule fiche : lui déclarer sa propre propriété (texte, nombre, date, booléen) ; "
                        "la remplir avec --champ NOM=VALEUR")
    c.add_argument("--retirer-propriete", action="append", default=[], metavar="NOM",
                   help="une seule fiche : retirer sa propriété propre, avec sa valeur")
    c.add_argument("--declasser", action="append", default=[], metavar="TAG")
    c.add_argument("--statut", choices=ed.STATUTS, help="statut canonique (réel, canon, hypothèse, prédiction)")
    c.add_argument("--dater-pages-notion", action="store_true",
                   help="sans fiche : écrire sur la provenance « Export Notion » de chaque fiche (du filtre, ou toutes) "
                        "le jour de création de sa page Notion, lu dans l'identifiant de la page")
    contenu(c)
    options_masse(c)
    c = ajouter("citation", "changer une citation d'une fiche (localisation, extrait, traduction, commentaire)")
    c.add_argument("objet")
    c.add_argument("rang", type=int, help="numéro de la citation dans la fiche (1 = la première, comme « lire »)")
    for champ in ed.Edition.CHAMPS_CITATION:
        c.add_argument(f"--{champ}", help="nouveau texte (vide : l'effacer)")
    c.add_argument("--ajout-commentaire", help="ajoute ce texte à la fin du commentaire")
    c.add_argument("--auteur", default="Claude")
    for nom, aide in (("supprimer", "mettre une fiche à la corbeille (restaurable), ou toutes celles d'un filtre"),
                      ("restaurer", "sortir une fiche de la corbeille")):
        c = ajouter(nom, aide)
        c.add_argument("objet", nargs="?" if nom == "supprimer" else None,
                       help="la fiche" + (" ; sans : les fiches du filtre (--type, --classe…)"
                                          if nom == "supprimer" else ""))
        c.add_argument("--auteur", default="Claude")
        if nom == "supprimer":
            options_masse(c)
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
    ajouter("recalculer", "recalculer les liens calculés (lieu de naissance, lieu de mort…)").add_argument(
        "--auteur", default="Claude")
    c = ajouter("titrer-sources", "sources web nommées par leur adresse : titre lisible déduit de l'adresse")
    c.add_argument("--appliquer", action="store_true", help="renommer (sinon : seulement montrer)")
    c.add_argument("--auteur", default="Claude")


def executer(a, cx) -> tuple[object, str] | None:
    e = ed.Edition(cx, a.auteur)
    if a.commande == "creer":
        o = e.creer(a.type, a.nom, note(a), champs(a), a.classer, a.sources, a.extrait,
                    a.etat or "validée", a.creer_champ)
        texte = f"Créé : {o}"
    elif a.commande == "modifier":
        if a.dater_pages_notion:
            raise ed.ErreurEdition("--dater-pages-notion se donne sans fiche (toutes les fiches, ou celles du "
                                   "filtre)")
        o = e.modifier(a.objet, nom=a.nom, alias=a.alias, retirer_alias=a.retirer_alias, note=note(a),
                       ajout_note=a.ajout_note, champs=champs(a), retirer_champs=a.retirer_champ,
                       classer=a.classer, declasser=a.declasser, etat=a.etat, type_code=a.nouveau_type,
                       sources=a.sources, extrait=a.extrait, creer_champ=a.creer_champ, statut=a.statut,
                       proprietes=[dict(zip(("nom", "type"), (x.strip() for x in p.rsplit("=", 1)), strict=False))
                                   for p in a.propriete],
                       retirer_proprietes=a.retirer_propriete)
        texte = f"Modifié : {o}"
    elif a.commande == "titrer-sources":
        sortie = e.titrer_sources(a.appliquer)
        lignes = [f"{r['avant']}  →  {r['apres']}" for r in sortie[:30]]
        if len(sortie) > 30:
            lignes.append(f"… et {len(sortie) - 30} autres")
        verbe = "renommées" if a.appliquer else "à renommer (relancer avec --appliquer)"
        texte = "\n".join(lignes + [f"{len(sortie)} sources {verbe}."])
        return sortie, texte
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
        return None  # déjà affiché (JSON sur une ligne)
    elif a.commande == "citation":
        o = e.modifier_citation(a.objet, a.rang, a.ajout_commentaire,
                                **{k: getattr(a, k) for k in ed.Edition.CHAMPS_CITATION})
        texte = f"Citation n° {a.rang} modifiée (sur {o})"
    return {"id": o}, texte
