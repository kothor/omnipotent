"""Commandes des catalogues et des modèles : types de lien, champs, termes, lignes temporelles, calendriers, modèles."""

import json
from pathlib import Path

from omnipotent import edition as ed
from omnipotent import familles, proprietes_calculees
from omnipotent.cibles import simple
from omnipotent.commandes.communs import JOURNAUX, parseur
from omnipotent.edition.commun import regroupe

COMMANDES = {'type-lien', 'nouveau-champ', 'terme', 'ligne', 'modele', 'calendrier', 'certitude'}


def ajouter_commandes(sous) -> None:
    def ajouter(nom: str, aide: str, ecriture: bool = False):
        return parseur(sous, nom, aide, ecriture)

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
    c.add_argument("--role", choices=[*ed.ROLES_TEMPS, "aucun"],
                   help="rôle : « debut » = lien vers l'événement qui commence la fiche et la date "
                        "(naissance, début d'un événement prolongé), « fin » = celui qui la termine, « lieu »… ; "
                        "« precedent » = la cible précède la fiche (Hérite de, Scission de), « interlude » = la cible "
                        "l'interrompt : la frise en tire la lignée ; « periode » = l'une des deux est une période de l'autre "
                        "(bande de fond de la frise) ; sur un type existant : change son rôle "
                        "(« aucun » : le retire)")
    c.add_argument("--auteur", default="Claude")
    c = ajouter("nouveau-champ", "créer un champ d'un modèle (catalogue)")
    c.add_argument("type", help="modèle (ses sous-modèles en héritent), ex. « Événement »")
    c.add_argument("code", help="nom du champ, ex. « en cours »")
    c.add_argument("--nature", choices=ed.NATURES_CHAMP, default="texte",
                   help="texte, nombre, date, ou booléen (case à cocher)")
    c.add_argument("--auteur", default="Claude")
    c = ajouter("terme", "créer un terme de classement (--creer), le renommer, le ranger sous un autre, changer sa "
                "définition, ou le retirer s'il ne sert plus (--supprimer) (catalogue)")
    c.add_argument("noms", nargs="+", metavar="[AXE] TERME",
                   help="un tag par son nom seul (« Guerre ») ; ou l'axe puis le terme, ex. « univers \"Univers réels\" »")
    c.add_argument("--creer", action="store_true", help="créer le terme (et l'axe avec --nouvel-axe)")
    c.add_argument("--nouvel-axe", metavar="LIBELLÉ", help="avec --creer : créer l'axe s'il n'existe pas, avec ce nom")
    c.add_argument("--renommer", metavar="NOUVEAU", help="nouveau libellé (les fiches classées le gardent)")
    c.add_argument("--parent", help="terme du même axe qui le regroupe ; « racine » : à la racine")
    c.add_argument("--definition", help="ce que le terme recouvre (vide : aucune)")
    c.add_argument("--supprimer", action="store_true",
                   help="retirer le terme s'il ne sert plus (aucune fiche, aucun sous-terme, aucun modèle)")
    c.add_argument("--avec", action="append", default=[], metavar="TAG=REGLE",
                   help="un terme est un tag : avec quel autre tag il va dans un modèle (obligatoire : le modèle "
                        "reçoit aussi l'autre ; interdit : jamais ensemble ; facultatif ; aucune : plus de règle)")
    c.add_argument("--auteur", default="Claude")
    c = ajouter("ligne", "faire d'un univers une ligne temporelle qui part d'une autre à une date")
    c.add_argument("univers", help="univers (terme de l'axe « univers »), ex. « Eternal Crisis »")
    c.add_argument("--parente", help="ligne dont elle part, ex. « Ligne principale »")
    c.add_argument("--divergence", metavar="DATE", help="date de divergence : AAAA, AAAA-MM ou AAAA-MM-JJ")
    c.add_argument("--aucune", action="store_true", help="ce n'est plus une ligne qui part d'une autre")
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
    c.add_argument("--deplacer", metavar="PARENT", help="ranger le modèle TYPE sous PARENT (« racine » : à la racine) ; "
                   "chez un parent d'une autre famille, avec --famille ; ce qu'il tenait des anciens parents (champs, "
                   "règles, encart) est gardé")
    c.add_argument("--tag", action="append", default=[], metavar="TAG=REGLE",
                   help="tag du modèle, seulement obligatoire (le modèle, ses sous-modèles et toutes leurs fiches "
                        "l'ont) ; « herite » : le retirer ; répétable")
    c.add_argument("--famille", metavar="FAMILLE",
                   help="famille du modèle : Événement (une date), Entité (un début et une fin : événements de début "
                        "et de fin), Article (aucune date) ; seule chose codée en dur d'un modèle ; posée sur un "
                        "modèle racine (ou avec --nouveau, --deplacer), héritée par ses sous-modèles")
    c.add_argument("--renommer-champ", action="append", default=[], metavar="CODE=NOM",
                   help="changer le nom affiché d'un champ du modèle (« début=Début ») ; le code et les valeurs ne "
                        "changent pas ; répétable")
    c.add_argument("--retirer-propriete", action="append", default=[], metavar="CODE",
                   help="le modèle ne déclare plus cette propriété (déclarée sur lui) ; refusé si une fiche y a une "
                        "valeur ; répétable")
    c.add_argument("--calcul", metavar="NOM=RECETTE",
                   help="déclarer une propriété calculée NOM : « ecart » (années entre deux dates), « de-a » (deux "
                        "dates bout à bout), « reprendre » (une valeur d'une fiche liée), « compter » (nombre de "
                        "fiches), « plus-ancien » / « plus-recent » (la fiche à la date la plus ancienne / récente), "
                        "« remonter » (suivre une propriété jusqu'en haut, ou jusqu'au tag de --seulement-tag) ; "
                        "ce qu'elle lit : --entree ; un calcul NOM déjà déclaré sur TYPE est changé (même place "
                        "dans l'encart)")
    c.add_argument("--entree", action="append", default=[], metavar="PROPRIETE",
                   help="avec --calcul : une propriété du modèle par son nom (« Naissance », « Début »), ou un chemin "
                        "« Naissance › Géographie » (« > » marche aussi) ; écart et de … à … : deux --entree ; compter, "
                        "plus-ancien, plus-recent : une ou plus, qui mènent à des fiches")
    c.add_argument("--seulement-tag", action="append", default=[], metavar="TAG",
                   help="avec --calcul compter / plus-ancien / plus-recent : ne garder que les fiches qui ont ce tag "
                        "(répétable : l'un ou l'autre) ; remonter : s'arrêter aux fiches qui l'ont")
    c.add_argument("--retirer-calcul", action="append", default=[], metavar="NOM",
                   help="le modèle ne déclare plus cette propriété calculée (et elle sort de l'encart) ; répétable")
    c.add_argument("--convertir-propriete", metavar="CODE=NATURE",
                   help="la propriété texte CODE devient « choix » (ses valeurs deviennent les options), « choix "
                        "multiple » (valeurs coupées aux virgules) ou « booléen » (Yes / No → case à cocher) ; valeurs "
                        "des fiches réécrites comme les options (bilan ; --appliquer pour le faire)")
    c.add_argument("--fiches-tag", action="append", default=[], metavar="LIEN=TAG,…",
                   help="propriété de lien : les fiches liées doivent avoir l'un de ces tags (le tag d'un modèle couvre "
                        "ses sous-modèles) ; un sous-modèle peut seulement resserrer ; « herite » : celui du parent ; "
                        "répétable")
    c.add_argument("--regroupe", choices=["oui", "non"],
                   help="oui : le modèle racine ne fait que regrouper (Entité au-dessus de Faction, Personnage…) ; "
                        "aucune fiche à lui, et ce qu'est une fiche (nom affiché, recherche, liens proposés) suit sa "
                        "branche")
    c.add_argument("--tags-de-modele", action="store_true",
                   help="donner son tag (même nom, axe Modèle) à chaque modèle qui n'en a pas : il vaut pour le modèle, "
                        "ses héritiers et leurs fiches, et leur est réservé (un nouveau modèle reçoit le sien)")
    c.add_argument("--racines-en-tags", action="store_true",
                   help="plus de racines : chaque racine (axe, sauf Univers) devient un tag du même nom, entraîné "
                        "par ses tags (l'arbre est mis à plat) ; racine vide et tags qui ne classent plus que la "
                        "corbeille supprimés (bilan ; --appliquer pour le faire)")
    c.add_argument("--sans-tag", action="append", default=[], metavar="RACINE",
                   help="avec --racines-en-tags : racine qui ne devient pas un tag (ses tags restent à plat, sans "
                        "l'entraîner) ; répétable")
    c.add_argument("--convertir-liens", action="store_true",
                   help="chaque lien que des fiches utilisent devient une propriété déclarée de son modèle (le plus "
                        "général qui couvre ces fiches, des deux côtés) ; type utilisé sous plusieurs racines coupé "
                        "en un type par racine ; « interdit » écrits retirés (bilan ; --appliquer pour le faire)")
    c.add_argument("--remonter", action="store_true",
                   help="ce que TOUS les sous-modèles directs de TYPE déclarent pareil (propriétés et leurs valeurs, "
                        "liens, nombres, classements, tags, calculs, encart) est déclaré une seule fois sur TYPE, "
                        "dont ils héritent (bilan ; --appliquer pour le faire)")
    c.add_argument("--descendre", action="append", default=[], metavar="PROPRIETE",
                   help="la propriété déclarée sur TYPE ne l'est plus que sur le sous-modèle --vers, avec ses valeurs "
                        "(répétable ; refusé si une fiche hors de --vers y a une valeur ; bilan ; --appliquer pour "
                        "le faire)")
    c.add_argument("--vers", metavar="MODELE", help="avec --descendre : le sous-modèle qui garde la propriété")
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
    c.add_argument("--journal", default=str(JOURNAUX), metavar="DOSSIER",
                   help="avec --fondre : dossier du journal TSV ; « - » : pas de journal")
    c.add_argument("--encart", metavar="P1,P2",
                   help="propriétés de l'encart, dans l'ordre (« axe:univers », « ~code », « sorte:periode »…) ; "
                        "« herite » : reprendre l'encart du modèle parent")
    c.add_argument("--auteur", default="Claude")
    c = ajouter("calendrier", "créer ou modifier un calendrier, le donner à des univers")
    c.add_argument("nom")
    c.add_argument("--definition", help="définition JSON (voir omnipotent/calendriers.py)")
    c.add_argument("--definition-fichier", help="définition JSON lue dans un fichier")
    c.add_argument("--pour", action="append", default=[], metavar="UNIVERS", help="univers qui l'utilise (répétable)")
    c.add_argument("--par-defaut", action="store_true", help="calendrier par défaut de ces univers")
    c.add_argument("--auteur", default="Claude")
    c = ajouter("certitude", "les certitudes d'un sujet (« Certitude : X » sous son titre) : les lister, en créer une "
                "(--creer), la renommer, la définir, la ranger, la retirer (--supprimer) (catalogue)")
    c.add_argument("nom", nargs="?", help="sans nom : la liste, avec le nombre de sujets")
    c.add_argument("--creer", action="store_true")
    c.add_argument("--renommer", metavar="NOUVEAU", help="nouveau nom, aussi dans les sujets qui la portent")
    c.add_argument("--definition", help="ce qu'elle veut dire (vide : aucune)")
    c.add_argument("--place", type=int, metavar="N", help="sa place dans la liste (1 = la plus sûre)")
    c.add_argument("--supprimer", action="store_true", help="la retirer (seulement si aucun sujet ne la porte)")
    c.add_argument("--auteur", default="Claude")


