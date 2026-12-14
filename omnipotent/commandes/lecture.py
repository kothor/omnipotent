"""Commandes de lecture : chercher, lire, types, champs, types de lien, termes, historique, corbeille, calendriers, dates, divergence."""


from omnipotent import calendriers as cal
from omnipotent import edition as ed
from omnipotent.commandes.communs import parseur

COMMANDES = {'chercher', 'lire', 'types', 'champs', 'types-relation', 'reciproques', 'termes', 'corbeille', 'calendriers', 'divergence', 'date', 'historique'}


def ajouter_commandes(sous) -> None:
    def ajouter(nom: str, aide: str, ecriture: bool = False):
        return parseur(sous, nom, aide, ecriture)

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
    ajouter("corbeille", "fiches supprimées")
    ajouter("reciproques", "fiches liées dans les deux sens par un lien qui ne va que dans un sens (Membres…)")
    ajouter("calendriers", "calendriers déclarés et univers qui les utilisent")
    c = ajouter("date", "une date dans tous les calendriers (ceux d'une fiche avec --fiche)")
    c.add_argument("date", help="AAAA[-MM[-JJ]], ou dans un calendrier : « Julien:1917-10-25 »")
    c.add_argument("--fiche", help="seulement les calendriers de cette fiche")
    c = ajouter("divergence", "fiches qui existaient à la divergence d'une ligne temporelle (calculé par les dates), "
                "comparées au tag « Divergence : … »")
    c.add_argument("ligne", nargs="?", help="ligne temporelle (ex. Thanarchy) ; sans : les lignes connues")


def executer(a, cx) -> tuple[object, str]:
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
    elif a.commande == "historique":
        sortie = ed.historique(cx, ed.resoudre(cx, a.objet), a.limite)
        texte = "\n".join(f"{h['le']} {h['auteur']} : {h['resume']}" for h in sortie)
    return sortie, texte
