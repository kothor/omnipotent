"""API locale (JSON) d'omnipotent, et service de l'interface dans le navigateur.

Tout passe par les fonctions de ``omnipotent.edition`` : l'interface, la ligne de commande et
plus tard Claudine font les mêmes opérations, avec le même historique. L'API n'écoute que sur
la machine elle-même (127.0.0.1) : rien n'est exposé au réseau.
"""

import hashlib
import shutil
import sqlite3
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from omnipotent import api_sources, calendriers, copies, fichiers, modeles, presence, sujets, tableaux, vues
from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.edition import citations as citations_fiche
from omnipotent.essai import ErreurEssai, Essais, info_essai
from omnipotent.mise_a_jour import (
    ErreurMiseAJour,
    MiseAJour,
    version_code,
)
from omnipotent.synchro import (
    ErreurSynchro,
    a_envoyer,
    en_attente,
    envoyer,
    poser_presence,
    presences,
    raison_echec,
    recuperer,
    retirer_presence,
    synchroniser,
)

STATIQUE = Path(__file__).parent / "statique"
ICONE_ICO = Path(__file__).resolve().parent.parent / "omnipotent.ico"  # icône du raccourci Windows


def page_interface(statique: Path = STATIQUE) -> str:
    """index.html, où l'adresse du logo de l'onglet porte l'empreinte du logo (/logo.svg?v=…).

    Le navigateur range l'icône d'onglet à part et la garde longtemps, même servie en « no-cache » :
    avec une adresse qui change quand le logo change (ou quand on passe d'une version d'essai à une autre),
    il va chercher le bon logo tout de suite.
    """
    page = (statique / "index.html").read_text(encoding="utf-8")
    logo = statique / "logo.svg"
    if logo.is_file():
        empreinte = hashlib.sha256(logo.read_bytes()).hexdigest()[:10]
        page = page.replace('href="/logo.svg"', f'href="/logo.svg?v={empreinte}"')
    return page


class Regles(BaseModel):
    regles: dict[str, str | None]  # {propriété (« code », « ~code », « axe:code », « champ:code »): règle, ou None}


class Limites(BaseModel):
    limites: dict[str, int | None] = {}  # {propriété: « au plus N », ou None pour ne plus avoir de limite propre}
    minimums: dict[str, int | None] = {}  # {propriété: « au moins N » (0 facultatif, 1 obligatoire…), ou None}


class Encart(BaseModel):
    lignes: list[str | dict[str, str | None]] | None  # propriétés de l'encart dans l'ordre ({cle, libelle?}) ; None : hérité


class EnregistrementModele(BaseModel):
    """« Enregistrer » de l'écran des modèles : tout ce qui attendait, d'un bloc. ``encart`` absent : inchangé ;
    null : reprendre celui du parent."""
    regles: dict[str, str | None] = {}
    encart: list[str | dict[str, str | None]] | None = None
    limites: dict[str, int | None] = {}   # « au plus N » (None : plus de limite propre)
    minimums: dict[str, int | None] = {}  # « au moins N » (0 facultative, 1 obligatoire…)
    ordre: list[str] | None = None  # ordre des lignes dans les blocs (clés) ; absent : inchangé ; null : celui du parent
    tags: dict[str, str | None] = {}  # tags du modèle : {id du tag: « obligatoire » | None (retiré)}
    # propriétés nouvelles déclarées ici : [{« nom », « type », « nombre », « tags » (fiches), « lien » (repris)}]
    proprietes: list[dict[str, str | list[str] | list[list[str]] | None]] = []
    retirer: list[str] = []  # propriétés que le modèle ne déclare plus : [« champ:code »]
    cibles: dict[str, list[str] | None] = {}  # filtre « fiches · tag X » des propriétés de lien
    valeurs: dict[str, str | None] = {}  # double type : {lien : « date »… ou None}, « fiches ou date »
    nouveaux_tags: list[dict[str, str]] = []  # tags à créer : [{« nom »}] (posés : « nouveau:Nom »)
    fiches: dict[str, list[str]] = {}  # « date ou fiches » : {« champ:code » : [modèles]}
    noms: dict[str, str] = {}  # propriétés déclarées ici renommées : {clé : nouveau nom}
    revers: dict[str, str] = {}  # nom sur l'autre fiche des propriétés « fiches » : {clé : nom} (vide : lien simple)
    choix: dict[str, dict[str, list[str] | bool | None]] = {}  # propriétés choix : {« champ:code » : {options, multiple}}
    calculs: dict[str, dict[str, str | list[str] | list[list[str]]]] = {}  # calculs changés : {« sorte:code » : {recette, entrees, tags_calcul}}


class Calcul(BaseModel):
    """Un calcul en cours de réglage sur l'écran du modèle : recette, entrées (noms), tags (ids)."""
    recette: str = ""
    entrees: list[str] = []
    tags: list[str | list[str]] = []  # Remonter : une liste par entrée (son « jusqu'au tag »)


class Revers(BaseModel):
    """Nom sur l'autre fiche d'un lien double, vérifié pendant la frappe (rien n'est écrit) ; ``cle`` : celui d'une
    propriété déjà déclarée."""
    cle: str = ""
    nom: str = ""
    tags: list[str] = []
    revers: str = ""
    renommer: bool = False  # ``nom`` est le nouveau nom de la propriété ``cle``


class EnregistrementTag(BaseModel):
    """« Enregistrer » de la page d'un tag : ses règles avec d'autres tags (id du terme → règle, None : plus de
    règle) et ce tag dans des modèles (code du modèle → règle, None : reprendre celle du parent)."""
    tags: dict[str, str | None] = {}
    modeles: dict[str, str | None] = {}


class NouveauModele(BaseModel):
    nom: str
    parent: str | None = None
    famille: str | None = None  # celle d'un modèle racine (Événement, Entité, Article)


class NouveauTag(BaseModel):
    """« + Nouveau tag » : son nom, sa définition (un tag est à plat : plus de racines)."""
    nom: str
    definition: str | None = None


class ParentModele(BaseModel):
    parent: str | None = None  # None : modèle racine


class SousElement(BaseModel):
    type: str
    nom: str
    mere: str | None = None  # la fiche de l'arbre sous laquelle la créer (absente : la fiche enregistrée)


class Deplacement(BaseModel):
    enfant: str
    nouvelle: str  # la fiche mère où il va


class SousElements(BaseModel):
    """Sous-éléments changés dans le mode Modifier de la fiche mère (Kothor, 22/12), écrits par son « Enregistrer »."""
    creer: list[SousElement] = []
    rattacher: list[str] = []
    detacher: list[str] = []
    deplacer: list[Deplacement] = []


