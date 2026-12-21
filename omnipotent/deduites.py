"""Plus de lignes « déduites des fiches » sur la page Modèle (Kothor, 21/12 : tout lien est une propriété déclarée).
Une ligne de lien que le modèle ne déclare pas (ni lui ni ses parents) n'est plus montrée quand elle ne dit rien de
lui : le retour d'un lien sans réciproque (« Membre de » : les fiches le voient dans « Pointent ici »), ou un lien que
seuls des sous-modèles utilisent, chacun le déclarant (Ticket, Entité : il est montré sur ces sous-modèles)."""

import sqlite3

from omnipotent import modeles


def _declaree(types: dict, propres: dict, t: str, k: tuple) -> bool:
    regle, ou = modeles._effective(types, propres, t, k)
    return ou is not None and regle != "interdit"


def retirer(cx: sqlite3.Connection, tid: str, proprietes: list[dict], usages: dict[tuple[str, str, str], int]) -> None:
    types, propres = modeles._types(cx), modeles._regles_propres(cx)
    trs = {d["code"]: tr for tr, d in modeles._types_relation(cx).items()}
    sans_reciproque = {tr for (tr,) in cx.execute("SELECT id FROM type_relation WHERE sans_reciproque = 1")}
    def a_voir(x: dict) -> bool:  # une ligne de lien que rien ne déclare ici ni plus haut
        tr = trs.get(x.get("code")) if x.get("nature") == "lien" else None
        return bool(tr) and not x.get("calcule") and not x.get("verrouillee") \
            and not _declaree(types, propres, tid, (tr, x.get("sens")))
    candidats = {trs[x["code"]] for x in proprietes if a_voir(x)}
    if not candidats:
        return
    r = cx.execute("SELECT regroupe FROM type WHERE objet_id = ?", (tid,)).fetchone()
    if r and r[0]:  # un modèle qui ne fait que regrouper (Entité) : ses lignes sont sur ses branches
        proprietes[:] = [x for x in proprietes if not a_voir(x)]
        return
    # quels modèles de la famille utilisent chacun de ces liens (``usages`` : déjà compté pour la page)
    utilisateurs: dict[tuple, set] = {}
    for (t, tr, sens), n in usages.items():
        if n and tr in candidats:
            utilisateurs.setdefault((tr, sens), set()).add(t)
    garde = []
    for x in proprietes:
        if not a_voir(x):
            garde.append(x)
            continue
        k = (trs[x["code"]], x["sens"])
        if x["sens"] == "entrant" and k[0] in sans_reciproque:
            continue  # « Membre de » : le retour d'un lien simple n'est pas une propriété de ce modèle
        qui = utilisateurs.get(k, set())
        if qui and all(t != tid and _declaree(types, propres, t, k) for t in qui):
            continue  # déclarée plus bas, là où ses fiches l'utilisent
        garde.append(x)
    proprietes[:] = garde