def executer(a, cx) -> tuple[object, str]:
    if a.commande == "modele":
        return _modele(cx, a)
    e = ed.Edition(cx, a.auteur)
    if a.commande == "calendrier":
        texte_def = Path(a.definition_fichier).read_text(encoding="utf-8") if a.definition_fichier else a.definition
        try:
            definition = json.loads(texte_def) if texte_def else None
        except ValueError as err:
            raise ed.ErreurEdition(f"--definition : JSON illisible ({err})") from None
        o = e.calendrier(a.nom, definition, a.pour, a.par_defaut)
        texte = f"Calendrier enregistré : {o}"
    elif a.commande == "certitude":
        return _certitude(e, a)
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
            if a.symetrique or a.sans_reciproque:
                raise ed.ErreurEdition("--symetrique et --sans-reciproque : seulement avec --creer")
            if not (a.libelle or a.inverse or a.role):
                raise ed.ErreurEdition("rien à changer : --libelle, --inverse, --role (ou --creer LIBELLE pour le créer)")
            o, morceaux = a.code, []
            if a.libelle or a.inverse:
                morceaux.append(masse.renommer_type_lien(e, a.code, a.libelle, a.inverse, appliquer=True).resume(0))
            if a.role:
                o = e.role_type_relation(a.code, a.role)
                morceaux.append(f"Rôle de « {a.code} » : {'aucun' if a.role == 'aucun' else a.role} (catalogue : à envoyer)")
            texte = "\n".join(morceaux)
    elif a.commande == "nouveau-champ":
        o = e.creer_champ(a.type, a.code, a.nature)
        texte = f"Champ créé : {o} (catalogue : à envoyer)"
    elif a.commande == "terme" and not _tag_par_nom(cx, a):
        if len(a.noms) > 2:
            raise ed.ErreurEdition("terme : le nom d'un tag seul, ou l'axe puis le terme (mettre un nom de plusieurs "
                                   "mots entre guillemets)")
        if not a.creer:  # tag inconnu
            raise ed.ErreurEdition(f"tag inconnu : « {a.noms[0]} » (créer : « terme \"{a.noms[0]}\" --creer »)")
        if a.renommer is not None or a.parent is not None or a.nouvel_axe or a.avec:
            raise ed.ErreurEdition("un nouveau tag se crée à plat, avec seulement --definition (le reste ensuite)")
        o = e.creer_tag(a.noms[0], a.definition)
        texte = f"Tag créé : {o} (catalogue : à envoyer)"
    elif a.commande == "terme" and a.supprimer:
        if a.creer or a.avec or a.nouvel_axe or a.renommer is not None or a.parent is not None \
                or a.definition is not None:
            raise ed.ErreurEdition("--supprimer s'emploie seul")
        r = e.supprimer_terme(a.axe, a.terme)
        o = r["id"]
        texte = f"Terme retiré : {o}" + (f" ({r['regles']} règle(s) entre tags avec lui)" if r["regles"] else "") \
            + " (catalogue : à envoyer)"
    elif a.commande == "terme" and a.creer:
        if a.renommer is not None:
            raise ed.ErreurEdition("--creer et --renommer : créer directement le terme sous son nom")
        o = e.creer_terme(a.axe, a.terme, a.parent, a.definition, a.nouvel_axe)
        texte = f"Terme créé : {o} (catalogue : à envoyer)"
    elif a.commande == "terme" and a.avec:
        if a.renommer is not None or a.parent is not None or a.definition is not None or a.nouvel_axe:
            raise ed.ErreurEdition("--avec : seul (les autres changements du terme à part)")
        o = e.regler_tag(f"{a.axe}:{a.terme}", _paires(a.avec, "--avec"))
        from omnipotent import tags
        regles = tags.regles_entre(cx).get(o, {})
        texte = (f"Tag « {tags.nom(cx, o)} » : " + (", ".join(f"{r} avec {tags.nom(cx, b)}" for b, r in sorted(
            regles.items(), key=lambda x: tags.nom(cx, x[0]))) or "aucune règle") + " (catalogue : à envoyer)")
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
    return {"id": o}, texte


