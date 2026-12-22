"""Corbeille, historique d'une fiche, derniers changements et leur résumé."""

import json
import sqlite3

from omnipotent import modeles
from omnipotent.edition.catalogue import (
    libelle_famille,
)
from omnipotent.edition.commun import (
    _nom_ou_id,
    nom_principal,
    type_de,
)


def corbeille(cx: sqlite3.Connection) -> list[dict]:
    """Fiches supprimées, les plus récentes d'abord."""
    return [{"id": r[0], "type": type_de(cx, r[0]), "nom": nom_principal(cx, r[0]), "supprime_le": r[1]}
            for r in cx.execute("SELECT id, supprime_le FROM objet WHERE supprime_le IS NOT NULL "
                                "ORDER BY supprime_le DESC, id")]


def historique(cx: sqlite3.Connection, o: str, limite: int = 20) -> list[dict]:
    return [{**dict(r), "resume": resumer_changement(cx, r["action"], r["avant"], r["apres"], r["auteur"])}
            for r in cx.execute("SELECT le, auteur, action, avant, apres FROM historique WHERE table_nom='objet' "
                                "AND ligne_id=? ORDER BY id DESC LIMIT ?", (o, limite))]


AUTEURS_MACHINE = ("import",)  # auteurs qui ne sont ni Kothor ni un fil : l'import Notion (des dizaines de milliers)


def derniers_changements(cx: sqlite3.Connection, limite: int = 100, auteur: str | None = None) -> dict:
    """Page d'accueil : les dernières fiches changées, une ligne par fiche (son dernier changement), les plus
    récentes d'abord, avec qui l'a changée (Kothor sur le PC, Claude depuis le cloud…) et ce qui a changé.

    ``auteur`` : seulement ses changements. L'import Notion n'est pas montré (il noierait tout). Renvoie aussi
    les auteurs présents dans l'historique (pour choisir) et, pour chaque fiche, combien de ses changements
    récents (parmi ceux parcourus) ont été regroupés sur sa ligne.
    """
    exclus = ",".join("?" * len(AUTEURS_MACHINE))
    # L'historique est gros (photos avant/après de chaque fiche) : le parcourir du plus récent au plus ancien et
    # s'arrêter dès qu'on a assez de fiches, sans tout relire ni trier. Un auteur : l'index historique_auteur ;
    # tous : la table dans l'ordre de ses id (« +table_nom » écarte l'index historique_ligne, qui obligerait à
    # tout relire puis trier).
    sql = f"SELECT id, ligne_id FROM historique WHERE auteur NOT IN ({exclus})"
    params: list = list(AUTEURS_MACHINE)
    if auteur:
        sql += " AND table_nom='objet' AND auteur = ?"
        params.append(auteur)
    else:
        sql += " AND +table_nom='objet'"
    sql += " ORDER BY id DESC"
    retenus: dict[str, list[int]] = {}  # fiche -> ses lignes d'historique (la plus récente d'abord)
    for hid, o in cx.execute(sql, params):
        if o not in retenus:
            if len(retenus) == limite:
                break
            retenus[o] = []
        retenus[o].append(hid)
    changements = []
    for o, hids in retenus.items():
        r = cx.execute("SELECT le, auteur, action, avant, apres FROM historique WHERE id=?", (hids[0],)).fetchone()
        obj = cx.execute("SELECT type_id, supprime_le FROM objet WHERE id=?", (o,)).fetchone()
        changements.append({
            "id": o, "nom": _nom_ou_id(cx, o), "type": libelle_famille(cx, obj[0]) if obj else "",
            "existe": obj is not None, "supprimee": bool(obj and obj[1]),
            "le": r["le"], "auteur": r["auteur"], "action": r["action"], "nombre": len(hids),
            "resume": resumer_changement(cx, r["action"], r["avant"], r["apres"], r["auteur"], maximum=3)})
    changements.sort(key=lambda c: c["le"], reverse=True)  # arrivés du cloud plus tard mais faits avant : à leur date
    auteurs = [a for (a,) in cx.execute(
        f"SELECT DISTINCT auteur FROM historique WHERE table_nom='objet' AND auteur NOT IN ({exclus}) ORDER BY auteur",
        list(AUTEURS_MACHINE))]
    return {"changements": changements, "auteurs": auteurs, "suite": len(retenus) == limite}


def apercus(cx: sqlite3.Connection, ids: list[str]) -> list[dict]:
    """Nom et modèle de fiches, dans l'ordre donné (« Fiches ouvertes récemment » de la page d'accueil) : une fiche
    qui n'existe plus est omise, une fiche à la corbeille est marquée."""
    res = []
    for o in ids:
        r = cx.execute("SELECT type_id, supprime_le FROM objet WHERE id=?", (o,)).fetchone()
        if r:
            res.append({"id": o, "nom": nom_principal(cx, o), "type": libelle_famille(cx, r[0]),
                        "supprimee": bool(r[1])})
    return res