class Creation(BaseModel):
    type: str
    nom: str
    note: str | None = None
    champs: dict[str, str] = {}
    classements: list[str] = []
    sources: list[str] = []
    extrait: str | None = None
    etat: str = "validée"
    creer_champ: bool = False


class Retrait(BaseModel):
    chemin: str


class Apercus(BaseModel):
    ids: list[str]


class Sujet(BaseModel):
    titre: str = ""
    certitude: str | None = None
    texte: str = ""
    raisonnement: str = ""
    niveau: int | None = None  # celui de son titre, s'il n'est pas celui de l'article


class Article(BaseModel):
    """La note écrite sujet par sujet (mode Modifier), voir ``omnipotent/sujets.py``."""
    introduction: str = ""
    sujets: list[Sujet] = []
    niveau: int = 2


class Modification(BaseModel):
    nom: str | None = None
    alias: list[str] = []
    retirer_alias: list[str] = []
    note: str | None = None
    ajout_note: str | None = None
    champs: dict[str, str] = {}
    retirer_champs: list[str] = []
    proprietes: list[dict[str, str]] = []  # propriétés propres à la fiche à déclarer : {nom, type}
    retirer_proprietes: list[str] = []
    classer: list[str] = []
    declasser: list[str] = []
    etat: str | None = None
    type: str | None = None
    sources: list[str] = []
    extrait: str | None = None
    creer_champ: bool = False
    statut: str | None = None  # statut canonique : réel, canon, hypothèse, prédiction


class Lien(BaseModel):
    relation: str
    cible: str
    sources: list[str] = []
    extrait: str | None = None


class Citation(BaseModel):
    """Une citation ajoutée depuis l'écran (panneau « Citer ») : à toute la fiche, à un passage de sa note ou à une
    de ses propriétés (« NOM » ou « NOM=VALEUR »)."""
    source: str
    sur: str | None = None
    passage: str | None = None
    identifiant: str | None = None
    extrait: str | None = None
    traduction: str | None = None
    commentaire: str | None = None
    sens: str | None = None
    valeur: str | None = None  # ce que la source donne quand elle dit autre chose que la fiche


class ChangementCitation(BaseModel):
    """Changer (``None`` : inchangé, ``""`` : vidé), retirer ou retenir une citation (son rang, sur ``sur``)."""
    sur: str | None = None
    retirer: bool = False
    retenir: bool = False
    sens: str | None = None
    identifiant: str | None = None
    extrait: str | None = None
    traduction: str | None = None
    commentaire: str | None = None
    valeur: str | None = None


class Jointure(BaseModel):
    chemin: str
    nom: str = ""
    legende: str | None = None


class Enregistrement(Modification):
    """Un « Enregistrer » du mode Modifier : les changements de la fiche et ceux de ses liens, d'un bloc."""
    article: Article | None = None  # à la place de ``note``
    lier: list[Lien] = []
    delier: list[Lien] = []
    joindre: list[Jointure] = []  # images envoyées dans le formulaire (en attente), jointes à l'enregistrement
    detacher: list[str] = []
    sous_elements: SousElements | None = None


class Tableau(BaseModel):
    type: str
    colonnes: list[dict] | None = None
    tri: dict | None = None
    filtres: list[dict] = []
    recherche: str | None = None
    decalage: int = 0
    limite: int = 100
    univers: str | None = None
    brouillons: bool = False
    etat: str | None = None


class Vue(BaseModel):
    type: str | None = None
    nom: str | None = None
    definition: dict | None = None


class Envoi(BaseModel):
    message: str


class DemandeRestauration(BaseModel):
    nom: str


class DemandeCopie(BaseModel):
    titre: str = ""


class NomCopie(BaseModel):
    nom: str
    titre: str = ""


class DemandeMiseAJour(BaseModel):
    forcer: bool = False  # mettre à jour malgré les risques annoncés (confirmé dans l'interface)


class DemandeEssai(BaseModel):
    numero: int
    titre: str = ""
    rafraichir: bool = False  # bouton « Mettre à jour les données » de la version d'essai : copie neuve


def voyant(travail: "Travail", a_envoyer_: bool, sauvegarde_auto: float | None, attente: str = "") -> dict:
    """Couleur du voyant à côté de « Synchroniser » : rouge = dernier échec (raison au survol),
    orange = changements en attente, vert = synchronisation automatique active et dernière réussie."""
    if travail.etat["en_cours"]:
        return {"couleur": "en-cours", "texte": "Synchronisation en cours…", "detail": travail.etat["etape"]}
    auto = (f"Synchronisation automatique toutes les {round(sauvegarde_auto / 60)} minutes"
            if sauvegarde_auto else "Synchronisation automatique désactivée")
    if travail.echec:
        return {"couleur": "rouge", "texte": "Échec de la synchronisation", "le": travail.echec["le"],
                "detail": travail.echec["raison"], "complet": travail.echec["detail"]}
    if a_envoyer_:
        return {"couleur": "orange", "texte": "Changements en attente",
                "detail": f"{attente} — {auto}" if attente else auto}
    if travail.reussie_le and sauvegarde_auto:
        return {"couleur": "vert", "texte": "Synchronisé", "le": travail.reussie_le, "detail": auto}
    return {"couleur": "gris", "texte": "Synchronisé" if travail.reussie_le else "Pas encore synchronisé",
            "le": travail.reussie_le, "detail": auto}


class Travail:
    """La récupération tourne en arrière-plan ; l'interface suit son avancement par /api/etat."""

    def __init__(self):
        self.verrou = threading.Lock()
        # une synchronisation et une modification ne se font jamais en même temps : sinon une modification
        # faite pendant l'écriture des fichiers pourrait être comptée comme envoyée sans l'avoir été
        self.ecriture = threading.RLock()
        self.etat = {"en_cours": False, "etape": "", "fait": 0, "total": 0, "erreur": "", "resultat": None,
                     "auto": False, "fini_le": None}
        # pour le voyant : heure de la dernière synchronisation réussie, et dernier échec (effacé à la réussite suivante)
        self.reussie_le: str | None = None
        self.echec: dict | None = None

    def lancer(self, fonction, auto: bool = False) -> bool:
        with self.verrou:
            if self.etat["en_cours"]:
                return False
            self.etat = {"en_cours": True, "etape": "Démarrage", "fait": 0, "total": 0, "erreur": "",
                         "resultat": None, "auto": auto, "fini_le": None}

        def progres(etape: str, fait: int, total: int) -> None:
            self.etat.update(etape=etape, fait=fait, total=total)

        def tourner():
            try:
                with self.ecriture:
                    self.etat["resultat"] = fonction(progres)
            except Exception as e:  # noqa: BLE001 — affiché tel quel dans l'interface
                self.etat["erreur"] = str(e)
            finally:
                fin = datetime.now().astimezone().isoformat(timespec="seconds")
                if self.etat["erreur"]:
                    self.echec = {"le": fin, "raison": raison_echec(self.etat["erreur"]), "detail": self.etat["erreur"]}
                else:
                    self.reussie_le, self.echec = fin, None
                self.etat["fini_le"] = fin
                self.etat["en_cours"] = False

        threading.Thread(target=tourner, daemon=True).start()
        return True


