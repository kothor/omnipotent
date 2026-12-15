"""Annuler un envoi (un lot de modifications déjà partagé), depuis n'importe quel poste, cloud compris.

Chaque ``envoyer`` est un enregistrement (commit) du dépôt des données, avec son message : le dépôt garde
toutes les versions, il sert de copie de sauvegarde là où les copies datées (sur le PC) ne sont pas.

``annuler_envoi`` remet comme avant ce que l'envoi a changé, **fiche par fiche, élément par élément** (un nom,
un classement, un lien, une citation, la note, l'état…), en comparant trois versions de chaque fiche : avant
l'envoi, juste après, et maintenant.

- Ce que l'envoi a changé et que personne n'a retouché depuis est remis comme avant.
- Ce qui a changé depuis ailleurs dans la fiche (autre lot, Kothor) est gardé.
- Si une partie changée par l'envoi a été rechangée depuis, la fiche entière est **sautée** (rien n'y est
  touché) et listée : à régler à la main.
- Une fiche créée par l'envoi va à la corbeille (restaurable), elle n'est pas effacée.
- Les catalogues (types, termes, types de lien…) changés par l'envoi sont remis comme avant, ligne par ligne,
  avec la même règle (une ligne rechangée depuis : le catalogue est sauté).
- Chaque fiche remise reçoit une ligne d'historique « annulation de l'envoi « … » » : on voit ce qui a été
  annulé, et l'annulation elle-même s'annule (c'est un envoi comme un autre).

Comme les corrections en masse : aperçu par défaut, ``appliquer`` pour écrire (dans la base) ; ``envoyer``
partage ensuite le résultat. La base doit être à jour (``recuperer``) et sans changement pas encore envoyé.
"""

import json
import sqlite3
from collections import Counter
from pathlib import Path

from omnipotent.base import ouvrir
from omnipotent.donnees import CATALOGUES, mettre_a_jour
from omnipotent.edition import Edition
from omnipotent.edition.commun import nom_principal
from omnipotent.synchro import (
    ErreurSynchro,
    _changements_hors_fichiers_neufs,
    _git,
    _lire_repere,
    _ok,
    _version,
    non_envoyes,
)

# champs de l'objet qui changent à chaque modification sans en être une
_HORODATAGES = {"modifie_le"}


class Conflit(Exception):
    """Une partie changée par l'envoi a été rechangée depuis : la fiche (ou le catalogue) est sautée."""


def _cle(x) -> str:
    return json.dumps(x, ensure_ascii=False, sort_keys=True)


def _liste(avant: list, apres: list, maintenant: list, quoi: str) -> list:
    """Défait sur ``maintenant`` ce qui sépare ``avant`` de ``apres`` (éléments comparés en entier)."""
    a, b = Counter(map(_cle, avant)), Counter(map(_cle, apres))
    ajoutes, retires = b - a, a - b
    if not ajoutes and not retires:
        return maintenant
    present = Counter(map(_cle, maintenant))
    manquent, remis = ajoutes - present, retires & present
    if manquent == ajoutes and remis == retires:
        return maintenant  # déjà comme avant (envoi déjà annulé)
    if manquent or remis:
        raise Conflit(quoi)  # ce que l'envoi a changé a été rechangé depuis
    reste = ajoutes.copy()
    res = []
    for x in maintenant:
        k = _cle(x)
        if reste[k]:
            reste[k] -= 1
            continue
        res.append(x)
    par_cle = {_cle(x): x for x in avant}
    for k, n in retires.items():
        res += [par_cle[k]] * n
    return res


def _objet(avant: dict, apres: dict, maintenant: dict) -> dict:
    res = dict(maintenant)
    for k in set(avant) | set(apres):
        if k in _HORODATAGES or avant.get(k) == apres.get(k):
            continue
        if maintenant.get(k) == apres.get(k):
            res[k] = avant.get(k)
        elif maintenant.get(k) != avant.get(k):
            raise Conflit(k)
    return res


def fusionner_fiche(avant: dict, apres: dict, maintenant: dict) -> dict:
    """La fiche ``maintenant`` sans les changements qui ont mené de ``avant`` à ``apres`` (contenus de fichier
    d'objet). L'historique de ``maintenant`` est gardé tel quel. ``Conflit`` si c'est impossible."""
    res = {"objet": _objet(avant["objet"], apres["objet"], maintenant["objet"])}
    for partie in sorted((set(avant) | set(apres) | set(maintenant)) - {"objet", "historique"}):
        valeur = _liste(avant.get(partie, []), apres.get(partie, []), maintenant.get(partie, []), partie)
        if valeur:
            res[partie] = valeur
    if maintenant.get("historique"):
        res["historique"] = maintenant["historique"]
    return res


def _lignes(texte: str | None) -> list:
    return [json.loads(x) for x in (texte or "").splitlines() if x.strip()]


def _montrer(donnees: Path, version: str, chemin: str) -> str | None:
    """Contenu d'un fichier à une version (None s'il n'y existe pas)."""
    if not _ok(donnees, "cat-file", "-e", f"{version}:{chemin}"):
        return None
    return _git(donnees, "show", f"{version}:{chemin}") + "\n"


