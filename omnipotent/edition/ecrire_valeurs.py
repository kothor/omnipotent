"""Écritures sur les valeurs partagées (table valeur_def) : en créer une, changer son nom général, la déclarer
sur un modèle. Une valeur est définie une fois (nom, type) et réutilisée par les modèles (table champ, reliée par
le code) ; le nom qu'elle porte dans un modèle peut différer (``renommer_champ``)."""

import json

from omnipotent import formules
from omnipotent.edition.commun import NATURES_CHAMP, ErreurEdition, ascendance

CALCUL = "calcul"  # nature d'une valeur calculée (pas saisie) : son réglage dans valeur_def.calcul


class EcrireValeurs:
    """Partie de ``Edition`` : les valeurs."""

    def creer_valeur(self, code: str, nature: str = "texte", libelle: str | None = None,
                     calcul: dict | None = None) -> str:
        """Nouvelle valeur, déclarée sur aucun modèle (rangée dans catalogues/valeur_def.jsonl). ``nature`` :
        texte, nombre, date ou booléen (saisie) ; un modèle la reçoit ensuite par sa règle (``modele M
        --regle``). Ou « calcul » avec ``calcul`` (entrées, formule, voir omnipotent/formules.py) : elle se
        montre dans l'encart des modèles (clé « valeur:<code> »)."""
        def faire() -> str:
            code_ = (code or "").strip()
            if not code_:
                raise ErreurEdition("le code de la valeur est obligatoire")
            if nature not in (*NATURES_CHAMP, CALCUL):
                raise ErreurEdition(f"type inconnu : « {nature} » (au choix : {', '.join(NATURES_CHAMP)}, {CALCUL})")
            if (nature == CALCUL) != (calcul is not None):
                raise ErreurEdition("une valeur calculée (et elle seule) a un réglage de calcul")
            if self.cx.execute("SELECT 1 FROM valeur_def WHERE code = ?", (code_,)).fetchone():
                raise ErreurEdition(f"la valeur « {code_} » existe déjà (voir « valeur {code_} »)")
            vid = "vd:" + code_
            self.cx.execute("INSERT INTO valeur_def (id, code, libelle, nature) VALUES (?,?,?,?)",
                            (vid, code_, (libelle or code_).strip() or code_, nature))
            if calcul is not None:
                self._ecrire_calcul(code_, calcul)
            return vid
        return self._transaction(faire)

    def renommer_valeur(self, code: str, libelle: str) -> str:
        """Change le nom général d'une valeur (celui des modèles qui ne lui en donnent pas un à eux). Le code,
        les valeurs des fiches et les noms propres à chaque modèle ne changent pas."""
        def faire() -> str:
            libelle_ = (libelle or "").strip()
            if not libelle_:
                raise ErreurEdition("le nouveau nom de la valeur est vide")
            r = self.cx.execute("SELECT id, libelle FROM valeur_def WHERE code = ?", (code.strip(),)).fetchone()
            if not r:
                raise ErreurEdition(f"valeur inconnue : « {code} » (liste : « valeur »)")
            if r[1] == libelle_:
                raise ErreurEdition(f"la valeur « {code} » s'appelle déjà « {libelle_} »")
            self.cx.execute("UPDATE valeur_def SET libelle = ? WHERE id = ?", (libelle_, r[0]))
            return r[0]
        return self._transaction(faire)

    def _declarer_valeur(self, tid: str, code: str) -> str | None:
        """Déclare la valeur ``code`` sur le modèle ``tid`` (et donc ses sous-modèles) s'il ne l'a pas déjà, lui
        ou un parent : sous son nom général et son type. Renvoie l'id du champ créé (None : déjà déclarée)."""
        chaine = ascendance(self.cx, tid)
        if self.cx.execute(f"SELECT 1 FROM champ WHERE code = ? COLLATE NOCASE AND type_id IN "
                           f"({','.join('?' * len(chaine))})", (code, *chaine)).fetchone():
            return None
        d = self.cx.execute("SELECT code, libelle, nature, unite FROM valeur_def WHERE code = ?", (code,)).fetchone()
        if not d:
            raise ErreurEdition(f"valeur inconnue : « {code} »")
        type_code = self.cx.execute("SELECT code FROM type WHERE objet_id=?", (tid,)).fetchone()[0]
        cid = f"champ:{type_code}:{d[0]}"
        self.cx.execute("INSERT INTO champ (id, type_id, code, libelle, nature, unite) VALUES (?,?,?,?,?,?)",
                        (cid, tid, d[0], d[1], d[2], d[3]))
        return cid

    def _valeur_existante(self, code: str, nature: str) -> None:
        """Refuse de déclarer un champ ``code`` d'un autre type que la valeur partagée du même code."""
        r = self.cx.execute("SELECT libelle, nature FROM valeur_def WHERE code = ?", (code,)).fetchone()
        if r and r[1] != nature:
            raise ErreurEdition(f"la valeur « {r[0]} » existe déjà, de type {r[1]} (pas {nature}) : la réutiliser "
                                f"telle quelle, ou choisir un autre nom")

    def regler_calcul(self, code: str, calcul: dict, libelle: str | None = None) -> str:
        """Change le réglage d'une valeur calculée (et son nom général si ``libelle``) : tous les modèles qui la
        montrent la voient changer."""
        def faire() -> str:
            r = self.cx.execute("SELECT id, nature FROM valeur_def WHERE code = ?", (code.strip(),)).fetchone()
            if not r:
                raise ErreurEdition(f"valeur inconnue : « {code} » (liste : « valeur »)")
            if r[1] != CALCUL:
                raise ErreurEdition(f"« {code} » est une valeur saisie ({r[1]}), pas calculée")
            self._ecrire_calcul(code.strip(), calcul)
            if (libelle or "").strip():
                self.cx.execute("UPDATE valeur_def SET libelle = ? WHERE id = ?", (libelle.strip(), r[0]))
            return r[0]
        return self._transaction(faire)

    def _ecrire_calcul(self, code: str, calcul: dict) -> None:
        try:
            c = formules.verifier(self.cx, calcul)
        except formules.ErreurFormule as err:
            raise ErreurEdition(f"« {code} » : {err}") from None
        if any(e["cle"].casefold() == (formules.VALEUR + code).casefold() for e in c["entrees"]):
            raise ErreurEdition(f"« {code} » ne peut pas se lire elle-même")
        self.cx.execute("UPDATE valeur_def SET calcul = ? WHERE code = ?",
                        (json.dumps(c, ensure_ascii=False, sort_keys=True), code))

    def encarts_en_valeurs(self, appliquer: bool = False) -> list[dict]:
        """Change chaque ligne des encarts qui n'est pas une valeur (un lien, un classement, Dates, Durée,
        Modèle, Univers) en valeur calculée partagée qui donne le même affichage (``formules.equivalent``) : une
        même ligne dans plusieurs modèles (même nom, même réglage) devient UNE valeur. Une ligne d'une propriété
        disparue (elle ne montrait rien) est retirée (``retiree`` : pourquoi). Les valeurs saisies
        (« champ:… ») et calculées restent. Aperçu sans ``appliquer`` : [{modele, ligne, valeur, nouvelle}]."""
        from omnipotent import modeles
        plan, nouvelles, encarts = [], {}, {}
        existantes = {r[0].casefold(): (r[1], r[2]) for r in self.cx.execute(
            "SELECT code, nature, calcul FROM valeur_def")}
        for tid, type_code, texte in self.cx.execute(
                "SELECT objet_id, code, encart FROM type WHERE encart IS NOT NULL ORDER BY code").fetchall():
            lignes = []
            for e in json.loads(texte):
                cle = modeles.cle_entree(e)
                libelle = (e.get("libelle") or modeles.libelle_propriete(self.cx, cle or "")).strip()
                if "champ" in e or "valeur" in e:
                    try:
                        formules._cle(self.cx, cle)
                    except (formules.ErreurFormule, modeles.ErreurModele) as err:
                        plan.append({"modele": type_code, "ligne": libelle, "valeur": None, "nouvelle": False,
                                     "retiree": str(err)})
                        continue
                    lignes.append({"cle": cle, "libelle": e.get("libelle"), "max": e.get("max")})
                    continue
                try:
                    calcul = formules.verifier(self.cx, _reglage_equivalent(self.cx, e, cle, libelle))
                except (formules.ErreurFormule, modeles.ErreurModele) as err:  # propriété disparue : la ligne ne montrait rien, retirée
                    plan.append({"modele": type_code, "ligne": libelle, "valeur": None, "nouvelle": False,
                                 "retiree": str(err)})
                    continue
                code = _code_pour(libelle, calcul, existantes, nouvelles)
                plan.append({"modele": type_code, "ligne": libelle, "valeur": code, "nouvelle": code in nouvelles})
                lignes.append({"cle": formules.VALEUR + code, "libelle": libelle, "max": e.get("max")})
            encarts[type_code] = lignes
        if appliquer:
            def faire():
                for code, (libelle, calcul) in nouvelles.items():
                    self.creer_valeur(code, CALCUL, libelle, calcul)
                for type_code, lignes in encarts.items():
                    self.regler_encart(type_code, [{k: v for k, v in x.items() if k != "max" or v is not None}
                                                   for x in lignes])
            self._transaction(faire)
        return plan