def _certitude(e, a) -> tuple[object, str]:
    changements = [a.renommer, a.definition, a.place]
    if not a.nom:
        if a.creer or a.supprimer or any(x is not None for x in changements):
            raise ed.ErreurEdition("donner le nom de la certitude")
        portees = {k: len(v) for k, v in ed.sujets_par_certitude(e.cx).items()}
        liste = [{**c, "sujets": portees.pop(c["nom"], 0)} for c in ed.lister_certitudes(e.cx)]
        lignes = [f"{c['ordre']}. {c['nom']} ({c['sujets']} sujets)" + (f" : {c['definition']}" if c["definition"] else "")
                  for c in liste] or ["Aucune certitude (en créer une : « certitude NOM --creer »)."]
        lignes += [f"Hors de la liste : « {k} » ({n} sujets)" for k, n in sorted(portees.items())]
        return {"certitudes": liste, "hors_liste": portees}, "\n".join(lignes)
    if a.supprimer:
        if a.creer or any(x is not None for x in changements):
            raise ed.ErreurEdition("--supprimer s'emploie seul")
        nom = e.supprimer_certitude(a.nom)
        return {"id": nom}, f"Certitude retirée : {nom} (catalogue : à envoyer)"
    if a.creer:
        if a.renommer is not None:
            raise ed.ErreurEdition("--creer et --renommer : la créer directement sous son nom")
        nom = e.creer_certitude(a.nom, a.definition, a.place)
        return {"id": nom}, f"Certitude créée : {nom} (catalogue : à envoyer)"
    if all(x is None for x in changements):
        raise ed.ErreurEdition("rien à changer : --creer, --renommer, --definition, --place ou --supprimer")
    nom, fiches = e.modifier_certitude(a.nom, a.renommer, a.definition, a.place)
    return {"id": nom, "fiches": fiches}, (f"Certitude modifiée : {nom}" + (f" ({fiches} fiche(s) réécrite(s))" if fiches else "")
                                           + " (catalogue : à envoyer)")