def decrire_envoi(donnees: str | Path, version: str) -> dict:
    """La version (complète), son message, sa date, son auteur et la version d'avant."""
    donnees = Path(donnees)
    if not _ok(donnees, "rev-parse", "--verify", "-q", f"{version}^{{commit}}"):
        raise ErreurSynchro(f"envoi « {version} » introuvable dans les données (voir « git log » du dossier des "
                            "données, ou les versions affichées par « envoyer »)")
    complete = _git(donnees, "rev-parse", f"{version}^{{commit}}")
    parents = _git(donnees, "rev-list", "--parents", "-n", "1", complete).split()[1:]
    if len(parents) != 1:
        raise ErreurSynchro(f"{complete[:10]} n'est pas un envoi simple (fusion ou tout premier envoi) : "
                            "annulation refusée")
    if not _ok(donnees, "merge-base", "--is-ancestor", complete, "HEAD"):
        raise ErreurSynchro(f"l'envoi {complete[:10]} n'est pas dans les données actuelles : lancer « recuperer »")
    message, quand, auteur = _git(donnees, "log", "-1", "--format=%s%x00%aI%x00%an", complete).split("\0")
    return {"version": complete, "avant": parents[0], "message": message, "le": quand, "auteur": auteur}


def annuler_envoi(donnees: str | Path, base: str | Path, version: str, auteur: str = "Claude",
                  appliquer: bool = False) -> dict:
    """Annule l'envoi ``version`` dans la base (voir le module). Renvoie le bilan : ``envoi`` (sa description),
    ``remises`` (fiches remises comme avant : id, nom), ``corbeille`` (fiches créées par l'envoi, mises à la
    corbeille), ``deja`` (déjà comme avant), ``sautees`` (id, nom, partie rechangée depuis), ``catalogues``
    (remis), ``catalogues_sautes``, ``ignores`` (autres fichiers de l'envoi : présence, fichiers joints)."""
    donnees, base = Path(donnees), Path(base)
    envoi = decrire_envoi(donnees, version)
    if _changements_hors_fichiers_neufs(donnees):
        raise ErreurSynchro("Le dossier des données contient des changements pas encore enregistrés : lancer "
                            "d'abord « envoyer » (ou « recuperer »).")
    if appliquer and (_lire_repere(base)[0] != _version(donnees) or non_envoyes(base)):
        raise ErreurSynchro("La base n'est pas à jour ou a des changements pas encore envoyés : lancer d'abord "
                            "« recuperer » (et « envoyer » s'il y a des changements), puis recommencer.")
    a, b = envoi["avant"], envoi["version"]
    sortie = _git(donnees, "diff", "--name-only", "--no-renames", "-z", a, b)
    chemins = [c for c in sortie.split("\0") if c]
    bilan = {"envoi": envoi, "remises": [], "corbeille": [], "deja": 0, "sautees": [], "catalogues": [],
             "catalogues_sautes": [], "ignores": 0}
    fichiers: dict[str, str | None] = {}  # chemin -> nouveau contenu (None : à effacer)
    a_la_corbeille: list[str] = []
    cx = ouvrir(base)
    try:
        for chemin in chemins:
            avant, apres, maintenant = (_montrer(donnees, v, chemin) for v in (a, b, "HEAD"))
            if chemin.startswith("catalogues/") and chemin.endswith(".jsonl") and chemin[11:-6] in CATALOGUES:
                try:
                    lignes = _liste(_lignes(avant), _lignes(apres), _lignes(maintenant), chemin[11:-6])
                except Conflit:
                    bilan["catalogues_sautes"].append(chemin[11:-6])
                    continue
                if lignes != _lignes(maintenant):
                    fichiers[chemin] = "".join(_cle(x) + "\n" for x in lignes)
                    bilan["catalogues"].append(chemin[11:-6])
                continue
            if not (chemin.startswith("objets/") and chemin.endswith(".json")):
                bilan["ignores"] += 1
                continue
            ref = json.loads(apres or avant)["objet"]["id"]
            nom = nom_principal(cx, ref) if cx.execute("SELECT 1 FROM objet WHERE id=?", (ref,)).fetchone() \
                else json.loads(apres or avant).get("nom", [{}])[0].get("texte", ref)
            if avant is None:  # fiche créée par l'envoi : à la corbeille, pas effacée
                if maintenant is None or json.loads(maintenant)["objet"].get("supprime_le"):
                    bilan["deja"] += 1
                else:
                    a_la_corbeille.append(ref)
                    bilan["corbeille"].append({"id": ref, "nom": nom})
                continue
            if maintenant is None:
                if apres is None:  # effacée par l'envoi et toujours absente : on la remet
                    fichiers[chemin] = avant
                    bilan["remises"].append({"id": ref, "nom": nom})
                else:
                    bilan["sautees"].append({"id": ref, "nom": nom, "partie": "fiche effacée depuis"})
                continue
            m = json.loads(maintenant)
            try:
                res = fusionner_fiche(json.loads(avant), json.loads(apres) if apres else {"objet": {}}, m)
            except Conflit as e:
                bilan["sautees"].append({"id": ref, "nom": nom, "partie": str(e)})
                continue
            if _cle(res) == _cle(m):
                bilan["deja"] += 1
                continue
            fichiers[chemin] = json.dumps(res, ensure_ascii=False, sort_keys=True, indent=1) + "\n"
            bilan["remises"].append({"id": ref, "nom": nom})
        if appliquer and (fichiers or a_la_corbeille):
            _appliquer(cx, donnees, fichiers, a_la_corbeille, auteur, envoi)
    finally:
        cx.close()
    return bilan