def creer_app(base: str | Path, donnees: str | Path | None = None, auteur: str = "Kothor",
              recuperer_au_demarrage: bool = False, arreter=None, sauvegarde_auto: float | None = None,
              poste: str | None = None, surveillance: float = 120, essais: Essais | None = None,
              fichiers_lecture: list[Path] = (), dossier_copies: str | Path | None = None,
              copie_quotidienne: bool = False, mise_a_jour: MiseAJour | None = None,
              regard_code: float = 600, copies_temoins: str | Path | None = None) -> FastAPI:
    """``recuperer_au_demarrage`` : lance la récupération dès l'ouverture (l'interface affiche l'avancement).
    ``arreter`` : fonction qui arrête le serveur (bouton « Quitter »).
    ``sauvegarde_auto`` : toutes les N secondes, synchronise s'il y a des changements pas encore envoyés.
    ``poste`` (« pc ») : pose la marque de présence à l'ouverture (après la récupération) et la retire
    en quittant ; toutes les ``surveillance`` secondes, regarde si un autre poste travaille (cloud).
    ``essais`` : permet d'essayer la version d'une PR sur une copie de la base (bouton « Essayer une PR »).
    ``fichiers_lecture`` : autres dossiers où lire les fichiers joints (une version d'essai lit ceux des
    vraies données, sans jamais y écrire).
    ``dossier_copies`` : où ranger les copies de sauvegarde datées (par défaut ``omnipotent-copies``, à côté
    des données) ; ``copie_quotidienne`` : en faire une par jour, après la récupération de l'ouverture.
    ``mise_a_jour`` : regarde après chaque synchronisation si le code a une nouvelle version (PR fusionnée)
    et permet de la prendre depuis l'interface (version normale seulement, installée avec git) ; regarde aussi
    toutes les ``regard_code`` secondes.
    ``copies_temoins`` (version d'essai) : dossier de copies témoins, sans les fiches (voir ``copies``), pour
    essayer la page des copies sans toucher les vraies."""
    base = Path(base)
    # fichiers joints (images…) : avec les données, pour qu'ils voyagent avec la synchronisation
    dossier_fichiers = (Path(donnees) if donnees is not None else base.parent) / fichiers.DOSSIER
    # images choisies dans le mode Modifier, pas encore enregistrées : à côté de la base, hors des données
    # (« Annuler » les laisse là, elles ne partent jamais) ; le dossier est vidé à chaque lancement
    dossier_attente = base.parent / fichiers.ATTENTE
    shutil.rmtree(dossier_attente, ignore_errors=True)
    dossiers_fichiers = [dossier_fichiers, dossier_attente, *map(Path, fichiers_lecture)]
    app = FastAPI(title="omnipotent", docs_url="/api/docs", openapi_url="/api/openapi.json")
    travail = Travail()
    app.state.travail = travail

    def lancer_recuperation() -> bool:
        return travail.lancer(lambda progres: recuperer(donnees, base, progres))

    def prendre_nouvelle_version(progres) -> dict | None:
        """Bouton « Mettre à jour » (jamais tout seul, Kothor 15/12) : regarde s'il y a un nouveau code et le
        prend. Une erreur ici n'est pas un échec de la synchronisation."""
        if mise_a_jour is None:
            return None
        progres("Recherche d'une nouvelle version", 0, 0)
        etat = mise_a_jour.regarder()
        if not etat["disponible"] or etat["en_preparation"]:
            return None
        try:
            return mise_a_jour.appliquer(progres)
        except ErreurMiseAJour as e:
            return {"code": "erreur", "erreur": str(e)}

    def lancer_synchronisation(auto: bool = False) -> bool:
        def synchroniser_(progres):
            r = synchroniser(donnees, base, auteur, progres=progres, poste=poste)
            app.state.presences = [m for m in presences(donnees) if m.get("poste") != poste]  # venues avec
            if mise_a_jour is not None:
                # une nouvelle version est seulement annoncée (encadré, bouton « Mettre à jour ») : jamais prise
                # toute seule, même par « Synchroniser » à la main (Kothor, 15/12)
                progres("Recherche d'une nouvelle version", 0, 0)
                mise_a_jour.regarder()
            return r
        return travail.lancer(synchroniser_, auto=auto)

    def regarder_le_code():
        """À l'ouverture, puis régulièrement (la synchronisation automatique ne passe que s'il y a des
        changements à envoyer) : y a-t-il une nouvelle version du code ?"""
        while True:
            if not travail.etat["en_cours"]:
                mise_a_jour.regarder()
            time.sleep(regard_code)

    if mise_a_jour is not None:
        threading.Thread(target=regarder_le_code, daemon=True).start()

    app.state.arret = False  # « Quitter » demandé : le serveur finit son ménage puis s'arrête
    app.state.presences = []  # marques des autres postes (le cloud), vues lors du dernier coup d'œil

    def regarder_presences() -> None:
        """Coup d'œil (simple téléchargement) sur les marques des autres postes, sans gêner une synchronisation."""
        if not travail.ecriture.acquire(blocking=False):
            return
        try:
            app.state.presences = [m for m in presences(donnees, distant=True) if m.get("poste") != poste]
        except Exception:  # noqa: BLE001, S110 — on regardera au tour suivant
            pass
        finally:
            travail.ecriture.release()

    def ouvrir_session(progres):
        r = recuperer(donnees, base, progres)
        progres("Signalement de la présence", 0, 0)
        try:
            poser_presence(donnees, base, poste, auteur)
        except ErreurSynchro:
            pass  # sans conséquence : la marque partira à la prochaine synchronisation, ou pas du tout
        app.state.presences = [m for m in presences(donnees) if m.get("poste") != poste]
        return r

    if recuperer_au_demarrage and donnees is not None:
        if poste:
            travail.lancer(ouvrir_session)
        else:
            lancer_recuperation()

    def surveiller():
        while True:
            time.sleep(surveillance)
            if not travail.etat["en_cours"]:
                regarder_presences()

    if poste and donnees is not None and surveillance:
        threading.Thread(target=surveiller, daemon=True).start()

    def sauvegarder_regulierement():
        while True:
            time.sleep(sauvegarde_auto)
            try:
                if not travail.etat["en_cours"] and a_envoyer(donnees, base):
                    lancer_synchronisation(auto=True)
            except Exception:  # noqa: BLE001, S110 — on retentera au tour suivant
                pass

    if sauvegarde_auto and donnees is not None:
        threading.Thread(target=sauvegarder_regulierement, daemon=True).start()

    # copies de sauvegarde datées ---------------------------------------------------------------------
    if donnees is not None and dossier_copies is None:
        dossier_copies = copies.dossier_par_defaut(donnees)
    app.state.copie = {"en_cours": False, "erreur": "", "derniere": None}

    def faire_copie(raison: str = "à la demande", quotidienne: bool = False, titre: str = "") -> dict | None:
        """Copie en arrière-plan de l'interface : le verrou n'est tenu que pour enregistrer les changements."""
        app.state.copie = {**app.state.copie, "en_cours": True, "erreur": ""}
        try:
            if copies_temoins is not None:
                c = copies.faire_temoin(copies_temoins, raison, titre, fiches=_nombre_de_fiches())
            elif quotidienne:
                c = copies.copie_du_jour(donnees, base, dossier_copies, auteur, verrou=travail.ecriture)
            else:
                c = copies.faire_copie(donnees, base, dossier_copies, raison, auteur, verrou=travail.ecriture,
                                       titre=titre)
                copies.nettoyer(dossier_copies)
            if c is not None:
                app.state.copie["derniere"] = c
            return c
        except Exception as e:  # noqa: BLE001 — affiché sur la page des copies, détail dans omnipotent.log
            traceback.print_exception(e)
            app.state.copie["erreur"] = str(e)
            return None
        finally:
            app.state.copie["en_cours"] = False

    def _nombre_de_fiches() -> int | None:
        try:
            cx = ouvrir(base)
            try:
                return cx.execute("SELECT count(*) FROM objet").fetchone()[0]
            finally:
                cx.close()
        except sqlite3.Error:
            return None

    def copier_chaque_jour():
        time.sleep(1)
        while travail.etat["en_cours"]:  # après la récupération de l'ouverture
            time.sleep(2)
        if base.exists():
            faire_copie(quotidienne=True)

    if copie_quotidienne and donnees is not None:
        threading.Thread(target=copier_chaque_jour, daemon=True).start()

    def ecrire(operation):
        """Fait une modification, en attendant au besoin la fin d'une synchronisation."""
        if not travail.ecriture.acquire(timeout=300):
            raise ed.ErreurEdition("synchronisation en cours : réessayer dans un instant")
        try:
            return operation(ed.Edition(cx(), auteur))
        finally:
            travail.ecriture.release()

    def cx():
        if not base.exists():
            raise ed.ErreurEdition(f"pas de base {base} : lancer d'abord « Récupérer »")
        return ouvrir(base)

    @app.exception_handler(ed.ErreurEdition)
    @app.exception_handler(modeles.ErreurModele)
    @app.exception_handler(ErreurSynchro)
    @app.exception_handler(ErreurEssai)
    @app.exception_handler(ErreurMiseAJour)
    async def erreur(_: Request, e: Exception):
        return JSONResponse(status_code=400, content={"detail": str(e)})

    @app.exception_handler(Exception)
    async def erreur_inattendue(_: Request, e: Exception):
        """Une erreur imprévue : son détail dans omnipotent.log, et un message lisible dans l'interface
        (au lieu de « Internal Server Error ») pour pouvoir la signaler."""
        traceback.print_exception(e)
        return JSONResponse(status_code=500, content={
            "detail": f"Erreur inattendue ({type(e).__name__} : {e}). Le détail est dans omnipotent.log."})

    # lecture -------------------------------------------------------------------------------------
    version = version_code()
    essai = info_essai()  # cette version est-elle un essai de PR ? (bandeau dans l'interface)

    @app.get("/api/etat")
    def etat():
        t = dict(travail.etat)
        reponse = {"auteur": auteur, "base": str(base), "base_presente": base.exists(),
                   "synchro": donnees is not None, "travail": t, "quitter": arreter is not None,
                   "sauvegarde_auto": sauvegarde_auto, "version": version, "arret": app.state.arret, "essai": essai}
        if essais is not None:
            reponse["essais"] = essais.etat_courant()
        if mise_a_jour is not None:
            reponse["mise_a_jour"] = {**mise_a_jour.etat, "risques": mise_a_jour.risques(essais)}
        if donnees is not None and not t["en_cours"]:
            attente = en_attente(donnees, base)
            reponse["a_envoyer"] = bool(attente["texte"])
            reponse["en_attente"] = attente["texte"]  # dit en clair (Quitter, survol du voyant)
        if donnees is not None:
            reponse["voyant"] = voyant(travail, reponse.get("a_envoyer", False), sauvegarde_auto,
                                        reponse.get("en_attente", ""))
            reponse["presences"] = [m for m in map(presence.completer, app.state.presences) if m["active"]]
        return reponse

    @app.get("/api/types")
    def types(univers: str | None = None):
        return ed.lister_types(cx(), univers or None)

    @app.get("/api/calendriers")
    def calendriers_():
        return calendriers.lister(cx())

    @app.get("/api/univers")
    def univers():
        return ed.lister_univers(cx())

    @app.get("/api/types/{code}/champs")
    def champs(code: str):
        return ed.lister_champs(cx(), code)

    @app.get("/api/axes")
    def axes():
        return [dict(r) for r in cx().execute("SELECT code, libelle FROM axe ORDER BY code")]

    @app.get("/api/termes")
    def chercher_termes(q: str, axe: str | None = None, limite: int = 20):
        return ed.chercher_termes(cx(), q, axe or None, limite)

    @app.get("/api/tags")
    def tags_():
        from omnipotent.edition import objets
        return objets.lister_tags(cx())

    @app.get("/api/tags/entrainements")
    def tags_entrainements():
        from omnipotent import tags
        return tags.entrainements(cx())

    @app.get("/api/speciales")
    def speciales_():  # mode « Propriétés spéciales » (consultation) et cadenas du menu de gauche (Kothor, 20/12)
        from omnipotent import speciales
        return {"speciales": speciales.liste(cx()), "imposent": speciales.imposees(cx())}

    @app.get("/api/tag")
    def tag_(id: str):
        from omnipotent.edition import objets
        try:
            return objets.tag(cx(), id)
        except ValueError as e:
            raise HTTPException(404, str(e)) from None

    @app.post("/api/tag/enregistrer")
    def enregistrer_tag(id: str, d: EnregistrementTag):
        from omnipotent.edition import objets
        ecrire(lambda e: e.enregistrer_tag(id, d.tags, d.modeles))
        return objets.tag(cx(), id)

    @app.post("/api/tag/creer")
    def creer_tag(d: NouveauTag):
        return {"id": ecrire(lambda e: e.creer_tag(d.nom, d.definition or None))}

    @app.get("/api/axes/{code}/termes")
    def termes(code: str):
        return ed.lister_termes(cx(), code)

    @app.get("/api/chercher")
    def chercher(q: str, type: str | None = None, limite: int = 30, univers: str | None = None,
                 tags: str | None = None):
        return ed.chercher(cx(), q, type or None, limite, univers or None,
                           [t for t in (tags or "").split(",") if t.strip()] or None)

    @app.get("/api/au-hasard")
    def au_hasard(univers: str | None = None, types: str | None = None):
        return ed.fiche_au_hasard(cx(), univers or None, types or None)

    @app.get("/api/objets")
    def objets(type: str, decalage: int = 0, limite: int = 100, filtre: str | None = None):
        return ed.lister(cx(), type, decalage, min(limite, 500), filtre)

    @app.get("/api/objets/{ref}")
    def lire(ref: str, tout: bool = False):
        c = cx()
        return ed.fiche(c, ed.resoudre(c, ref), None if tout else 100)

    # sous-éléments (rôle parent, Kothor 22/12) : l'arbre d'une fiche, niveau par niveau
    @app.get("/api/objets/{ref}/sous-elements")
    def sous_elements(ref: str, tri: str = "date", decalage: int = 0, limite: int = 50, tout_compter: bool = False):
        from omnipotent.edition import hierarchie
        c = cx()
        return hierarchie.sous_elements(c, ed.resoudre(c, ref), tri, max(decalage, 0), min(max(limite, 1), 500),
                                        tout_compter)

    @app.get("/api/objets/{ref}/modeles-enfants")
    def modeles_enfants(ref: str):
        from omnipotent.edition import hierarchie
        return hierarchie.modeles_enfants(cx(), ref)

    @app.get("/api/objets/{ref}/frise")
    def frise(ref: str):
        c = cx()
        return ed.frise_a_montrer(c, ed.resoudre(c, ref))

    @app.get("/api/objets/{ref}/historique")
    def historique(ref: str):
        c = cx()
        return ed.historique(c, ed.resoudre(c, ref))

    @app.get("/api/derniers-changements")
    def derniers_changements(limite: int = 100, auteur: str | None = None):
        return ed.derniers_changements(cx(), min(max(limite, 1), 500), auteur or None)

    @app.post("/api/apercus")
    def apercus(d: Apercus):
        return ed.apercus(cx(), d.ids[:100])

    @app.get("/api/objets/{ref}/types-relation")
    def types_relation(ref: str):
        return ed.types_relation_proposes(cx(), ref)  # selon le modèle du type de la fiche

    @app.get("/api/modeles/{code}")
    def modele(code: str):
        c = cx()
        m = modeles.modele(c, code)
        libelles = ed.libelles_types(c)
        m["libelle"] = libelles.get(m["type"], m["type"])  # « Histoire » pour Événement
        m["ascendance_libelles"] = [libelles.get(t, t) for t in m["ascendance"]]
        from omnipotent import tags as tags_
        m["tags"] = tags_.lignes_modele(c, modeles._type_id(c, m["type"]))  # ses tags obligatoires (et d'où)
        r = c.execute("SELECT id FROM terme WHERE modele_id = ?", (modeles._type_id(c, m["type"]),)).fetchone()
        m["tag_du_modele"] = r[0] if r else None  # « Passer au tag correspondant » (Kothor, 18/12)
        from omnipotent.edition import objets
        lies = objets.modeles_lies(c)  # vers quel modèle mène chaque ligne « lien » (lien vers l'aperçu)
        from omnipotent import cibles
        filtres = cibles.lignes(c, modeles._type_id(c, m["type"]))  # « fiches · tag X » posé ici ou hérité
        tid = modeles._type_id(c, m["type"])
        doubles = cibles.doubles(c, tid, [p["lien"] for p in m["liens"] if p.get("nature") == "lien"])
        for p in m["liens"]:
            if p.get("nature") == "lien":
                p["vers"] = lies.get(p["lien"], [])
                p["cibles"] = filtres.get(p["lien"])
                if p["lien"] in doubles:  # lien double : son nom et ses modèles de l'autre côté (colonne Origine)
                    d = doubles[p["lien"]]
                    p["double"] = {**d, "modeles": [libelles.get(x, x) for x in d["modeles"]]}
        return m

    @app.get("/api/modeles/{code}/defauts")
    def defauts(code: str, lien: str):
        return modeles.fiches_en_defaut(cx(), code, lien)

    @app.get("/api/modeles/{code}/fiches")
    def fiches_lien(code: str, lien: str, avec: bool = True):
        return modeles.fiches_lien(cx(), code, lien, avec)

    @app.post("/api/modeles/{code}/regles")
    def regler(code: str, d: Regles):
        ecrire(lambda e: e.regler_liens(code, d.regles))
        return modele(code)

    @app.post("/api/modeles/{code}/limites")
    def limiter(code: str, d: Limites):
        ecrire(lambda e: e.limiter(code, d.limites, d.minimums))
        return modele(code)

    @app.post("/api/modeles/{code}/encart")
    def regler_encart(code: str, d: Encart):
        ecrire(lambda e: e.regler_encart(code, d.lignes))
        return modele(code)

    @app.post("/api/modeles/{code}/refus-revers")
    def refus_revers(code: str, d: Revers):
        e = ed.Edition(cx(), "lecture")
        if d.cle and d.renommer:
            return {"refus": e.refus_renommer(code, d.cle, d.nom)}
        if d.cle:
            return {"refus": e.refus_changer_revers(code, d.cle, d.revers)}
        return {"refus": e.refus_revers(code, d.nom, d.tags, d.revers)}

    @app.post("/api/modeles/{code}/calcul/apercu")
    def apercu_calcul(code: str, d: Calcul):
        """Ce que donnerait un calcul pas encore enregistré sur deux fiches du modèle ; ``refus`` : pourquoi il ne
        marche pas (rien n'est écrit)."""
        try:
            return {"exemples": ed.Edition(cx(), "lecture").apercu_calcul(code, d.recette, d.entrees, d.tags)}
        except ed.ErreurEdition as e:
            return {"exemples": [], "refus": str(e)}

    @app.get("/api/modeles/{code}/calcul/suite")
    def suite_calcul(code: str, entree: str):
        try:
            return ed.Edition(cx(), "lecture").suite_calcul(code, entree)
        except ed.ErreurEdition:
            return []

    @app.post("/api/modeles/{code}/enregistrer")
    def enregistrer_modele(code: str, d: EnregistrementModele):
        encart = d.encart if "encart" in d.model_fields_set else ed.INCHANGE
        ordre = d.ordre if "ordre" in d.model_fields_set else ed.INCHANGE
        ecrire(lambda e: e.enregistrer_modele(code, d.regles, encart, d.limites, d.minimums, ordre, d.tags,
                                              d.proprietes, d.retirer, d.cibles, nouveaux_tags=d.nouveaux_tags,
                                              valeurs=d.valeurs, revers=d.revers, noms=d.noms, fiches=d.fiches,
                                              choix=d.choix, calculs=d.calculs))
        return modele(code)

    @app.post("/api/modeles")
    def nouveau_modele(d: NouveauModele):
        ecrire(lambda e: e.creer_modele(d.nom, d.parent or None, famille=d.famille or None))
        return modele(" ".join(d.nom.split()))

    @app.post("/api/modeles/{code}/parent")
    def ranger_modele(code: str, d: ParentModele):
        ecrire(lambda e: e.deplacer_modele(code, d.parent or None))
        return modele(code)

    @app.get("/api/types-relation")
    def tous_types_relation():
        return ed.lister_types_relation(cx())

    # édition -------------------------------------------------------------------------------------
    @app.post("/api/objets")
    def creer(d: Creation):
        o = ecrire(lambda e: e.creer(d.type, d.nom, d.note, d.champs, d.classements, d.sources,
                                     d.extrait, d.etat, d.creer_champ))
        return {"id": o}

    @app.patch("/api/objets/{ref}")
    def modifier(ref: str, d: Modification):
        o = ecrire(lambda e: e.modifier(
            ref, nom=d.nom, alias=d.alias, retirer_alias=d.retirer_alias, note=d.note, ajout_note=d.ajout_note,
            champs=d.champs, retirer_champs=d.retirer_champs, classer=d.classer, declasser=d.declasser,
            etat=d.etat, type_code=d.type, sources=d.sources, extrait=d.extrait, creer_champ=d.creer_champ,
            statut=d.statut, proprietes=d.proprietes, retirer_proprietes=d.retirer_proprietes))
        return {"id": o}

    @app.post("/api/objets/{ref}/enregistrer")
    def enregistrer(ref: str, d: Enregistrement):
        modif = d.model_dump(exclude={"lier", "delier", "joindre", "detacher", "sous_elements"}, exclude_defaults=True)
        if "type" in modif:
            modif["type_code"] = modif.pop("type")
        if modif.pop("article", None) is not None:
            modif["note"] = sujets.depuis_l_ecran(**d.article.model_dump())
        for x in d.joindre:
            if fichiers.trouver([dossier_attente, dossier_fichiers], x.chemin) is None:
                raise ed.ErreurEdition(f"image « {x.nom or x.chemin} » introuvable : l'ajouter à nouveau")
        o = ecrire(lambda e: e.enregistrer(ref, modif, [x.model_dump() for x in d.lier],
                                           [x.model_dump() for x in d.delier],
                                           [x.model_dump() for x in d.joindre], d.detacher,
                                           d.sous_elements.model_dump() if d.sous_elements else None))
        for x in d.joindre:  # enregistré : l'image rejoint les données (et partira à la synchronisation)
            fichiers.deplacer(dossier_attente, dossier_fichiers, x.chemin)
        return {"id": o}

    @app.post("/api/objets/{ref}/liens")
    def lier(ref: str, d: Lien):
        return {"id": ecrire(lambda e: e.lier(ref, d.relation, d.cible, d.sources, d.extrait))}

    @app.post("/api/objets/{ref}/liens/retirer")
    def delier(ref: str, d: Lien):
        return {"id": ecrire(lambda e: e.delier(ref, d.relation, d.cible))}

    # citations (panneau « Citer » de la fiche) ---------------------------------------------------------
    @app.get("/api/objets/{ref}/citables")
    def citables(ref: str):
        """Les propriétés remplies que l'on peut citer : nom et valeur (une ligne par valeur ou fiche liée)."""
        c = cx()
        return [{"nom": p["nom"], "valeur": p["valeur"], "lien": p["table"] != "valeur"}
                for p in citations_fiche.proprietes_citables(c, ed.resoudre(c, ref))]

    api_sources.ajouter(app, cx, ecrire, dossier_fichiers, dossiers_fichiers)

    @app.post("/api/objets/{ref}/citations")
    def citer(ref: str, d: Citation):
        n = ecrire(lambda e: e.citer(ref, [d.source], d.extrait or None, d.sur or None, d.identifiant or None,
                                     d.traduction or None, d.commentaire or None, d.sens or None,
                                     d.passage or None, d.valeur or None))
        return {"ajoutees": n}

    @app.post("/api/objets/{ref}/citations/{rang}")
    def changer_citation(ref: str, rang: int, d: ChangementCitation):
        o = ecrire(lambda e: e.modifier_citation(
            ref, rang, sur=d.sur or None, retirer=d.retirer, role=d.sens or None, retenir=d.retenir,
            localisation=d.identifiant, extrait=d.extrait, traduction=d.traduction, commentaire=d.commentaire,
            valeur=d.valeur))
        return {"id": o}

    @app.post("/api/objets/{ref}/supprimer")
    def supprimer(ref: str):
        return {"id": ecrire(lambda e: e.supprimer(ref))}

    @app.post("/api/objets/{ref}/restaurer")
    def restaurer(ref: str):
        return {"id": ecrire(lambda e: e.restaurer(ref))}

    # fichiers joints -------------------------------------------------------------------------------
    @app.get("/api/fichiers/{chemin:path}")
    def lire_fichier(chemin: str):
        f = fichiers.trouver(dossiers_fichiers, chemin)
        if f is None:
            raise HTTPException(404, "fichier introuvable (pas encore récupéré ?)")
        # le navigateur ne doit jamais l'exécuter comme une page (une image SVG peut contenir du code)
        return FileResponse(f, media_type=fichiers.type_mime(f.name) or "application/octet-stream",
                            headers={"Content-Security-Policy": "sandbox", "X-Content-Type-Options": "nosniff",
                                     "Cache-Control": "max-age=31536000, immutable"})

    @app.get("/api/tableaux/{chemin:path}")
    def lire_tableau(chemin: str, repere: str | None = None, debut: int | None = None, nombre: int = 100):
        """Un jeu de données joint à une source, en tableau ; ``repere`` : la ligne citée (surlignée)."""
        f = fichiers.trouver(dossiers_fichiers, chemin)
        if f is None or not tableaux.est_tableau(f.name):
            raise HTTPException(404, "jeu de données introuvable (pas encore récupéré ?)")
        try:
            r = tableaux.extrait(f, repere, debut, nombre)
        except tableaux.ErreurTableau as e:
            raise HTTPException(422, str(e)) from None
        r["fiches"] = ed.fiches_du_fichier(cx(), chemin)
        return {"chemin": chemin, "url": fichiers.URL + chemin, "repere": repere, **r}

    @app.post("/api/fichiers")
    async def deposer(request: Request, nom: str):
        """Une image choisie dans le mode Modifier : gardée en attente, jointe seulement par « Enregistrer »."""
        contenu = await request.body()
        try:
            chemin = fichiers.ranger(dossier_attente, contenu, nom)
        except fichiers.ErreurFichier as e:
            raise ed.ErreurEdition(str(e)) from None
        return {"chemin": chemin, "url": fichiers.URL + chemin, "legende": nom, "image": True}

    @app.post("/api/objets/{ref}/fichiers")
    async def joindre(ref: str, request: Request, nom: str, legende: str | None = None):
        contenu = await request.body()  # le fichier lui-même, tel quel (pas de formulaire)

        def faire():
            try:
                chemin = fichiers.ranger(dossier_fichiers, contenu, nom, tableaux=True)
            except fichiers.ErreurFichier as e:
                raise ed.ErreurEdition(str(e)) from None
            return {"id": ecrire(lambda e: e.joindre(ref, chemin, nom, legende)), "chemin": chemin}
        return await run_in_threadpool(faire)  # l'écriture peut attendre la fin d'une synchronisation

    @app.post("/api/objets/{ref}/fichiers/retirer")
    def detacher(ref: str, d: Retrait):
        return {"id": ecrire(lambda e: e.detacher(ref, d.chemin))}

    @app.get("/api/corbeille")
    def corbeille():
        return ed.corbeille(cx())

    # vues -----------------------------------------------------------------------------------------------
    @app.get("/api/types/{code}/colonnes")
    def colonnes(code: str):
        return vues.colonnes_disponibles(cx(), code)

    @app.post("/api/tableau")
    def tableau(d: Tableau):
        return vues.tableau(cx(), d.type, d.colonnes, d.tri, d.filtres, d.recherche, max(0, d.decalage),
                            min(max(1, d.limite), 500), univers=d.univers or None,
                            brouillons=d.brouillons, etat=d.etat)

    @app.get("/api/onglets-etats")
    def lister_onglets_etats():
        from omnipotent.edition.commun import onglets_etats
        return onglets_etats()

    @app.get("/api/vues")
    def lister_vues(type: str):
        return vues.lister_vues(cx(), type)

    @app.post("/api/vues")
    def creer_vue(d: Vue):
        if not d.type or not (d.nom or "").strip():
            raise HTTPException(400, "type et nom de la vue nécessaires")
        return {"id": ecrire(lambda e: vues.creer_vue(e, d.type, d.nom.strip(), d.definition or {}))}

    @app.patch("/api/vues/{ref}")
    def modifier_vue(ref: str, d: Vue):
        try:
            return {"id": ecrire(lambda e: vues.modifier_vue(e, ref, d.nom, d.definition))}
        except ed.ErreurEdition as e:
            if "rien à modifier" in str(e):
                return {"id": ref}
            raise

    # synchronisation -----------------------------------------------------------------------------
    @app.post("/api/synchro/recuperer")
    def synchro_recuperer():
        if donnees is None:
            raise HTTPException(400, "pas de dossier de données configuré")
        return {"lance": lancer_recuperation()}  # avancement : /api/etat

    @app.post("/api/synchro")
    def synchro():
        """Récupère puis envoie (bouton « Synchroniser ») ; avancement : /api/etat. Un nouveau code est
        seulement annoncé (/api/etat, « mise_a_jour ») : il se prend avec « Mettre à jour »."""
        if donnees is None:
            raise HTTPException(400, "pas de dossier de données configuré")
        return {"lance": lancer_synchronisation()}

    @app.post("/api/mise-a-jour")
    def mettre_a_jour_(d: DemandeMiseAJour):
        """Bouton « Mettre à jour » : synchronise, puis prend le nouveau code et redémarre omnipotent. Avec des
        risques annoncés, il faut ``forcer`` (l'interface demande d'abord confirmation)."""
        if mise_a_jour is None:
            raise HTTPException(400, "mise à jour impossible ici (seulement depuis la version normale, "
                                     "installée avec git)")
        risques = mise_a_jour.risques(essais)
        if risques and not d.forcer:
            raise ErreurMiseAJour("Mettre à jour maintenant pose problème : " + " ; ".join(risques) + ".")

        def synchroniser_puis_mettre_a_jour(progres):
            r = synchroniser(donnees, base, auteur, progres=progres, poste=poste) if donnees is not None else {}
            r["mise_a_jour"] = prendre_nouvelle_version(progres) or {
                "code": "erreur", "erreur": mise_a_jour.etat.get("erreur") or (
                    "la nouvelle version est encore en préparation sur GitHub : réessayer dans quelques minutes"
                    if mise_a_jour.etat.get("en_preparation") else "pas de nouvelle version")}
            return r

        if not travail.lancer(synchroniser_puis_mettre_a_jour):
            raise HTTPException(400, "une synchronisation est en cours : réessayer dans un instant")
        return {"lance": True}

    @app.post("/api/synchro/envoyer")
    def synchro_envoyer(d: Envoi):
        if donnees is None:
            raise HTTPException(400, "pas de dossier de données configuré")
        if not d.message.strip():
            raise HTTPException(400, "un message est nécessaire")
        if travail.etat["en_cours"]:
            raise HTTPException(400, "une synchronisation est en cours : attendre qu'elle se termine")
        with travail.ecriture:
            return {"envoye": envoyer(donnees, base, d.message.strip(), auteur, poste)}

    # copies de sauvegarde ------------------------------------------------------------------------
    def dossier_copies_():
        if copies_temoins is not None:
            return copies_temoins
        if donnees is None:
            raise HTTPException(400, "pas de copies de sauvegarde ici (version d'essai, ou pas de dossier de données)")
        return dossier_copies

    @app.get("/api/copies")
    def lister_copies():
        dossier = dossier_copies_()
        return {"dossier": str(Path(dossier).resolve()), "copies": copies.lister(dossier), **app.state.copie,
                "temoins": copies_temoins is not None,
                "garder": {"par_sorte": copies.PAR_SORTE, "semaines": copies.SEMAINES, "nommees": copies.NOMMEES,
                           "longueur_nom": copies.LONGUEUR_NOM}}

    @app.post("/api/copies")
    def nouvelle_copie(d: DemandeCopie | None = None):
        dossier = dossier_copies_()
        if app.state.copie["en_cours"]:
            raise HTTPException(400, "une copie est déjà en cours : attendre qu'elle se termine")
        try:
            titre = copies.verifier_titre(Path(dossier), d.titre) if d and d.titre.strip() else ""
        except copies.ErreurCopie as e:
            raise HTTPException(400, str(e)) from e
        app.state.copie["en_cours"] = True  # tout de suite, pour la page qui suit l'avancement
        threading.Thread(target=faire_copie, kwargs={"titre": titre}, daemon=True).start()
        return {"lance": True}

    def copies_libres():
        if app.state.copie["en_cours"]:
            raise HTTPException(400, "une copie est en cours : attendre qu'elle se termine")
        if travail.etat["en_cours"]:
            raise HTTPException(400, "une synchronisation ou une restauration est en cours : réessayer dans un instant")

    @app.post("/api/copies/nommer")
    def nommer_copie(d: NomCopie):
        dossier = dossier_copies_()
        copies_libres()
        try:
            return copies.nommer(dossier, d.nom, d.titre)
        except copies.ErreurCopie as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/copies/supprimer")
    def supprimer_copie(d: DemandeRestauration):
        dossier = dossier_copies_()
        copies_libres()
        try:
            copies.supprimer(dossier, d.nom)
        except copies.ErreurCopie as e:
            raise HTTPException(400, str(e)) from e
        return {"supprime": d.nom}

    @app.post("/api/copies/restaurer")
    def restaurer_copie(d: DemandeRestauration):
        dossier = dossier_copies_()
        if copies_temoins is not None:
            raise HTTPException(400, "pas de restauration dans une version d'essai : ce sont des copies témoins, "
                                     "sans les fiches")
        if app.state.copie["en_cours"]:
            raise HTTPException(400, "une copie est en cours : attendre qu'elle se termine")
        if not copies.NOM.match(d.nom) or not (Path(dossier) / d.nom).is_file():
            raise HTTPException(400, f"copie introuvable : {d.nom}")

        def restaurer_puis_envoyer(progres):
            r = copies.restaurer(donnees, base, dossier, d.nom, auteur, progres=progres)
            r["recupere"] = True  # la base a changé : l'interface recharge la page
            try:
                r["envoi"] = synchroniser(donnees, base, auteur, progres=progres, poste=poste)
            except ErreurSynchro as e:  # restauré ici ; l'envoi se refera à la prochaine synchronisation
                r["envoi"] = {"erreur": str(e)}
            return r

        if not travail.lancer(restaurer_puis_envoyer):
            raise HTTPException(400, "une synchronisation est en cours : réessayer dans un instant")
        return {"lance": True}

    # essayer une PR ------------------------------------------------------------------------------
    def essais_():
        if essais is None:
            raise HTTPException(400, "essai de PR impossible ici (seulement depuis la version normale, "
                                     "installée avec git)")
        return essais

    def copier_hors_synchro(source, cible):
        from omnipotent.essai import copier_base
        if not travail.ecriture.acquire(timeout=600):
            raise ErreurEssai("synchronisation en cours : réessayer dans un instant")
        try:
            copier_base(source, cible)
        finally:
            travail.ecriture.release()

    @app.get("/api/essais/prs")
    def essais_prs():
        essais_().copier_en_avance(copier_hors_synchro)  # pendant que Kothor choisit : la copie se prépare
        return essais_().lister()

    @app.post("/api/essais/lancer")
    def essais_lancer(d: DemandeEssai):
        return {"lance": essais_().lancer(d.numero, d.titre, copier=copier_hors_synchro, rafraichir=d.rafraichir)}

    @app.post("/api/essais/fermer")
    def essais_fermer():
        return {"ferme": essais_().fermer()}

    @app.post("/api/arreter")
    def quitter():
        if arreter is None:
            raise HTTPException(400, "arrêt impossible d'ici : fermer la fenêtre du programme")
        if app.state.arret:
            return {"arrete": True}
        app.state.arret = True

        def fermer():
            """Le ménage de fin (version d'essai, retrait de la marque de présence : un envoi, parfois précédé
            d'une récupération si le cloud a envoyé entre-temps, ou l'attente d'une synchronisation en
            cours) se fait après la réponse : la fenêtre se ferme tout de suite."""
            try:
                if essais is not None:
                    try:
                        essais.fermer()  # la version d'essai ne survit pas à la version normale
                    except Exception:  # noqa: BLE001, S110
                        pass
                if poste and donnees is not None and travail.ecriture.acquire(timeout=60):
                    try:
                        retirer_presence(donnees, base, poste, auteur)
                    except Exception:  # noqa: BLE001, S110 — la marque se périmera d'elle-même
                        pass
                    finally:
                        travail.ecriture.release()
            finally:
                arreter()

        threading.Thread(target=fermer, daemon=False).start()
        return {"arrete": True}

    # interface -----------------------------------------------------------------------------------
    if (STATIQUE / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=STATIQUE / "assets"), name="assets")

        @app.get("/favicon.ico", include_in_schema=False)
        def icone_ico():
            # demandée d'office par certains navigateurs : le logo, plutôt que la page de l'appli
            if ICONE_ICO.is_file():
                return FileResponse(ICONE_ICO, media_type="image/x-icon", headers={"Cache-Control": "no-cache"})
            return FileResponse(STATIQUE / "logo.svg", media_type="image/svg+xml",
                                headers={"Cache-Control": "no-cache"})

        @app.get("/{chemin:path}", include_in_schema=False)
        def interface(chemin: str):
            if chemin.startswith("api/"):
                raise HTTPException(404)
            fichier = (STATIQUE / chemin).resolve()
            # logo, page : même nom d'une version à l'autre, donc le navigateur doit redemander s'ils ont
            # changé (sinon il garde l'ancien logo) ; les fichiers de /assets ont un nom qui change, eux.
            frais = {"Cache-Control": "no-cache"}
            if chemin and chemin != "index.html" and fichier.is_file() and fichier.is_relative_to(STATIQUE.resolve()):
                return FileResponse(fichier, headers=frais)
            return HTMLResponse(page_interface(), headers=frais)

    return app