def resumer_changement(cx: sqlite3.Connection, action: str, avant: str | dict | None, apres: str | dict | None,
                       auteur: str = "", maximum: int = 6) -> str:
    """Ce qu'un changement de l'historique a fait, en clair : « note modifiée ; lien ajouté : Géographie → Asie du sud ».

    Compare les deux photos de la fiche (avant / après). Un lien se reconnaît à la fiche visée, pas au libellé
    de son type : un libellé renommé depuis n'est pas pris pour un lien retiré puis ajouté.
    """
    if action == "création":
        return "fiche créée"
    a = json.loads(avant) if isinstance(avant, str) else (avant or {})
    b = json.loads(apres) if isinstance(apres, str) else (apres or {})
    if not a and not b:
        return "réimport depuis Notion (sans détail)" if auteur == "import" else action
    res: list[str] = []
    if a.get("supprimee") != b.get("supprimee"):
        res.append("mise à la corbeille" if b.get("supprimee") else "sortie de la corbeille")
    noms_a = [n["texte"] for n in a.get("noms", [])]
    noms_b = [n["texte"] for n in b.get("noms", [])]
    if noms_a[:1] != noms_b[:1] and noms_a and noms_b:
        res.append(f"nom : {noms_a[0]} → {noms_b[0]}")
    res += [f"autre nom ajouté : {n}" for n in noms_b[1:] if n not in noms_a]
    res += [f"autre nom retiré : {n}" for n in noms_a[1:] if n not in noms_b]
    if a.get("type") != b.get("type") and a.get("type") and b.get("type"):
        res.append(f"type : {a['type']} → {b['type']}")
    if a.get("etat_redaction") != b.get("etat_redaction") and a.get("etat_redaction") and b.get("etat_redaction"):
        res.append(f"état : {a['etat_redaction']} → {b['etat_redaction']}")
    champs_a = {c["champ"]: c["valeur"] for c in a.get("champs", [])}
    champs_b = {c["champ"]: c["valeur"] for c in b.get("champs", [])}
    for c in sorted(set(champs_a) | set(champs_b)):
        x, y = champs_a.get(c), champs_b.get(c)
        if x == y:
            continue
        res.append(f"{c} : {y}" if x is None else f"{c} retiré" if y is None else f"{c} : {x} → {y}")
    if (a.get("note") or "") != (b.get("note") or ""):
        res.append("note ajoutée" if not a.get("note") else "note effacée" if not b.get("note") else "note modifiée")
    terme = lambda c: c.split(":", 1)[-1]
    cl_a, cl_b = set(a.get("classements", [])), set(b.get("classements", []))
    res += [f"classement ajouté : {terme(c)}" for c in sorted(cl_b - cl_a)]
    res += [f"classement retiré : {terme(c)}" for c in sorted(cl_a - cl_b)]
    liens_a = {(o, k) for k, ids in a.get("relations", {}).items() for o in ids}
    liens_b = {(o, k) for k, ids in b.get("relations", {}).items() for o in ids}
    ids_a, ids_b = {o for o, _ in liens_a}, {o for o, _ in liens_b}
    res += [f"lien ajouté : {k} → {_nom_ou_id(cx, o)}" for o, k in sorted(liens_b) if o not in ids_a]
    res += [f"lien retiré : {k} → {_nom_ou_id(cx, o)}" for o, k in sorted(liens_a) if o not in ids_b]
    fic_a = {c[0]: c[1] for c in a.get("fichiers", [])}
    fic_b = {c[0]: c[1] for c in b.get("fichiers", [])}
    res += [f"fichier joint : {fic_b[c] or c}" for c in fic_b if c not in fic_a]
    res += [f"fichier retiré : {fic_a[c] or c}" for c in fic_a if c not in fic_b]
    res += [f"légende : {fic_b[c] or '(aucune)'}" for c in fic_b if c in fic_a and fic_a[c] != fic_b[c]]
    reg_a, reg_b = a.get("regles_liens", {}), b.get("regles_liens", {})
    for lien in sorted(set(reg_a) | set(reg_b)):
        if reg_a.get(lien) != reg_b.get(lien):
            res.append(f"règle « {modeles.libelle_lien(cx, lien)} » : "
                       f"{reg_b.get(lien) or 'héritée'}" + (f" (avant : {reg_a[lien]})" if lien in reg_a else ""))
    lim_a, lim_b = a.get("limites", {}), b.get("limites", {})
    for cle in sorted(set(lim_a) | set(lim_b)):
        if lim_a.get(cle) != lim_b.get(cle):
            res.append(f"« {modeles.libelle_lien(cx, cle)} » : "
                       + (f"au plus {lim_b[cle]}" if cle in lim_b else "plus de limite propre")
                       + (f" (avant : au plus {lim_a[cle]})" if cle in lim_a else ""))
    min_a, min_b = a.get("minimums", {}), b.get("minimums", {})
    for cle in sorted(set(min_a) | set(min_b)):
        if min_a.get(cle) != min_b.get(cle):
            res.append(f"« {modeles.libelle_lien(cx, cle)} » : "
                       + (f"au moins {min_b[cle]}" if cle in min_b else "plus de minimum propre")
                       + (f" (avant : au moins {min_a[cle]})" if cle in min_a else ""))
    cib_a, cib_b = a.get("cibles", {}), b.get("cibles", {})
    for cle in sorted(set(cib_a) | set(cib_b)):
        if cib_a.get(cle) != cib_b.get(cle):
            res.append(f"« {modeles.libelle_lien(cx, cle)} » : "
                       + (f"fiches · tag {', '.join(cib_b[cle])}" if cle in cib_b else "filtre hérité ou déduit"))
    if a.get("encart") != b.get("encart"):
        res.append("encart : " + (", ".join(lib or cle for cle, lib in b["encart"]) or "vide")
                   if "encart" in b else "encart : celui du modèle parent")
    if a.get("ordre") != b.get("ordre"):
        res.append("ordre des propriétés : " + (", ".join(modeles.libelle_lien(cx, c) for c in b["ordre"]) or "par défaut")
                   if "ordre" in b else "ordre des propriétés : celui du modèle parent")
    if a.get("regroupe") != b.get("regroupe"):
        res.append("ne fait que regrouper ses sous-modèles" if b.get("regroupe") else "ne fait plus que regrouper")
    tags_a, tags_b = a.get("tags", {}), b.get("tags", {})
    for t in sorted(set(tags_a) | set(tags_b)):
        if tags_a.get(t) != tags_b.get(t):
            res.append(f"tag « {t} » : {tags_b.get(t) or 'hérité'}" + (f" (avant : {tags_a[t]})" if t in tags_a else ""))
    if a.get("famille") != b.get("famille"):
        from omnipotent.familles import LIBELLES
        res.append("famille : " + (LIBELLES.get(b["famille"], b["famille"]) if b.get("famille")
                                   else "celle du modèle parent"))
    if a.get("modele_parent") != b.get("modele_parent"):
        res.append(f"sous-modèle de : {b.get('modele_parent') or '(aucun : modèle racine)'}")
    if b.get("citations_rangees"):  # « modifier --ranger-citations » : de toute la fiche à une propriété
        res.append(f"{len(b['citations_rangees'])} citation(s) rangée(s) sur une propriété")
    if a.get("provenance") != b.get("provenance") and b.get("provenance"):
        res.append(f"provenance : {b['provenance']}")
    if a.get("citation") != b.get("citation") and b.get("citation"):
        res.append(f"citation n° {b['citation'].get('rang')} modifiée")
    src_a = {tuple(c) for c in a.get("citations", [])}
    src_b = {tuple(c) for c in b.get("citations", [])}
    res += [f"source ajoutée : {c[1] or _nom_ou_id(cx, c[0])}" for c in sorted(src_b - src_a, key=str)]
    res += [f"source retirée : {c[1] or _nom_ou_id(cx, c[0])}" for c in sorted(src_a - src_b, key=str)]
    # citations d'une propriété : [propriété, valeur, source, endroit]
    pro_a = {tuple(c) for c in a.get("citations_proprietes", [])}
    pro_b = {tuple(c) for c in b.get("citations_proprietes", [])}
    res += [f"source ajoutée sur {c[0]} ({c[1]}) : {_nom_ou_id(cx, c[2])}" for c in sorted(pro_b - pro_a, key=str)]
    res += [f"source retirée sur {c[0]} ({c[1]}) : {_nom_ou_id(cx, c[2])}" for c in sorted(pro_a - pro_b, key=str)]
    annule = b.get("annulation")  # annulation d'un envoi (omnipotent.annulation) : on dit lequel
    tete = f"annulation de l'envoi « {annule['message']} » ({annule['version']}) : " if annule else ""
    if not res:
        return tete + ("réimport depuis Notion" if auteur == "import" else action) + " (sans changement visible)"
    if len(res) > maximum:
        res = res[:maximum] + [f"et {len(res) - maximum} autres changements"]
    return tete + " ; ".join(res)
