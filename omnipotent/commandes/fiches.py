"""Commandes d'écriture sur les fiches : créer, modifier, citations, corbeille, fichiers joints, liens calculés, titres des sources."""

import argparse
import json
from pathlib import Path

from omnipotent import edition as ed
from omnipotent.commandes.communs import champs, lignes_de, note, options_masse, parseur

COMMANDES = {'creer', 'modifier', 'citation', 'supprimer', 'restaurer', 'joindre', 'detacher', 'recalculer', 'titrer-sources',
             'charger-sources'}

AIDE_LOT = ("sans fiche : créer et modifier d'un coup toutes les fiches décrites dans ce fichier JSON, avec leurs liens et "
            "leurs citations (forme : omnipotent/lot.py) ; aperçu, puis --appliquer")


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
    c.add_argument("type", nargs="?")
    c.add_argument("nom", nargs="?")
    contenu(c)
    c.add_argument("--fichier", dest="fichier_lot", metavar="LOT", help=AIDE_LOT)
    options_masse(c, filtre=False)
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
    c.add_argument("--ranger-citations", action="store_true",
                   help="sans fiche : ranger les anciennes citations de toute la fiche sur un passage (repères ¹ ² de "
                        "la note) ou sur la propriété qui a la date qu'elles donnent")
    c.add_argument("--ranger-sujets", action="store_true",
                   help="sans fiche : chaque ligne « • Pouvoir : … » de la note devient un sujet « ## Pouvoir » (texte et "
                        "renvois inchangés)")
    c.add_argument("--dater-pages-notion", action="store_true",
                   help="sans fiche : écrire sur la provenance « Export Notion » de chaque fiche (du filtre, ou toutes) "
                        "le jour de création de sa page Notion, lu dans l'identifiant de la page")
    contenu(c)
    c.add_argument("--fichier", dest="fichier_lot", metavar="LOT", help=AIDE_LOT)
    options_masse(c)
    c = ajouter("citation", "ajouter une citation à une fiche ou à une de ses propriétés (--source), ou en changer "
                            "une (numéro) : endroit, extrait, traduction, commentaire, sens ; --retirer")
    c.add_argument("objet")
    c.add_argument("rang", type=int, nargs="?",
                   help="numéro de la citation à changer (1 = la première, comme « lire ») ; sans : en ajouter une")
    c.add_argument("--source", dest="sources", action="append", default=[], metavar="ADRESSE|SOURCE",
                   help="ajouter une citation de cette source : adresse web (même page écrite autrement = même "
                        "source) ou nom de la fiche Source (répétable)")
    c.add_argument("--sur", metavar="PROPRIÉTÉ[=VALEUR]",
                   help="la citation appuie cette propriété de la fiche (« Naissance », « Membre de=Armée "
                        "insurrectionnelle ») et non la fiche entière")
    c.add_argument("--localisation", "--identifiant", dest="localisation", metavar="ENDROIT",
                   help="où chercher dans la source : page, chapitre, case, ligne, adresse précise (vide : l'effacer)")
    for champ in ("extrait", "traduction", "commentaire"):
        c.add_argument(f"--{champ}", help="texte (vide : l'effacer)")
    c.add_argument("--passage", metavar="TEXTE",
                   help="la citation appuie ce passage du texte de la fiche (il reçoit un repère numéroté)")
    c.add_argument("--valeur", metavar="VALEUR",
                   help="avec --sur : ce que la source donne pour cette propriété quand elle dit autre chose (sens "
                        "« contredit » ; la source la plus fiable l'emporte d'office)")
    c.add_argument("--retenir", action="store_true",
                   help="la valeur que donne la citation n° RANG (--sur) devient celle de la fiche")
    c.add_argument("--sens", dest="role", choices=ed.ROLES_CITATION,
                   help="la citation confirme, contredit ou nuance (défaut : confirme)")
    c.add_argument("--ajout-commentaire", help="ajoute ce texte à la fin du commentaire")
    c.add_argument("--retirer", action="store_true", help="retirer la citation n° RANG")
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
    c = ajouter("charger-sources", "télécharger le texte de plusieurs pages (ou PDF) dans un dossier, avec leur titre, leurs "
                                   "auteurs et leur date s'ils sont dits : « sources.json », prêt pour un lot ; rien n'est "
                                   "écrit dans la base")
    c.add_argument("adresses", nargs="*", metavar="ADRESSE")
    c.add_argument("--fichier", metavar="FICHIER", help="adresses, une par ligne (« - » : entrée standard)")
    c.add_argument("--dossier", required=True, help="où écrire les textes et « sources.json » (celui du lot)")
    c = ajouter("titrer-sources", "sources web nommées par leur adresse : titre lisible déduit de l'adresse")
    c.add_argument("--appliquer", action="store_true", help="renommer (sinon : seulement montrer)")
    c.add_argument("--auteur", default="Claude")


def executer(a, cx) -> tuple[object, str] | None:
    e = ed.Edition(cx, getattr(a, "auteur", "Claude"))
    if a.commande == "creer":
        if not a.type or not a.nom:
            raise ed.ErreurEdition("donner le type et le nom de la fiche, ou --fichier LOT")
        if a.appliquer:
            raise ed.ErreurEdition("--appliquer va avec --fichier (une seule fiche est créée tout de suite)")
        o = e.creer(a.type, a.nom, note(a), champs(a), a.classer, a.sources, a.extrait,
                    a.etat or "validée", a.creer_champ)
        texte = f"Créé : {o}"
    elif a.commande == "modifier":
        if a.ranger_citations:
            raise ed.ErreurEdition("--ranger-citations se donne sans fiche (toutes les fiches, ou celles du filtre)")
        if a.ranger_sujets:
            raise ed.ErreurEdition("--ranger-sujets se donne sans fiche (toutes les fiches, ou celles du filtre)")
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
    elif a.commande == "charger-sources":
        from omnipotent import charger_sources
        adresses = [*a.adresses, *lignes_de(a.fichier)]
        if not adresses:
            raise ed.ErreurEdition("donner au moins une adresse, ou --fichier")
        sortie = charger_sources.charger_liste(adresses, a.dossier)
        return sortie, charger_sources.resume(sortie, a.dossier)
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
        sur = f" (propriété « {a.sur} »)" if a.sur else ""
        if a.rang is None:
            if a.retirer:
                raise ed.ErreurEdition("--retirer : donner le numéro de la citation (« lire » les numérote)")
            n = e.citer(a.objet, a.sources, a.extrait, a.sur, a.localisation, a.traduction, a.commentaire, a.role,
                        a.passage, a.valeur)
            o = ed.resoudre(e.cx, a.objet)
            texte = (f"{n} citation(s) ajoutée(s){sur}" if n else f"Rien d'ajouté : citation déjà présente{sur}")
        else:
            if a.sources:
                raise ed.ErreurEdition("--source ajoute une citation : ne pas donner de numéro")
            o = e.modifier_citation(a.objet, a.rang, a.ajout_commentaire, a.sur, a.retirer, a.role, a.retenir,
                                    **{k: getattr(a, k) for k in ed.Edition.CHAMPS_CITATION})
            fait = "retirée" if a.retirer else "retenue" if a.retenir else "modifiée"
            texte = f"Citation n° {a.rang}{sur} {fait} (sur {o})"
    return {"id": o}, texte