def _modele(cx, a) -> tuple[object, str]:
    from omnipotent import modeles

    if a.deduire:
        sortie = ed.Edition(cx, a.auteur).deduire_regles(a.appliquer)
        lignes = [f"{t} : {sum(r == 'facultatif' for r in regles.values())} liens facultatifs, "
                  f"{sum(r == 'interdit' for r in regles.values())} interdits" for t, regles in sortie.items()]
        fin = "règles posées." if a.appliquer else "rien n'est posé (relancer avec --appliquer)."
        return sortie, "\n".join(lignes + [f"{len(sortie)} types racines : {fin}"])
    if a.racines_en_tags:
        b = ed.Edition(cx, a.auteur).racines_en_tags(a.sans_tag, a.appliquer)
        liste = lambda x: ", ".join(x) or "aucune"
        lignes = [(f"Racines devenues tags ({len(b['tags_crees'])}) : {liste(b['tags_crees'])} ; "
                   f"{b['entrainements']} entraînements posés"),
                  f"Mises à plat sans tag : {liste(b['a_plat'])}",
                  (f"Racines vides supprimées : {liste(b['racines_supprimees'])} ; "
                   f"tags qui ne classaient que la corbeille supprimés : {liste(b['tags_supprimes'])}")]
        if b["sautees"]:
            lignes.append("Sautées : " + "; ".join(b["sautees"]))
        lignes.append("Fait." if a.appliquer else "Rien n'est écrit (relancer avec --appliquer).")
        return b, "\n".join(lignes)
    if a.convertir_propriete:
        if not a.type:
            raise ed.ErreurEdition("préciser le modèle (ex. : modele Lieu --convertir-propriete \"Type=choix multiple\")")
        code, egal, nature = a.convertir_propriete.partition("=")
        if not egal:
            raise ed.ErreurEdition(f"--convertir-propriete attend CODE=NATURE, reçu « {a.convertir_propriete} »")
        b = ed.Edition(cx, a.auteur).convertir_propriete(a.type, code.strip(), nature.strip(), a.appliquer)
        lignes = [f"{b['modele']} · « {b['propriete']} » → {b['nature']}"]
        if b["options"]:
            lignes.append(f"{len(b['options'])} options : " + ", ".join(f"{o['option']} ({o['fiches']})" for o in b["options"]))
        lignes.append(f"{len(b['fiches_changees'])} fiches dont la valeur est réécrite"
                      + (" : " + ", ".join(b["fiches_changees"][:10]) if b["fiches_changees"] else ""))
        lignes.append("Fait." if a.appliquer else "Rien n'est écrit (relancer avec --appliquer).")
        return b, "\n".join(lignes)
    if a.convertir_liens:
        b = ed.Edition(cx, a.auteur).convertir_liens(a.appliquer)
        return b, _texte_conversion(b, a.appliquer)
    if a.tags_de_modele:
        crees = ed.Edition(cx, a.auteur).creer_tags_de_modeles()
        return {"crees": crees}, (f"{len(crees)} tags de modèle créés (axe Modèle)." if crees
                                  else "Chaque modèle a déjà son tag.")
    if a.nouveau:
        o = ed.Edition(cx, a.auteur).creer_modele(a.nouveau, a.type, famille=a.famille)
        if a.regroupe:
            ed.Edition(cx, a.auteur).regler_regroupe(a.nouveau, a.regroupe == "oui")
        return {"id": o}, (f"Modèle « {a.nouveau} » créé" + (f" sous {a.type}" if a.type else " (racine)")
                           + f", famille {familles.LIBELLES[familles.famille(cx, o)]}.")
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
    if a.remonter:
        b = ed.Edition(cx, a.auteur).remonter_proprietes(a.type, a.appliquer)
        lignes = [f"Remonté sur {b['modele']} depuis {', '.join(b['sous_modeles'])} :"]
        for cle, titre in (("liens", "liens"), ("champs", "propriétés"), ("classements", "classements"),
                           ("tags", "tags"), ("calculs", "calculs")):
            if b[cle]:
                lignes.append(f"{len(b[cle])} {titre} : " + ", ".join(b[cle]))
        if b["encart"]:
            lignes.append("l'encart (le même partout)")
        lignes.append(f"{b['fiches']} fiches dont une valeur change de propriété (même valeur)")
        lignes.append("Fait." if a.appliquer else "Rien n'est écrit (relancer avec --appliquer).")
        return b, "\n".join(lignes)
    if a.descendre or a.vers:
        if not (a.descendre and a.vers):
            raise ed.ErreurEdition("--descendre PROPRIETE et --vers MODELE vont ensemble")
        b = ed.Edition(cx, a.auteur).descendre_proprietes(a.type, a.descendre, a.vers, a.appliquer)
        return b, "\n".join([f"{len(b['champs'])} propriétés passent de {b['modele']} à {b['vers']} : "
                             + ", ".join(b["champs"]),
                             f"{b['fiches']} fiches dont une valeur change de propriété (même valeur)",
                             "Fait." if a.appliquer else "Rien n'est écrit (relancer avec --appliquer)."])
    if a.deplacer:
        parent = None if a.deplacer.casefold() == "racine" else a.deplacer
        ed.Edition(cx, a.auteur).deplacer_modele(a.type, parent, famille=a.famille)
    elif a.famille:
        ed.Edition(cx, a.auteur).regler_famille(a.type, a.famille)
    if a.regroupe:
        ed.Edition(cx, a.auteur).regler_regroupe(a.type, a.regroupe == "oui")
    if a.tag:
        ed.Edition(cx, a.auteur).regler_tags_modele(a.type, _paires(a.tag, "--tag"))
    for x in a.renommer_champ:
        code, egal, nom = x.partition("=")
        if not egal:
            raise ed.ErreurEdition(f"--renommer-champ attend CODE=NOM, reçu « {x} »")
        ed.Edition(cx, a.auteur).renommer_champ(a.type, code.strip(), nom)
    for code in a.retirer_propriete:
        ed.Edition(cx, a.auteur).retirer_propriete(a.type, code)
    for nom in a.retirer_calcul:
        ed.Edition(cx, a.auteur).retirer_calcul(a.type, nom)
    if a.calcul:
        nom, egal, recette = a.calcul.rpartition("=")
        if not egal:
            raise ed.ErreurEdition(f"--calcul attend NOM=RECETTE, reçu « {a.calcul} »")
        e = ed.Edition(cx, a.auteur)
        tid = ed.resoudre_type(cx, a.type)
        if any(simple(n) == simple(nom) for n in proprietes_calculees.propres(cx, tid).values()):
            e.modifier_calcul(a.type, nom, recette, a.entree, a.seulement_tag)  # déjà déclaré ici : il change
        else:
            e.creer_calcul(a.type, nom, recette, a.entree, a.seulement_tag)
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
    if a.fiches_tag:
        filtres = {}
        for x in a.fiches_tag:
            lien, egal, refs = x.partition("=")
            if not egal or not lien.strip():
                raise ed.ErreurEdition(f"--fiches-tag attend LIEN=TAG,…, reçu « {x} »")
            herite = refs.strip().casefold() in ("herite", "hérité", "hérite")
            filtres[lien.strip()] = None if herite else [y.strip() for y in refs.split(",") if y.strip()]
        ed.Edition(cx, a.auteur).regler_cibles(a.type, filtres)
    if a.encart is not None:
        herite = a.encart.strip() in ("herite", "hérité", "hérite")
        cles = None if herite else [x.strip() for x in a.encart.split(",") if x.strip()]
        ed.Edition(cx, a.auteur).regler_encart(a.type, cles)
    try:
        m = modeles.modele(cx, a.type)
    except modeles.ErreurModele as e:
        raise ed.ErreurEdition(str(e)) from None
    famille = familles.LIBELLES[familles.famille(cx, modeles._type_id(cx, a.type))]
    lignes = [f"Modèle de {m['type']}" + (f" (hérite de {m['parent']})" if m["parent"] else "") + f", famille {famille}"
              + (", ne fait que regrouper" if regroupe(cx, modeles._type_id(cx, a.type)) else "")
              + f" : {m['fiches']} fiches, {m['regles_en_defaut']} règles non respectées ({m['defauts']} défauts)"]
    for x in m["liens"]:
        if not (a.tout or x["fiches"] or x["propre"] or x["regle"] != "facultatif" or x.get("maximum")):
            continue
        origine = f"règle fondamentale de la famille {x['verrouillee']}" if x.get("verrouillee") else \
            "posée ici" if x["propre"] else f"héritée de {x['herite_de']}" if x["herite_de"] else "par défaut"
        lignes.append(f"{x['lien']} « {x['libelle']} » : {x['regle']} ({origine})"
                      + (f", au moins {x['minimum']}" if x.get("minimum", 0) > 1 else "")
                      + (f", au plus {x['maximum']}" if x.get("maximum") else "") + f" — {x['fiches']} fiches"
                      + (f", {x['defauts']} EN DÉFAUT" if x["defauts"] else "")
                      + (f" (dont {x['trop']} au-delà de la limite)" if x.get("trop") else "")
                      + (f" (dont {x['trop_peu']} sous le minimum)" if x.get("trop_peu") else ""))
    from omnipotent import tags
    tags_ = tags.du_modele(cx, modeles._type_id(cx, a.type))
    types_ = modeles._types(cx)
    lignes.append("Tags : " + (", ".join(
        f"{tags.nom(cx, k)} {r}" + (f" (hérité de {types_[ou]['code']})" if ou and ou != modeles._type_id(cx, a.type)
                                    else "" if ou else " (exigé par un autre tag)")
        for k, (r, ou) in sorted(tags_.items(), key=lambda x: tags.nom(cx, x[0]))) or "aucun"))
    enc = m["encart"]
    lignes.append("Encart" + (f" (hérité de {enc['herite_de']})" if enc["herite_de"] else "") + " : "
                  + (", ".join(f"{x['libelle']} [{x['cle']}]" for x in enc["lignes"]) or "vide"))
    return m, "\n".join(lignes)



