"""API locale (JSON) d'omnipotent, et service de l'interface dans le navigateur.

Tout passe par les fonctions de ``omnipotent.edition`` : l'interface, la ligne de commande et
plus tard Claudine font les mêmes opérations, avec le même historique. L'API n'écoute que sur
la machine elle-même (127.0.0.1) : rien n'est exposé au réseau.
"""

import threading
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from omnipotent import edition as ed
from omnipotent.base import ouvrir
from omnipotent.synchro import ErreurSynchro, a_envoyer, envoyer, recuperer

STATIQUE = Path(__file__).parent / "statique"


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


class Envoi(BaseModel):
    message: str


class Travail:
    """La récupération tourne en arrière-plan ; l'interface suit son avancement par /api/etat."""

    def __init__(self):
        self.verrou = threading.Lock()
        self.etat = {"en_cours": False, "etape": "", "fait": 0, "total": 0, "erreur": "", "resultat": None}

    def lancer(self, fonction) -> bool:
        with self.verrou:
            if self.etat["en_cours"]:
                return False
            self.etat = {"en_cours": True, "etape": "Démarrage", "fait": 0, "total": 0, "erreur": "",
                         "resultat": None}

        def progres(etape: str, fait: int, total: int) -> None:
            self.etat.update(etape=etape, fait=fait, total=total)

        def tourner():
            try:
                self.etat["resultat"] = fonction(progres)
            except Exception as e:  # noqa: BLE001 — affiché tel quel dans l'interface
                self.etat["erreur"] = str(e)
            finally:
                self.etat["en_cours"] = False

        threading.Thread(target=tourner, daemon=True).start()
        return True


def creer_app(base: str | Path, donnees: str | Path | None = None, auteur: str = "Kothor",
              recuperer_au_demarrage: bool = False, arreter=None) -> FastAPI:
    """``recuperer_au_demarrage`` : lance la récupération dès l'ouverture (l'interface affiche l'avancement).
    ``arreter`` : fonction qui arrête le serveur (bouton « Quitter »)."""
    base = Path(base)
    app = FastAPI(title="omnipotent", docs_url="/api/docs", openapi_url="/api/openapi.json")
    travail = Travail()
    app.state.travail = travail

    def lancer_recuperation() -> bool:
        return travail.lancer(lambda progres: recuperer(donnees, base, progres))

    if recuperer_au_demarrage and donnees is not None:
        lancer_recuperation()

    def cx():
        if not base.exists():
            raise ed.ErreurEdition(f"pas de base {base} : lancer d'abord « Récupérer »")
        return ouvrir(base)

    @app.exception_handler(ed.ErreurEdition)
    @app.exception_handler(ErreurSynchro)
    async def erreur(_: Request, e: Exception):
        return JSONResponse(status_code=400, content={"detail": str(e)})

    # lecture -------------------------------------------------------------------------------------
    @app.get("/api/etat")
    def etat():
        t = dict(travail.etat)
        reponse = {"auteur": auteur, "base": str(base), "base_presente": base.exists(),
                   "synchro": donnees is not None, "travail": t, "quitter": arreter is not None}
        if donnees is not None and not t["en_cours"]:
            reponse["a_envoyer"] = a_envoyer(donnees, base)
        return reponse

    @app.get("/api/types")
    def types():
        return ed.lister_types(cx())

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
    def chercher(q: str, type: str | None = None, limite: int = 30):
        return ed.chercher(cx(), q, type or None, limite)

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
        o = ed.Edition(cx(), auteur).creer(d.type, d.nom, d.note, d.champs, d.classements, d.sources,
                                            d.extrait, d.etat, d.creer_champ)
        return {"id": o}

    @app.patch("/api/objets/{ref}")
    def modifier(ref: str, d: Modification):
        o = ed.Edition(cx(), auteur).modifier(
            ref, nom=d.nom, alias=d.alias, retirer_alias=d.retirer_alias, note=d.note, ajout_note=d.ajout_note,
            champs=d.champs, retirer_champs=d.retirer_champs, classer=d.classer, declasser=d.declasser,
            etat=d.etat, type_code=d.type, sources=d.sources, extrait=d.extrait, creer_champ=d.creer_champ)
        return {"id": o}

    @app.post("/api/objets/{ref}/liens")
    def lier(ref: str, d: Lien):
        return {"id": ed.Edition(cx(), auteur).lier(ref, d.relation, d.cible, d.sources, d.extrait)}

    @app.post("/api/objets/{ref}/liens/retirer")
    def delier(ref: str, d: Lien):
        return {"id": ed.Edition(cx(), auteur).delier(ref, d.relation, d.cible)}

    # synchronisation -----------------------------------------------------------------------------
    @app.post("/api/synchro/recuperer")
    def synchro_recuperer():
        if donnees is None:
            raise HTTPException(400, "pas de dossier de données configuré")
        return {"lance": lancer_recuperation()}  # avancement : /api/etat

    @app.post("/api/synchro/envoyer")
    def synchro_envoyer(d: Envoi):
        if donnees is None:
            raise HTTPException(400, "pas de dossier de données configuré")
        if not d.message.strip():
            raise HTTPException(400, "un message est nécessaire")
        if travail.etat["en_cours"]:
            raise HTTPException(400, "une récupération est en cours : attendre qu'elle se termine")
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
            return FileResponse(STATIQUE / "index.html")

    return app
