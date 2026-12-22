"""Routes de l'API pour les sources (panneau « Citer ») : chercher une source, en créer une depuis un fichier,
lire, charger et garder la copie de son texte (``textes_sources``, Kothor 22/12)."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from omnipotent import edition as ed
from omnipotent import fichiers, textes_sources
from omnipotent.edition import textes_sources as lecture_textes

# le modèle des sources : son nom est connu du serveur seulement (rien en dur dans l'interface, Kothor 22/12)
MODELE_SOURCE = "Source"


class Adresse(BaseModel):
    adresse: str


class Copie(BaseModel):
    source: str  # la fiche de la source, ou son adresse (source créée au besoin)
    texte: str
    lien: str
    chargee_le: str
    version: str | None = None
    titre: str | None = None


def ajouter(app: FastAPI, cx, ecrire, dossier_fichiers, dossiers_fichiers) -> None:
    app.state.telecharger = None  # tests : remplace le téléchargement des pages

    @app.get("/api/sources")
    def chercher_sources(q: str, limite: int = 20):
        return ed.chercher(cx(), q, MODELE_SOURCE, limite)

    @app.post("/api/sources/fichier")
    async def source_fichier(request: Request, nom: str):
        """Une nouvelle source « fichier » : une fiche du modèle des sources qui porte le fichier (PDF, CSV…)."""
        contenu = await request.body()

        def faire():
            try:
                chemin = fichiers.ranger(dossier_fichiers, contenu, nom, tableaux=True)
            except fichiers.ErreurFichier as e:
                raise ed.ErreurEdition(str(e)) from None

            def creer_et_joindre(e):
                s = e.creer(MODELE_SOURCE, nom)
                e.joindre(s, chemin, nom, None)
                return s
            return {"id": ecrire(creer_et_joindre), "nom": nom}
        return await run_in_threadpool(faire)

    @app.get("/api/sources/copie")
    def copie(source: str | None = None, adresse: str | None = None):
        """La copie du texte d'une source (par sa fiche, ou son adresse) : {source, adresse, copie|None}."""
        c = cx()
        if source:
            sid = ed.resoudre(c, source)
            adresse = lecture_textes.adresse(c, sid)
        elif adresse:
            sid = lecture_textes.source_de_adresse(c, adresse)
        else:
            raise HTTPException(400, "donner « source » ou « adresse »")
        f = lecture_textes.copie(c, sid) if sid else None
        lue = None
        if f:
            disque = fichiers.trouver(dossiers_fichiers, f["chemin"])
            if disque is not None:
                lue = {**textes_sources.lire(disque.read_bytes()), "sorte": f["sorte"], "nom": f.get("nom")}
        return {"source": sid, "adresse": adresse, "copie": lue}

    @app.post("/api/sources/copie/lire")
    async def lire_page(d: Adresse):
        """Charge le texte de la page, depuis ce poste, SANS l'écrire : gardé par « Enregistrer »."""
        def faire():
            try:
                return textes_sources.charger(d.adresse, app.state.telecharger)
            except textes_sources.ErreurCopie as e:
                raise ed.ErreurEdition(str(e)) from None
        return await run_in_threadpool(faire)

    @app.post("/api/sources/copie")
    def garder(d: Copie):
        contenu = textes_sources.ecrire(d.texte, d.lien, d.chargee_le, d.version, d.titre)
        chemin = fichiers.ranger(dossier_fichiers, contenu, "copie" + textes_sources.EXTENSION, tableaux=True)
        return {"source": ecrire(lambda e: e.garder_copie(d.source, chemin))}