def _tag_par_nom(cx, a) -> bool:
    """« terme NOM » (Kothor, 18/12 : un tag se désigne par son nom seul) : remplit ``a.axe`` et ``a.terme`` d'après
    le tag de ce nom. « terme AXE TERME » : tels quels. Faux si aucun tag n'a ce nom."""
    from omnipotent import tags
    if len(a.noms) == 2:
        a.axe, a.terme = a.noms
        return True
    if len(a.noms) > 2:
        return False
    tid = tags.par_nom(cx, a.noms[0])
    if not tid:
        return False
    a.axe, a.terme = cx.execute("SELECT a.code, t.libelle FROM terme t JOIN axe a ON a.id = t.axe_id WHERE t.id = ?",
                                (tid,)).fetchone()
    return True


def _paires(valeurs: list[str], option: str) -> dict[str, str | None]:
    """[« tag=regle »…] (tag : son nom seul, ou « axe:terme ») → {tag: regle} (« herite », « aucune » : None)."""
    res = {}
    for x in valeurs:
        if "=" not in x:
            raise ed.ErreurEdition(f"{option} attend TAG=REGLE, reçu « {x} »")
        ref, regle = (y.strip() for y in x.rsplit("=", 1))
        res[ref] = None if regle.casefold() in ("herite", "hérité", "héritée", "aucune") else regle
    return res


