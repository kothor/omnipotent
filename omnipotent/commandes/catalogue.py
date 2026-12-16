"""Commandes des catalogues et des modèles : types de lien, champs, termes, lignes temporelles, calendriers, modèles."""

import json
from pathlib import Path

from omnipotent import edition as ed
from omnipotent import familles
from omnipotent.commandes.communs import JOURNAUX, parseur
from omnipotent.edition.commun import regroupe

COMMANDES = {'type-lien', 'nouveau-champ', 'terme', 'ligne', 'modele', 'calendrier', 'valeur'}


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
    c = ajouter("valeur", "valeurs partagées (Date, Fin, Population…) : la liste, une valeur et les modèles qui "
                "l'ont, en créer une (--creer), changer son nom général (--libelle) (catalogue)")
    c.add_argument("code", nargs="?", help="code de la valeur, ex. « début » (sans : toutes les valeurs)")
    c.add_argument("--creer", choices=(*ed.NATURES_CHAMP, "tags", "calcul"), metavar="TYPE",
                   help="la créer, de ce type : texte, nombre, date, booléen, ou tags (une liste de tags) ; un modèle "
                        "la reçoit ensuite par sa règle (« modele M --regle champ:CODE=facultatif »). « calcul » : "
                        "calculée (--entree, --formule ou --code-calcul) ; elle se montre dans l'encart "
                        "(clé « valeur:CODE »)")
    c.add_argument("--ajouter-tag", action="append", default=[], metavar="AXE:TERME",
                   help="liste de tags : y ajouter ce tag (répétable ; refusé s'il ne va pas avec un tag de la liste)")
    c.add_argument("--retirer-tag", action="append", default=[], metavar="AXE:TERME",
                   help="liste de tags : en retirer ce tag (répétable)")
    c.add_argument("--au-moins", type=int, metavar="N", help="liste de tags : une fiche en choisit au moins N (0 : "
                   "aucun minimum)")
    c.add_argument("--au-plus", metavar="N", help="liste de tags : une fiche en choisit au plus N (∞ : pas de limite)")
    c.add_argument("--entree", action="append", default=[], metavar="NOM=CLE[=SI_ABSENTE]",
                   help="valeur calculée : une entrée, ex. « Naissance=Personnages:Naissance » ; SI_ABSENTE : "
                        "cacher (défaut), remplir, ou texte:… (répétable, dans l'ordre)")
    c.add_argument("--formule", help="valeur calculée : sa formule (voir omnipotent/formules.py)")
    c.add_argument("--code-calcul", metavar="NOM", help="valeur calculée : un calcul écrit dans le programme (âge)")
    c.add_argument("--forme", choices=("auto", "compte"), help="valeur calculée : ce qu'elle montre")
    c.add_argument("--depuis-encarts", action="store_true",
                   help="changer chaque ligne des encarts qui n'est pas une valeur en valeur calculée au même "
                        "affichage (aperçu ; --appliquer pour écrire)")
    c.add_argument("--appliquer", action="store_true", help="avec --depuis-encarts : écrire")
    c.add_argument("--libelle", help="nom général (celui des modèles qui ne lui donnent pas un nom à eux, voir "
                   "« modele M --renommer-champ »)")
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
    c.add_argument("--avec", action="append", default=[], metavar="AXE:TERME=REGLE",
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
    c.add_argument("--tag", action="append", default=[], metavar="AXE:TERME=REGLE",
                   help="tag du modèle : obligatoire (le modèle et toutes ses fiches l'ont), interdit (aucune fiche "
                        "ne peut l'avoir), facultatif ; « herite » : reprendre celle du parent ; répétable")
    c.add_argument("--famille", metavar="FAMILLE",
                   help="famille du modèle : Événement (une date), Entité (un début et une fin : événements de début "
                        "et de fin), Article (aucune date) ; seule chose codée en dur d'un modèle ; posée sur un "
                        "modèle racine (ou avec --nouveau, --deplacer), héritée par ses sous-modèles")
    c.add_argument("--renommer-champ", action="append", default=[], metavar="CODE=NOM",
                   help="changer le nom affiché d'un champ du modèle (« début=Début ») ; le code et les valeurs ne "
                        "changent pas ; répétable")
    c.add_argument("--regroupe", choices=["oui", "non"],
                   help="oui : le modèle racine ne fait que regrouper (Entité au-dessus de Faction, Personnage…) ; "
                        "aucune fiche à lui, et ce qu'est une fiche (nom affiché, recherche, liens proposés) suit sa "
                        "branche")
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
    elif a.commande == "valeur":
        return _valeur(cx, e, a)
    elif a.commande == "nouveau-champ":
        o = e.creer_champ(a.type, a.code, a.nature)
        texte = f"Champ créé : {o} (catalogue : à envoyer)"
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


def _valeur(cx, e, a) -> tuple[object, str]:
    from omnipotent.edition import objets
    if a.depuis_encarts:
        plan = e.encarts_en_valeurs(a.appliquer)
        nouvelles = sorted({p["valeur"] for p in plan if p["nouvelle"]})
        retirees = [f"{p['modele']} : {p['ligne']} ({p['retiree']})" for p in plan if p.get("retiree")]
        plan = [p for p in plan if not p.get("retiree")]
        texte = (f"{len(plan)} lignes d'encart dans {len({p['modele'] for p in plan})} modèles → "
                 f"{len({p['valeur'] for p in plan})} valeurs calculées ({len(nouvelles)} nouvelles : "
                 f"{', '.join(nouvelles[:12])}{'…' if len(nouvelles) > 12 else ''}). "
                 + ("Écrit (catalogue et modèles : à envoyer)." if a.appliquer else "Rien n'est écrit (--appliquer).")
                 + "".join(f"\nLigne retirée (elle ne montrait rien) : {x}" for x in retirees))
        return plan, texte
    calcul = None
    if a.entree or a.formule or a.code_calcul or a.forme:
        entrees = []
        for x in a.entree:
            nom, _, reste = x.partition("=")
            cle, _, absente = reste.partition("=")
            entrees.append({"nom": nom.strip(), "cle": cle.strip(), "absente": absente.strip() or "cacher"})
        avant = {}
        if a.code and not a.creer:  # changer une valeur : ce qui n'est pas donné reste comme avant
            from omnipotent import formules
            try:
                avant = formules.definition(cx, a.code.strip())[1]
            except formules.ErreurFormule as err:
                raise ed.ErreurEdition(str(err)) from None
        calcul = {"entrees": entrees or avant.get("entrees", []), "forme": a.forme or avant.get("forme", "auto")}
        if a.code_calcul or (not a.formule and avant.get("code")):
            calcul["code"] = a.code_calcul or avant["code"]
        else:
            calcul["formule"] = a.formule or avant.get("formule", "")
    if not a.code:
        if a.creer or a.libelle:
            raise ed.ErreurEdition("donner le code de la valeur")
        vals = objets.lister_valeurs(cx)
        return vals, "\n".join(f"{v['libelle']} ({v['code']}) : {v['type']}, {v['modeles']} modèle(s)" for v in vals)
    if a.creer:
        e.creer_valeur(a.code, a.creer, a.libelle, calcul)
        morceau = f"Valeur créée : {a.code.strip()} ({a.creer}) (catalogue : à envoyer)\n"
    elif calcul is not None:
        e.regler_calcul(a.code, calcul, a.libelle)
        morceau = f"Calcul de « {a.code.strip()} » changé (catalogue : à envoyer)\n"
    elif a.libelle:
        e.renommer_valeur(a.code, a.libelle)
        morceau = f"Nom général de « {a.code.strip()} » : {a.libelle.strip()} (catalogue : à envoyer)\n"
    else:
        morceau = ""
    if a.ajouter_tag or a.retirer_tag or a.au_moins is not None or a.au_plus is not None:
        from omnipotent.edition.ecrire_valeurs import INCHANGE
        plus = INCHANGE
        if a.au_plus is not None:
            texte = a.au_plus.strip()
            if texte in ("∞", "", "aucun", "infini"):
                plus = None
            elif texte.isdigit():
                plus = int(texte)
            else:
                raise ed.ErreurEdition(f"--au-plus : un nombre ou ∞, pas « {a.au_plus} »")
        e.regler_liste(a.code, ajouter=a.ajouter_tag, retirer=a.retirer_tag,
                       au_moins=INCHANGE if a.au_moins is None else a.au_moins, au_plus=plus)
        morceau += f"Liste « {a.code.strip()} » réglée (catalogue : à envoyer)\n"
    try:
        v = objets.valeur(cx, a.code.strip())
    except ValueError as err:
        raise ed.ErreurEdition(f"{err} (liste : « valeur »)") from None
    lignes = [f"{v['libelle']} ({v['code']}) : {v['type']}" + ("" if v.get("calcul") else f", {v['fiches']} fiche(s)")]
    if "liste" in v:
        li = v["liste"]
        lignes.append(f"  Choix ({len(li['tags'])}) : " + (", ".join(t["libelle"] for t in li["tags"]) or "aucun")
                      + f" ; par fiche : au moins {li['au_moins']}, au plus {li['au_plus'] or '∞'}")
        for p in li["presence"]:
            lignes.append(f"  Présence de « {p['libelle']} » : {p['regle']} ({p['raison']})")
    if v.get("calcul"):
        c = v["calcul"]
        lignes += [f"  entrée {x['nom']} = {x['cle']} (si absente : {x['absente']})" for x in c["entrees"]]
        lignes.append(f"  {'code : ' + c['code'] if c.get('code') else 'formule : ' + c.get('formule', '')}"
                      + (f", forme {c['forme']}" if c.get("forme") != "auto" else ""))
        lignes.append(f"  dans l'encart de : {', '.join(v['encarts']) or 'aucun modèle'}")
    for m in v["modeles"]:
        nom = f" (nommée « {m['libelle_champ']} »)" if m["libelle_champ"] != v["libelle"] else ""
        lignes.append(f"  {m['type']}{nom} : {m['regle'] or '?'}"
                      + (", verrouillée" if m["verrouillee"] else "") + f", {m['fiches_qui_ont']}/{m['fiches']} fiches")
    if not v["modeles"] and not v.get("calcul"):
        lignes.append("  Déclarée sur aucun modèle.")
    return v, morceau + "\n".join(lignes)


def _modele(cx, a) -> tuple[object, str]:
    from omnipotent import modeles

    if a.deduire:
        sortie = ed.Edition(cx, a.auteur).deduire_regles(a.appliquer)
        lignes = [f"{t} : {sum(r == 'facultatif' for r in regles.values())} liens facultatifs, "
                  f"{sum(r == 'interdit' for r in regles.values())} interdits" for t, regles in sortie.items()]
        fin = "règles posées." if a.appliquer else "rien n'est posé (relancer avec --appliquer)."
        return sortie, "\n".join(lignes + [f"{len(sortie)} types racines : {fin}"])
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
    famille = familles.LIBELLES[familles.famille(cx, modeles._type_id(cx, a.type))]
    lignes = [f"Modèle de {m['type']}" + (f" (hérite de {m['parent']})" if m["parent"] else "") + f", famille {famille}"
              + (", ne fait que regrouper" if regroupe(cx, modeles._type_id(cx, a.type)) else "")
              + f" : {m['fiches']} fiches, {m['regles_en_defaut']} règles non respectées ({m['defauts']} défauts)"]
    for x in m["liens"]:
        if not (a.tout or x["fiches"] or x["propre"] or x["regle"] != "facultatif" or x.get("maximum")):
            continue
        origine = f"imposée par la famille {x['verrouillee']}, verrouillée" if x.get("verrouillee") else \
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



def _paires(valeurs: list[str], option: str) -> dict[str, str | None]:
    """[« axe:terme=regle »…] → {« axe:terme »: regle} (« herite », « aucune » : None)."""
    res = {}
    for x in valeurs:
        if "=" not in x:
            raise ed.ErreurEdition(f"{option} attend AXE:TERME=REGLE, reçu « {x} »")
        ref, regle = (y.strip() for y in x.rsplit("=", 1))
        res[ref] = None if regle.casefold() in ("herite", "hérité", "héritée", "aucune") else regle
    return res
