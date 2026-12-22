"""Commandes de lecture : chercher, lire, types, champs, types de lien, termes, historique, corbeille, calendriers, dates, divergence."""


import sys
from pathlib import Path

from omnipotent import calendriers as cal
from omnipotent import edition as ed
from omnipotent.commandes.communs import parseur
from omnipotent.edition import plusieurs

COMMANDES = {'chercher', 'lire', 'types', 'champs', 'types-relation', 'reciproques', 'termes', 'corbeille', 'calendriers', 'divergence', 'date', 'historique'}


def ajouter_commandes(sous) -> None:
    def ajouter(nom: str, aide: str, ecriture: bool = False):
        return parseur(sous, nom, aide, ecriture)

    c = ajouter("chercher", "recherche plein texte ; plusieurs textes : une ligne par texte")
    c.add_argument("textes", nargs="*", metavar="texte",
                   help="plusieurs (entre guillemets) : pour chacun « = » la fiche qui porte ce nom, « ~ » les plus "
                        "proches, « 0 » rien ; accents, majuscules et ponctuation indifférents")
    c.add_argument("--fichier", metavar="FICHIER", help="textes à chercher, un par ligne (« - » : entrée standard)")
    c.add_argument("--type")
    c.add_argument("--limite", type=int, help="résultats montrés (défaut : 20, ou 3 par texte s'il y en a plusieurs)")
    c = ajouter("lire", "afficher une ou plusieurs fiches")
    c.add_argument("objets", nargs="+", metavar="objet", help="nom ou identifiant ; plusieurs : forme courte")
    c.add_argument("--court", action="store_true", help="l'essentiel seulement (sans extraits ni historique)")
    c.add_argument("--entier", action="store_true", help="plusieurs fiches, chacune en entier")
    c.add_argument("--tout", action="store_true", help="toutes les relations, sans limite")
    ajouter("types", "lister les types")
    ajouter("champs", "champs d'un type (hérités compris)").add_argument("type")
    ajouter("types-relation", "types de relation").add_argument("--pour", help="objet : ceux de son type")
    ajouter("termes", "termes d'un axe de classement (sans axe : la liste des axes)").add_argument("axe", nargs="?")
    c = ajouter("historique", "changements d'un objet")
    c.add_argument("objet")
    c.add_argument("--limite", type=int, default=20)
    ajouter("corbeille", "fiches supprimées")
    ajouter("reciproques", "fiches liées dans les deux sens par un lien qui ne va que dans un sens (Membres…)")
    ajouter("calendriers", "calendriers déclarés et univers qui les utilisent")
    c = ajouter("date", "une date dans tous les calendriers (ceux d'une fiche avec --fiche)")
    c.add_argument("date", help="AAAA[-MM[-JJ]], ou dans un calendrier : « Julien:1917-10-25 »")
    c.add_argument("--fiche", help="seulement les calendriers de cette fiche")
    c = ajouter("divergence", "fiches qui existaient à la divergence d'une ligne temporelle (calculé par les dates), "
                "comparées au tag « Divergence : … »")
    c.add_argument("ligne", nargs="?", help="ligne temporelle (ex. Thanarchy) ; sans : les lignes connues")


def _lignes(fichier: str | None) -> list[str]:
    if not fichier:
        return []
    try:
        texte = sys.stdin.read() if fichier == "-" else Path(fichier).read_text(encoding="utf-8")
    except OSError as x:
        raise ed.ErreurEdition(f"fichier illisible : {x}") from None
    return [x.strip() for x in texte.splitlines() if x.strip()]


def executer(a, cx) -> tuple[object, str]:
    sortie = None
    texte = None
    if a.commande == "chercher":
        textes = [*a.textes, *_lignes(a.fichier)]
        if not textes:
            raise ed.ErreurEdition("donner un texte à chercher, ou --fichier")
        if len(textes) == 1 and not a.fichier:
            sortie = ed.chercher(cx, textes[0], a.type, 20 if a.limite is None else a.limite)
            texte = "\n".join(f"{r['id']}  [{r['type']}] {r['nom']}" for r in sortie) or "Aucun résultat."
        else:
            sortie = plusieurs.chercher_noms(cx, textes, a.type, plusieurs.PROCHES if a.limite is None else a.limite)
            texte = plusieurs.noms_en_texte(sortie)
    elif a.commande == "lire":
        fiches, erreurs = plusieurs.lire_plusieurs(cx, a.objets, None if a.tout else 50)
        if not fiches:
            raise ed.ErreurEdition("\n".join(erreurs))
        seule = len(a.objets) == 1
        en_texte = plusieurs.fiche_courte if a.court or not (seule or a.entier or a.tout) else ed.fiche_en_texte
        sortie = fiches[0] if seule else {"fiches": fiches, "erreurs": erreurs}
        texte = "\n\n".join([*map(en_texte, fiches), *erreurs])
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
    elif a.commande == "historique":
        sortie = ed.historique(cx, ed.resoudre(cx, a.objet), a.limite)
        texte = "\n".join(f"{h['le']} {h['auteur']} : {h['resume']}" for h in sortie)
    return sortie, texte