def _reglage_equivalent(cx, e: dict, cle: str, libelle: str) -> dict:
    """Le réglage de valeur calculée qui montre une ligne d'encart d'avant comme elle l'était."""
    eq = formules.equivalent(cx, {**e, "libelle": libelle})
    if eq:
        return eq
    if e.get("sorte") == "univers" or cle == "axe:univers":
        return {"entrees": [], "formule": "fiche.univers", "forme": "auto"}
    nom = libelle or "Entrée"
    return {"entrees": [{"nom": nom, "cle": cle, "absente": "cacher"}], "formule": formules.ref(nom),
            "forme": "compte" if e.get("compte") else "auto"}


def _code_pour(libelle: str, calcul: dict, existantes: dict, nouvelles: dict) -> str:
    """Le code de la valeur pour cette ligne : une valeur déjà là (ou déjà prévue) au même réglage est reprise ;
    sinon le nom en minuscules, avec « -2 », « -3 »… s'il est pris par une autre valeur."""
    texte = json.dumps(calcul, ensure_ascii=False, sort_keys=True)
    base = "-".join(libelle.casefold().split()) or "valeur"
    n = 1
    while True:
        code = base if n == 1 else f"{base}-{n}"
        if code in nouvelles:
            if json.dumps(nouvelles[code][1], ensure_ascii=False, sort_keys=True) == texte:
                return code
        elif code.casefold() in existantes:
            nature, deja = existantes[code.casefold()]
            if nature == CALCUL and deja == texte:
                return code
        else:
            nouvelles[code] = (libelle, calcul)
            return code
        n += 1


def code_libre(cx, libelle: str) -> str:
    """Un code de valeur pas encore pris, tiré du nom (« Âge à la mort » → « âge-à-la-mort », puis « -2 »…)."""
    base = "-".join((libelle or "").casefold().split()) or "valeur"
    n = 1
    while cx.execute("SELECT 1 FROM valeur_def WHERE code = ?", (base if n == 1 else f"{base}-{n}",)).fetchone():
        n += 1
    return base if n == 1 else f"{base}-{n}"
