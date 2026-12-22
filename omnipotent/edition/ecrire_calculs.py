"""Créer et retirer une propriété calculée (Kothor, 21/12, fil « Définir ses propres calculs ») : une recette du menu
(omnipotent/proprietes_calculees.py) et ce qu'elle lit, désigné par les noms que le modèle affiche (« Naissance »,
« Naissance › Date »). Sans code : `modele M --calcul NOM=RECETTE --entree … [--seulement-tag TAG]` ; l'écran
viendra ensuite. Compter et Le plus ancien / récent lisent des fiches (une entrée ou plus, chacune finit sur des
fiches) et peuvent n'en garder qu'avec l'un des tags choisis."""

import json
import re
import unicodedata

from omnipotent import modeles, proprietes_calculees, tags
from omnipotent.cibles import simple as _simple
from omnipotent.edition.commun import ErreurEdition, ascendance, resoudre_type
from omnipotent.proprietes_calculees import AVEC_TAGS, RECETTES, ROLE

# combien d'entrées chaque recette lit (None : une ou plus)
NOMBRE_ENTREES = {"ecart": 2, "de-a": 2, "reprendre": None, "compter": None, "plus-ancien": None, "plus-recent": None,
                  "remonter": None}
NOMS_RECETTE = {"de-à": "de-a", "de a": "de-a", "écart": "ecart", "plus ancien": "plus-ancien",
                "le plus ancien": "plus-ancien", "plus récent": "plus-recent", "plus-récent": "plus-recent",
                "le plus récent": "plus-recent"}
SEPARATEUR = re.compile(r"\s*(?:›|>)\s*")


def _code(nom: str) -> str:
    sans = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", sans).strip("-") or "calcul"


