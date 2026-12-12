"""API locale (JSON) d'omnipotent, et service de l'interface dans le navigateur.

Tout passe par les fonctions de ``omnipotent.edition`` : l'interface, la ligne de commande et
plus tard Claudine font les mêmes opérations, avec le même historique. L'API n'écoute que sur
la machine elle-même (127.0.0.1) : rien n'est exposé au réseau.
"""

import hashlib
import threading
import time
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from omnipotent import edition as ed
from omnipotent import vues
from omnipotent.base import ouvrir
from omnipotent.synchro import ErreurSynchro, a_envoyer, envoyer, recuperer, synchroniser

STATIQUE = Path(__file__).parent / "statique"


def version_code() -> str:
    """Empreinte du code installé (Python + interface construite).

    Un serveur lancé avant une mise à jour garde l'ancienne empreinte : le lanceur la compare à
    celle des fichiers sur le disque et redémarre le serveur quand elles diffèrent.
    """
    h = hashlib.sha256()
    dossier = Path(__file__).parent
    fichiers = sorted(dossier.rglob("*.py")) + [STATIQUE / "index.html"]
    for f in fichiers:
        if f.is_file() and "__pycache__" not in f.parts:
            h.update(f.relative_to(dossier).as_posix().encode())
            h.update(f.read_bytes())
    return h.hexdigest()[:12]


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


class Modification(BaseModel):
    nom: str | None = None
    alias: list[str] = []
    retirer_alias: list[str] = []
    note: str | None = None
    ajout_note: str | None = None
    champs: dict[str, str] = {}
    retirer_champs: list[str] = []
    classer: list[str] = []
    declasser: list[str] = []
    etat: str | None = None
    type: str | None = None
    sources: list[str] = []
    extrait: str | None = None
    creer_champ: bool = False


class Lien(BaseModel):
    relation: str
    cible: str
    sources: list[str] = []
    extrait: str | None = None


class Tableau(BaseModel):
    type: str
    colonnes: list[dict] | None = None
    tri: dict | None = None
    filtres: list[dict] = []
    recherche: str | None = None
    decalage: int = 0
    limite: int = 100
    univers: str | None = None


class Vue(BaseModel):
    type: str | None = None
    nom: str | None = None
    definition: dict | None = None


class Envoi(BaseModel):
    message: str


class Travail:
    """La récupération tourne en arrière-plan ; l'interface suit son avancement par /api/etat."""

    def __init__(self):
        self.verrou = threading.Lock()
        # une synchronisation et une modification ne se font jamais en même temps : sinon une modification
        # faite pendant l'écriture des fichiers pourrait être comptée comme envoyée sans l'avoir été
        self.ecriture = threading.RLock()
        self.etat = {"en_cours": False, "etape": "", "fait": 0, "total": 0, "erreur": "", "resultat": None,
                     "auto": False, "fini_le": None}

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
                self.etat["fini_le"] = datetime.now().astimezone().isoformat(timespec="seconds")
                self.etat["en_cours"] = False

        threading.Thread(target=tourner, daemon=True).start()
        return True


