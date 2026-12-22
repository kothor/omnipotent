"""Commandes d'écriture sur les liens : lier, délier, retyper, symétriser."""


from omnipotent import edition as ed
from omnipotent.commandes.communs import options_masse, parseur

COMMANDES = {'lier', 'delier', 'retyper', 'symetriser'}


def ajouter_commandes(sous) -> None:
    def ajouter(nom: str, aide: str, ecriture: bool = False):
        return parseur(sous, nom, aide, ecriture)

    c = ajouter("lier", "ajouter une relation", ecriture=True)
    c.add_argument("source")
    c.add_argument("relation", help="code, libellé ou libellé inverse du type de relation")
    c.add_argument("cible")
    c = ajouter("delier", "retirer une relation, ou tous les liens d'un type sur les fiches d'un filtre "
                "(--si : ceux qu'un autre lien double ; --doublons : les liens en double ; --englobes : ceux vers une "
                "fiche déjà au-dessus d'une autre, ex. Territoire français à côté de Paris)")
    c.add_argument("liens", nargs="*", metavar="SOURCE RELATION CIBLE | RELATION",
                   help="un lien : SOURCE RELATION CIBLE ; en masse : RELATION seule (« ~code » : liens entrants), "
                        "avec un filtre, --si, --doublons ou --englobes (sans RELATION : tous les types)")
    c.add_argument("--auteur", default="Claude")
    c.add_argument("--si", action="append", default=[], metavar="TYPE",
                   help="retirer le lien quand ce lien-là relie déjà les mêmes fiches (« ~code » : dans l'autre "
                        "sens ; répétable)")
    c.add_argument("--doublons", action="store_true",
                   help="fondre les liens en double (même type, mêmes fiches) : sources et dates gardées")
    c.add_argument("--englobes", action="store_true",
                   help="retirer un lien vers une fiche qui est déjà au-dessus (Élément parent, à n'importe quel "
                        "niveau) d'une autre fiche liée par le même type : Paris + Territoire français → Paris ; "
                        "un lien qui porte une source, une date ou un qualificatif est gardé")
    options_masse(c)
    c = ajouter("retyper", "changer le type d'un lien (ou de tous les liens d'un type) en gardant dates et sources")
    c.add_argument("liens", nargs="+", metavar="SOURCE ANCIEN CIBLE NOUVEAU | ANCIEN NOUVEAU",
                   help="un lien : SOURCE ANCIEN CIBLE NOUVEAU ; tous les liens d'un type (filtre possible) : "
                        "ANCIEN NOUVEAU ; « ~code » ou libellé inverse pour NOUVEAU : le lien est aussi retourné")
    c.add_argument("--auteur", default="Claude")
    options_masse(c)
    c = ajouter("symetriser", "rendre symétrique un lien rangé à sens unique (Géographie:Parallèles…)")
    c.add_argument("lien", help="code du type de lien")
    c.add_argument("--appliquer", action="store_true", help="convertir (sinon : seulement compter)")
    c.add_argument("--auteur", default="Claude")


def executer(a, cx) -> tuple[object, str]:
    if a.commande == "symetriser":
        sortie = ed.Edition(cx, a.auteur).symetriser(a.lien, a.appliquer)
        texte = (f"{sortie['lien']} : {sortie['doublons_retires']} liens en double retirés, "
                 f"{sortie['liens_retournes']} retournés, {sortie['fiches']} fiches"
                 + ("" if a.appliquer else " (rien n'est fait : relancer avec --appliquer)"))
        return sortie, texte
    e = ed.Edition(cx, a.auteur)
    if a.commande == "retyper":
        fiches = e.retyper(a.source, a.ancien, a.cible, a.nouveau)
        o = fiches[-1]
        texte = "Lien changé (fiches : " + ", ".join(fiches) + ")"
    elif a.commande == "lier":
        o = e.lier(a.source, a.relation, a.cible, a.sources, a.extrait)
        texte = f"Lien ajouté (sur {o})"
    elif a.commande == "delier":
        o = e.delier(a.source, a.relation, a.cible)
        texte = f"Lien retiré (sur {o})"
    return {"id": o}, texte