class EcrireCalculs:
    def _etape(self, type_code: str, nom: str, premiere: bool) -> str:  # premiere : une entrée d'une seule étape
        """La clé de la propriété ``nom`` du modèle ``type_code`` : le Début ou la Fin de la fiche (« role:… ») quand
        c'en est un (Naissance, Apparition, la Date d'un événement…)."""
        if _simple(nom) in (_simple("Début"), _simple("Fin")):
            return ROLE + ("debut" if _simple(nom) == _simple("Début") else "fin")
        lignes = [x for x in modeles.modele(self.cx, type_code)["liens"]
                  if _simple(x["libelle"]) == _simple(nom) and x["nature"] in ("lien", "champ")
                  and (x.get("propre") or x.get("herite_de") or x.get("speciale_imposee") or x.get("declaree")
                       or x.get("fiches"))]
        if not lignes and _simple(nom) == _simple("Date"):  # la date de la fiche, quelle que soit sa propriété
            return ROLE + "debut"
        if not lignes:
            raise ErreurEdition(f"« {nom} » n'est pas une propriété de {type_code}")
        lignes.sort(key=lambda x: (not (x.get("propre") or x.get("herite_de") or x.get("speciale_imposee")
                                        or x.get("declaree")), -(x.get("fiches") or 0)))
        x = lignes[0]
        role = (x.get("speciale") or {}).get("code") if x.get("speciale_imposee") else None
        if x["lien"] in (modeles.CHAMP + "début", modeles.CHAMP + "fin"):
            role = "debut" if x["lien"].endswith("début") else "fin"
        if role in ("debut", "fin") and premiere:
            return ROLE + role
        return x["lien"]

    def _vers(self, cle: str) -> list[str]:
        """Les modèles des fiches où mène un lien (les plus nombreux d'abord), pour lire l'étape suivante."""
        sortant = not cle.startswith(modeles.INVERSE)
        autre = "cible_id" if sortant else "source_id"
        return [r[0] for r in self.cx.execute(
            f"SELECT t.code, count(*) n FROM relation r JOIN type_relation tr ON tr.id = r.type_relation_id "
            f"JOIN objet o ON o.id = r.{autre} JOIN type t ON t.objet_id = o.type_id WHERE tr.code = ? "
            "GROUP BY t.code ORDER BY n DESC LIMIT 5", (cle.removeprefix(modeles.INVERSE),))]

    def _chemin(self, type_code: str, texte: str, fiches: bool = False) -> list[str]:
        """« Naissance › Géographie » → les clés des étapes, chacune lue sur le modèle des fiches où mène la
        précédente ; ``fiches`` : le chemin doit finir sur des fiches (Compter, Le plus ancien / récent)."""
        noms = [n for n in SEPARATEUR.split(texte.strip()) if n]
        if not noms:
            raise ErreurEdition("entrée vide")
        chemin, modeles_ici = [], [type_code]
        for k, nom in enumerate(noms):
            erreur = None
            for m in modeles_ici:
                try:
                    cle = self._etape(m, nom, premiere=len(noms) == 1 and not fiches)
                    break
                except ErreurEdition as e:
                    erreur = erreur or e
            else:
                raise erreur or ErreurEdition(f"« {nom} » : aucune fiche n'y mène")
            if k < len(noms) - 1 and (cle.startswith((ROLE, modeles.CHAMP))):
                raise ErreurEdition(f"« {nom} » est une valeur : le chemin s'arrête là")
            if fiches and k == len(noms) - 1 and cle.startswith((ROLE, modeles.CHAMP)):
                raise ErreurEdition(f"« {nom} » est une valeur, pas des fiches : choisir une propriété qui mène à "
                                    "des fiches")
            chemin.append(cle)
            modeles_ici = self._vers(cle) if not (cle.startswith((ROLE, modeles.CHAMP))) else []
        return chemin

    def _recette(self, type_code: str, recette: str, entrees: list[str],
                 seulement_tags: list[str] | None = None) -> tuple[str, str, list[list[str]], list]:
        """Vérifie et traduit une recette (rien n'est écrit) : (id du modèle, recette, clés des entrées, ids des
        tags). Un tag se donne par son nom ou son id. Remonter : ``seulement_tags`` peut donner une liste par entrée
        (son « jusqu'au tag ») ; une liste simple vaut pour toutes."""
        recette = " ".join(recette.strip().lower().split())
        recette = NOMS_RECETTE.get(recette, recette)
        if recette not in RECETTES:
            raise ErreurEdition(f"recette inconnue : « {recette} » (au choix : {', '.join(RECETTES)})")
        par_entree = recette == "remonter" and any(isinstance(t, list) for t in (seulement_tags or []))
        if par_entree:  # Remonter : un « jusqu'au tag » par entrée, gardé en face de la sienne (Kothor, 22/12)
            gardees = [(e, t) for e, t in zip(entrees, list(seulement_tags) + [[]] * len(entrees))
                       if e and e.strip()]
            entrees = [e for e, _ in gardees]
            listes = [[x for x in (t if isinstance(t, list) else [t]) if x and x.strip()] for _, t in gardees]
            seulement_tags = [x for t in listes for x in t]
        else:
            entrees = [e for e in entrees if e and e.strip()]
            seulement_tags = [t for t in (seulement_tags or []) if isinstance(t, str) and t.strip()]
        if seulement_tags and recette not in AVEC_TAGS:
            raise ErreurEdition(f"« {RECETTES[recette]} » ne lit pas des fiches : pas de tag à choisir "
                                f"(seulement pour {', '.join(RECETTES[r] for r in AVEC_TAGS)})")
        if NOMBRE_ENTREES[recette] is None:
            if not entrees:
                raise ErreurEdition(f"« {RECETTES[recette]} » lit au moins une entrée (--entree)")
        elif len(entrees) != NOMBRE_ENTREES[recette]:
            raise ErreurEdition(f"« {RECETTES[recette]} » lit {NOMBRE_ENTREES[recette]} entrée"
                                f"{'s' if NOMBRE_ENTREES[recette] > 1 else ''} (--entree), pas {len(entrees)}")
        tid = resoudre_type(self.cx, type_code)
        code_type = self.cx.execute("SELECT code FROM type WHERE objet_id = ?", (tid,)).fetchone()[0]
        chemins = [self._chemin(code_type, e, fiches=recette in AVEC_TAGS) for e in entrees]
        def ids(liste: list[str]) -> list[str]:
            termes = []
            for t in liste:
                if self.cx.execute("SELECT 1 FROM terme WHERE id = ?", (t,)).fetchone():
                    termes.append(t)
                    continue
                try:
                    termes.append(tags.tag_id(self.cx, t))
                except tags.ErreurTag as e:
                    raise ErreurEdition(str(e)) from e
            return list(dict.fromkeys(termes))
        if par_entree:
            listes = [ids(t) for t in listes]
            return tid, recette, chemins, listes if any(listes) else []
        return tid, recette, chemins, ids(seulement_tags)

    def _ajouter_calcul(self, tid: str, nom: str, recette: str, chemins: list[list[str]], termes: list[str]) -> str:
        nom = " ".join(nom.split())
        if not nom:
            raise ErreurEdition("donner un nom au calcul")
        self._verifier_nom_libre(tid, nom)
        pris = {r[0] for r in self.cx.execute("SELECT calcul FROM propriete_calculee")}
        code, n = _code(nom), 2
        while code in pris or code in proprietes_calculees.D_ORIGINE:
            code, n = f"{_code(nom)}-{n}", n + 1
        self.cx.execute("INSERT INTO propriete_calculee (type_id, calcul, libelle, recette, entrees, tags) "
                        "VALUES (?,?,?,?,?,?)", (tid, code, nom, recette, json.dumps(chemins, ensure_ascii=False),
                                                 json.dumps(termes) if termes else None))
        return code

    def creer_calcul(self, type_code: str, nom: str, recette: str, entrees: list[str],
                     seulement_tags: list[str] | None = None) -> str:
        """Déclare sur le modèle une propriété calculée ``nom`` (recette du menu, entrées par leur nom) ; valable pour
        ses sous-modèles. ``seulement_tags`` (Compter, Le plus ancien / récent) : ne garder que les fiches qui ont l'un
        de ces tags. Renvoie son code (clé « sorte:<code> » de l'encart)."""
        if not " ".join(nom.split()):
            raise ErreurEdition("donner un nom au calcul")

        def faire() -> str:
            tid, recette_, chemins, termes = self._recette(type_code, recette, entrees, seulement_tags)
            avant = self._etat(tid)
            code = self._ajouter_calcul(tid, nom, recette_, chemins, termes)
            self._historiser(tid, "modification", avant, self._etat(tid))
            return code
        return self._transaction(faire)

    def apercu_calcul(self, type_code: str, recette: str, entrees: list[str], seulement_tags: list[str] | None = None,
                      combien: int = 2) -> list[dict]:
        """Ce que donnerait un calcul pas encore enregistré (écran du modèle, Kothor 21/12) sur quelques fiches du
        modèle : les plus liées d'abord, seulement celles où il donne quelque chose. Rien n'est écrit."""
        from omnipotent.edition import recettes
        from omnipotent.edition.commun import nom_principal
        tid, recette_, chemins, termes = self._recette(type_code, recette, entrees, seulement_tags)
        definition = proprietes_calculees._definition("", "", recette_, json.dumps(chemins), json.dumps(termes))
        types = [t for (t,) in self.cx.execute("SELECT objet_id FROM type") if tid in ascendance(self.cx, t)]
        marques = ",".join("?" * len(types))
        candidates = [r[0] for r in self.cx.execute(
            f"SELECT o.id FROM objet o LEFT JOIN relation r ON r.source_id = o.id OR r.cible_id = o.id "
            f"WHERE o.type_id IN ({marques}) AND o.supprime_le IS NULL GROUP BY o.id ORDER BY count(r.id) DESC "
            "LIMIT 200", types)]
        exemples = []
        for o in candidates:
            valeurs = recettes.calculer(self.cx, o, definition, {})
            if valeurs and [[m.get("id") for m in v] for v in valeurs] != [[o]]:  # la fiche elle-même : peu parlant
                exemples.append({"id": o, "nom": nom_principal(self.cx, o), "valeurs": valeurs})
                if len(exemples) >= combien:
                    break
        return exemples

    def suite_calcul(self, type_code: str, entree: str) -> list[str]:
        """Les propriétés qu'on peut lire au bout d'une entrée (« Naissance » → celles de l'événement : Géographie,
        Date…), pour l'étape suivante de « Reprendre »."""
        tid = resoudre_type(self.cx, type_code)
        code_type = self.cx.execute("SELECT code FROM type WHERE objet_id = ?", (tid,)).fetchone()[0]
        try:  # la propriété elle-même (Naissance : le lien vers l'événement, pas sa date)
            cle = self._chemin(code_type, entree, fiches=True)[-1]
        except ErreurEdition:
            return []
        compte: dict[str, int] = {}  # les plus remplies d'abord, seulement celles que des fiches ont
        for m in self._vers(cle)[:2]:
            for x in modeles.modele(self.cx, m)["liens"]:
                if x["nature"] in ("lien", "champ") and (x.get("fiches") or 0) > 0:
                    compte[x["libelle"]] = max(compte.get(x["libelle"], 0), x["fiches"])
        return sorted(compte, key=lambda n: -compte[n])[:15]

    def retirer_calcul(self, type_code: str, nom: str) -> None:
        """Le modèle ne déclare plus la propriété calculée ``nom`` (déclarée sur lui) ; elle sort aussi de l'encart de
        ses sous-modèles."""
        def faire() -> None:
            tid = resoudre_type(self.cx, type_code)
            avant = self._etat(tid)
            self._retirer_calcul(tid, nom)
            self._historiser(tid, "modification", avant, self._etat(tid))
        self._transaction(faire)

    def _code_propre(self, tid: str, nom: str) -> str:
        """Le code d'un calcul que ce modèle déclare lui-même, donné par son nom ou son code."""
        code = next((c for c, n in proprietes_calculees.propres(self.cx, tid).items()
                     if _simple(n) == _simple(nom) or c == nom), None)
        if code is None:
            ailleurs = proprietes_calculees.effectives(self.cx, tid)
            de = next((t for c, (n, t) in ailleurs.items() if _simple(n) == _simple(nom) or c == nom), None)
            raise ErreurEdition(f"« {nom} » n'est pas un calcul déclaré sur ce modèle" + (
                f" : le changer sur {self.cx.execute('SELECT code FROM type WHERE objet_id = ?', (de,)).fetchone()[0]}"
                if de else ""))
        return code

    def _modifier_calcul(self, type_code: str, nom: str, recette: str, entrees: list[str],
                         seulement_tags: list[str] | None = None) -> str:
        """``modifier_calcul`` sans historique : la recette, les entrées et les tags changent ; le code (donc la place
        dans l'encart, le sien et celui des sous-modèles) et le nom restent."""
        tid, recette_, chemins, termes = self._recette(type_code, recette, entrees, seulement_tags)
        code = self._code_propre(tid, nom)
        self.cx.execute("UPDATE propriete_calculee SET recette = ?, entrees = ?, tags = ? WHERE type_id = ? AND calcul = ?",
                        (recette_, json.dumps(chemins, ensure_ascii=False), json.dumps(termes) if termes else None,
                         tid, code))
        return code

    def modifier_calcul(self, type_code: str, nom: str, recette: str, entrees: list[str],
                        seulement_tags: list[str] | None = None) -> str:
        """Change ce que calcule une propriété calculée déclarée sur le modèle (Kothor, 21/12 : un calcul enregistré
        doit rester modifiable) : mêmes recette, entrées et tags qu'à la création. Renvoie son code."""
        def faire() -> str:
            tid = resoudre_type(self.cx, type_code)
            avant = self._etat(tid)
            code = self._modifier_calcul(type_code, nom, recette, entrees, seulement_tags)
            self._historiser(tid, "modification", avant, self._etat(tid))
            return code
        return self._transaction(faire)

    def _retirer_calcul(self, tid: str, nom: str) -> None:
        """``retirer_calcul`` sans l'historique du modèle lui-même (celui de ses sous-modèles touchés est écrit)."""
        code = self._code_propre(tid, nom)
        touches = [t for (t,) in self.cx.execute("SELECT objet_id FROM type")
                   if t != tid and tid in ascendance(self.cx, t)]
        avants = {t: self._etat(t) for t in touches}
        self.cx.execute("DELETE FROM propriete_calculee WHERE type_id = ? AND calcul = ?", (tid, code))
        for t in [tid, *touches]:
            encart = modeles.encart_propre(self.cx, t)
            if encart and any(e.get("sorte") == code for e in encart):
                self.cx.execute("UPDATE type SET encart = ? WHERE objet_id = ?", (json.dumps(
                    [e for e in encart if e.get("sorte") != code], ensure_ascii=False), t))
        for t, avant in avants.items():
            apres = self._etat(t)
            if apres != avant:
                self._historiser(t, "modification", avant, apres)