def _texte_conversion(b: dict, appliquer: bool) -> str:
    lignes = [(f"Liens coupés par racine : {len(b['coupes'])} types créés, "
               f"{sum(c['liens'] for c in b['coupes'])} liens changent de type ({b['fiches']} fiches)")]
    lignes += [f"  {c['ancien']} → {c['nouveau']} ({c['liens']} lien{'s' if c['liens'] > 1 else ''})"
               for c in b["coupes"]]
    lignes.append(f"« Interdit » retirés : {b['interdits']}")
    sortants = sum(d["sens"] == "sortant" for d in b["declarees"])
    lignes.append(f"Propriétés déclarées : {len(b['declarees'])} ({sortants} sur la fiche qui porte le lien, "
                  f"{len(b['declarees']) - sortants} en face) ; {b['modeles']} modèles touchés")
    lignes += [f"  plus bas : « {p['nom']} » pas sur {p['au_lieu_de']} (nom déjà pris) mais sur "
               f"{', '.join(p['modeles'])}" for p in b["plus_bas"]]
    lignes += [f"  renommée en face : « {r['avant']} » → « {r['apres']} » ({r['lien']})" for r in b["renommees"]]
    lignes += [f"  date « {d['champ']} » de {d['modele']} → « ou date » de {d['lien']}" for d in b.get("dates", [])]
    if b.get("encarts_nettoyes"):
        lignes.append("Encarts sans tags ni univers : " + ", ".join(b["encarts_nettoyes"]))
    if b.get("encarts_herites"):
        lignes.append("Encarts redevenus hérités (copies du parent) : " + ", ".join(b["encarts_herites"]))
    if b.get("completees"):
        lignes.append("Début et fin hérités d'Entité ajoutés : " + ", ".join(
            f"{x['lien']} sur {x['modele']}" for x in b["completees"]))
    if b.get("calculs"):
        lignes.append("Propriétés calculées : " + ", ".join(f"{x['nom']} sur {x['modele']}" for x in b["calculs"]))
    if b.get("recettes"):
        lignes.append("Recette écrite : " + ", ".join(f"{x['nom']} sur {x['modele']} ({x['recette']})"
                                                     for x in b["recettes"]))
    if b.get("visees"):
        lignes.append(f"Modèle visé ajouté ({len(b['visees'])}) : "
                      + ", ".join(f"{x['nom']} sur {x['modele']}" for x in b["visees"][:20]))
    if b.get("valeurs_rangees"):
        lignes.append(f"Valeurs rangées dans le champ de leur modèle : {b['valeurs_rangees']}")
    if b.get("bornees"):
        lignes.append("Début et fin d'une Entité mis à « au plus 1 » : " + ", ".join(
            f"{x['lien']} sur {x['modele']}" for x in b["bornees"]))
    if b.get("ou_date"):
        lignes.append("Début et fin d'une Entité acceptent une date : " + ", ".join(
            f"{x['lien']} sur {x['modele']}" for x in b["ou_date"]))
    if b["conflits"]:
        lignes.append(f"Nom déjà pris, laissées déduites ({len(b['conflits'])}) : " + " ; ".join(
            f"« {c['nom']} » ({c['lien']}) sur {c['modele']}" + (f" (déjà : {c['avec']})" if c["avec"] else "")
            for c in b["conflits"]))
    lignes.append("Fait." if appliquer else "Rien n'est écrit (relancer avec --appliquer).")
    return "\n".join(lignes)