def creer_app(base: str | Path, donnees: str | Path | None = None, auteur: str = "Kothor",
              recuperer_au_demarrage: bool = False, arreter=None, sauvegarde_auto: float | None = None) -> FastAPI:
    """``recuperer_au_demarrage`` : lance la récupération dès l'ouverture (l'interface affiche l'avancement).
    ``arreter`` : fonction qui arrête le serveur (bouton « Quitter »).
    ``sauvegarde_auto`` : toutes les N secondes, synchronise s'il y a des changements pas encore envoyés."""
    base = Path(base)
    app = FastAPI(title="omnipotent", docs_url="/api/docs", openapi_url="/api/openapi.json")
    travail = Travail()
    app.state.travail = travail

    def lancer_recuperation() -> bool:
        return travail.lancer(lambda progres: recuperer(donnees, base, progres))

    def lancer_synchronisation(auto: bool = False) -> bool:
        return travail.lancer(lambda progres: synchroniser(donnees, base, auteur, progres=progres), auto=auto)

    if recuperer_au_demarrage and donnees is not None:
        lancer_recuperation()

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
    @app.exception_handler(ErreurSynchro)
    async def erreur(_: Request, e: Exception):
        return JSONResponse(status_code=400, content={"detail": str(e)})

    # lecture -------------------------------------------------------------------------------------
    version = version_code()

    @app.get("/api/etat")
    def etat():
        t = dict(travail.etat)
        reponse = {"auteur": auteur, "base": str(base), "base_presente": base.exists(),
                   "synchro": donnees is not None, "travail": t, "quitter": arreter is not None,
                   "sauvegarde_auto": sauvegarde_auto, "version": version}
        if donnees is not None and not t["en_cours"]:
            reponse["a_envoyer"] = a_envoyer(donnees, base)
        return reponse

    @app.get("/api/types")
    def types(univers: str | None = None):
        return ed.lister_types(cx(), univers or None)

    @app.get("/api/univers")
    def univers():
        return ed.lister_univers(cx())

    @app.get("/api/types/{code}/champs")
    def champs(code: str):
        return ed.lister_champs(cx(), code)

    @app.get("/api/axes")
    def axes():
        return [dict(r) for r in cx().execute("SELECT code, libelle FROM axe ORDER BY code")]

    @app.get("/api/axes/{code}/termes")
    def termes(code: str):
        return ed.lister_termes(cx(), code)

    @app.get("/api/chercher")
    def chercher(q: str, type: str | None = None, limite: int = 30, univers: str | None = None):
        return ed.chercher(cx(), q, type or None, limite, univers or None)

    @app.get("/api/objets")
    def objets(type: str, decalage: int = 0, limite: int = 100, filtre: str | None = None):
        return ed.lister(cx(), type, decalage, min(limite, 500), filtre)

    @app.get("/api/objets/{ref}")
    def lire(ref: str, tout: bool = False):
        c = cx()
        return ed.fiche(c, ed.resoudre(c, ref), None if tout else 100)

    @app.get("/api/objets/{ref}/historique")
    def historique(ref: str):
        c = cx()
        return ed.historique(c, ed.resoudre(c, ref))

    @app.get("/api/objets/{ref}/types-relation")
    def types_relation(ref: str):
        return [t for t in ed.lister_types_relation(cx(), ref) if t["usages"]]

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
            etat=d.etat, type_code=d.type, sources=d.sources, extrait=d.extrait, creer_champ=d.creer_champ))
        return {"id": o}

    @app.post("/api/objets/{ref}/liens")
    def lier(ref: str, d: Lien):
        return {"id": ecrire(lambda e: e.lier(ref, d.relation, d.cible, d.sources, d.extrait))}

    @app.post("/api/objets/{ref}/liens/retirer")
    def delier(ref: str, d: Lien):
        return {"id": ecrire(lambda e: e.delier(ref, d.relation, d.cible))}

    @app.post("/api/objets/{ref}/supprimer")
    def supprimer(ref: str):
        return {"id": ecrire(lambda e: e.supprimer(ref))}

    @app.post("/api/objets/{ref}/restaurer")
    def restaurer(ref: str):
        return {"id": ecrire(lambda e: e.restaurer(ref))}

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
                            min(max(1, d.limite), 500), univers=d.univers or None)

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
        """Récupère puis envoie (bouton « Synchroniser ») ; avancement : /api/etat."""
        if donnees is None:
            raise HTTPException(400, "pas de dossier de données configuré")
        return {"lance": lancer_synchronisation()}

    @app.post("/api/synchro/envoyer")
    def synchro_envoyer(d: Envoi):
        if donnees is None:
            raise HTTPException(400, "pas de dossier de données configuré")
        if not d.message.strip():
            raise HTTPException(400, "un message est nécessaire")
        if travail.etat["en_cours"]:
            raise HTTPException(400, "une synchronisation est en cours : attendre qu'elle se termine")
        with travail.ecriture:
            return {"envoye": envoyer(donnees, base, d.message.strip(), auteur)}

    @app.post("/api/arreter")
    def quitter():
        if arreter is None:
            raise HTTPException(400, "arrêt impossible d'ici : fermer la fenêtre du programme")
        arreter()
        return {"arrete": True}

    # interface -----------------------------------------------------------------------------------
    if (STATIQUE / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=STATIQUE / "assets"), name="assets")

        @app.get("/{chemin:path}", include_in_schema=False)
        def interface(chemin: str):
            if chemin.startswith("api/"):
                raise HTTPException(404)
            fichier = (STATIQUE / chemin).resolve()
            if chemin and fichier.is_file() and fichier.is_relative_to(STATIQUE.resolve()):
                return FileResponse(fichier)  # logo, etc.
            return FileResponse(STATIQUE / "index.html")

    return app