def _appliquer(cx: sqlite3.Connection, donnees: Path, fichiers: dict[str, str | None], a_la_corbeille: list[str],
               auteur: str, envoi: dict) -> None:
    """Charge les fiches remises dans la base (comme une récupération), puis note l'annulation dans leur
    historique. Le dossier des données est remis comme il était : c'est ``envoyer`` qui écrira la base."""
    ed = Edition(cx, auteur)
    fiches = [c for c in fichiers if c.startswith("objets/")]
    catalogues = [c[11:-6] for c in fichiers if c.startswith("catalogues/")]
    ids = [json.loads(fichiers[c])["objet"]["id"] for c in fiches]
    existantes = {i for i in ids if cx.execute("SELECT 1 FROM objet WHERE id=?", (i,)).fetchone()}
    photos = {i: ed._etat(i) for i in existantes}
    neufs = [c for c in fichiers if not (donnees / c).exists()]
    try:
        for chemin, contenu in fichiers.items():
            cible = donnees / chemin
            cible.parent.mkdir(parents=True, exist_ok=True)
            cible.write_text(contenu, encoding="utf-8", newline="\n")
        try:
            mettre_a_jour(cx, donnees, fiches, [], catalogues=catalogues)
        except sqlite3.Error as e:
            raise ErreurSynchro(f"annulation impossible, rien n'a été changé : {e}") from e
    finally:
        anciens = [c for c in fichiers if c not in neufs]
        if anciens:
            _git(donnees, "checkout", "-q", "HEAD", "--", *anciens)
        for c in neufs:
            (donnees / c).unlink(missing_ok=True)
    trace = {"version": envoi["version"][:10], "message": envoi["message"]}
    cx.execute("BEGIN")
    try:
        for i in ids:
            apres = ed._etat(i)
            ed._historiser(i, "modification", photos.get(i), {**apres, "annulation": trace})
        cx.execute("COMMIT")
    except BaseException:
        cx.execute("ROLLBACK")
        raise
    for i in a_la_corbeille:
        ed.supprimer(i)


def texte_bilan(bilan: dict, appliquer: bool) -> str:
    """Résumé court (2-4 lignes), comme les corrections en masse."""
    e = bilan["envoi"]
    lignes = [f"Envoi {e['version'][:10]} du {e['le'][:16].replace('T', ' ')} ({e['auteur']}) : « {e['message']} »"]
    n = len(bilan["remises"])
    morceaux = [f"{n} fiche(s) remise(s) comme avant"]
    if bilan["corbeille"]:
        morceaux.append(f"{len(bilan['corbeille'])} créée(s) par l'envoi mise(s) à la corbeille")
    if bilan["deja"]:
        morceaux.append(f"{bilan['deja']} déjà comme avant")
    if bilan["catalogues"]:
        morceaux.append("catalogues remis : " + ", ".join(bilan["catalogues"]))
    lignes.append(" ; ".join(morceaux) + (" — fait." if appliquer else " — aperçu, rien n'est écrit (relancer avec "
                                                                      "--appliquer)."))
    exemples = [x["nom"] for x in bilan["remises"][:5]]
    if exemples:
        lignes.append("Exemples : " + ", ".join(exemples) + (f" (+ {n - 5})" if n > 5 else ""))
    if bilan["sautees"] or bilan["catalogues_sautes"]:
        lignes.append(f"Sautés (rechangés depuis, à voir à la main) : {len(bilan['sautees'])} fiche(s)"
                      + "".join(f" ; {x['nom']} ({x['partie']})" for x in bilan["sautees"][:5])
                      + (f" ; catalogues : {', '.join(bilan['catalogues_sautes'])}" if bilan["catalogues_sautes"]
                         else ""))
    return "\n".join(lignes)


def journal(bilan: dict) -> str:
    """Journal TSV : une ligne par fiche (id, nom, changement)."""
    lignes = [f"{x['id']}\t{x['nom']}\tremise comme avant l'envoi" for x in bilan["remises"]]
    lignes += [f"{x['id']}\t{x['nom']}\tcréée par l'envoi : mise à la corbeille" for x in bilan["corbeille"]]
    lignes += [f"{x['id']}\t{x['nom']}\tSAUTÉE : {x['partie']} rechangé(e) depuis" for x in bilan["sautees"]]
    return "".join(x + "\n" for x in lignes)
