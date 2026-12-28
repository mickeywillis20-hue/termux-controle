#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pont avec Buffy — exécute sur le téléphone les commandes déposées dans le dépôt.

Principe :
- Buffy écrit une commande dans « pont/commande.json » du dépôt GitHub
  (mickeywillis20-hue/termux-controle) via l'API GitHub :
      { "id": "...", "commande": "...", "cree": "..." }
- Ce script, lancé dans Termux, lit ce fichier toutes les 60 secondes.
  Si l'id est nouveau, il lance la commande avec bash (délai max 120 s),
  récupère la sortie (stdout + stderr, tronquée à 4 000 caractères) et
  l'écrit dans « pont/resultat.json » du dépôt :
      { "id": "...", "code": 0, "sortie": "...", "fini": "..." }
- Une commande n'est jamais exécutée deux fois : l'id est noté dans
  ~/.pont-termux-id AVANT le lancement.

Lancement :
    python ~/termux-controle/pont.py

Le jeton GitHub (Fine-grained, « Contents: Read and write » sur le dépôt)
est lu dans ~/.termux-controle-github (droits 600), ou à défaut dans la
variable d'environnement GITHUB_TOKEN / GH_TOKEN. Il n'est jamais écrit
dans le code, les fichiers du dépôt ni les messages.
"""

import argparse
import base64
import binascii
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.0.0"

DEPOT_DEFAUT = "mickeywillis20-hue/termux-controle"
BRANCHE_DEFAUT = "main"
API_GITHUB = "https://api.github.com"

CHEMIN_COMMANDE = "pont/commande.json"
CHEMIN_RESULTAT = "pont/resultat.json"

INTERVALLE_DEFAUT = 60   # secondes entre deux vérifications
DELAI_DEFAUT = 120       # secondes maximum pour une commande
SORTIE_MAX = 4000        # caractères maximum gardés pour la sortie

FICHIER_JETON_NOM = ".termux-controle-github"
FICHIER_DERNIER_ID_NOM = ".pont-termux-id"

BASE_DIR = Path(__file__).resolve().parent


class ErreurPont(Exception):
    """Erreur lisible, en français. « code » est le code HTTP si besoin."""

    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


def maintenant():
    """Heure actuelle en UTC, au format ISO 8601 (ex. 2026-12-28T12:00:00Z)."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def tronquer(texte, limite=SORTIE_MAX):
    """Coupe un texte trop long pour qu'il tienne dans « limite » caractères."""
    texte = texte or ""
    if limite <= 0 or len(texte) <= limite:
        return texte
    marque = f"\n… (coupé, {len(texte) - limite} caractères en plus)"
    if len(marque) >= limite:
        return texte[:limite]
    return texte[: limite - len(marque)] + marque


# ---------------------------------------------------------------------------
# Jeton GitHub
# ---------------------------------------------------------------------------


def chemin_jeton():
    """Chemin du fichier qui contient le jeton GitHub."""
    force = (os.environ.get("TERMUX_CONTROLE_JETON_GITHUB") or "").strip()
    if force:
        return Path(force)
    return Path.home() / FICHIER_JETON_NOM


def lire_jeton(chemin=None):
    """Lit le jeton GitHub. Ne l'affiche jamais."""
    for variable in ("GITHUB_TOKEN", "GH_TOKEN"):
        jeton = (os.environ.get(variable) or "").strip()
        if jeton:
            return jeton
    fichier = Path(chemin) if chemin else chemin_jeton()
    if fichier.is_file():
        jeton = fichier.read_text(encoding="utf-8").strip()
        if jeton:
            return jeton
        raise ErreurPont(
            f"Le fichier {fichier} est vide. Mets-y ton jeton GitHub (une seule ligne)."
        )
    raise ErreurPont(
        f"Jeton GitHub introuvable ({fichier}).\n"
        "Crée un jeton « Fine-grained » sur GitHub (Settings → Developer settings → "
        "Personal access tokens → Fine-grained tokens) avec, sur le dépôt "
        f"{DEPOT_DEFAUT}, la permission « Contents: Read and write ».\n"
        "Puis range-le dans Termux, sans l'afficher :\n"
        "  read -rs JETON && printf '%s\\n' \"$JETON\" > ~/" + FICHIER_JETON_NOM + " && chmod 600 ~/" + FICHIER_JETON_NOM + "\n"
        "  unset JETON"
    )


# ---------------------------------------------------------------------------
# Dépôts : GitHub (le vrai) ou dossier local (simulation)
# ---------------------------------------------------------------------------


class DepotGitHub:
    """Lit et écrit des fichiers JSON dans le dépôt via l'API GitHub Contents."""

    def __init__(self, jeton, depot=DEPOT_DEFAUT, branche=BRANCHE_DEFAUT, api=API_GITHUB):
        self.jeton = jeton
        self.depot = depot
        self.branche = branche
        self.api = api.rstrip("/")

    def _requete(self, methode, chemin, corps=None):
        """Appelle l'API. Renvoie le JSON décodé, ou None si 404 sur GET."""
        url = f"{self.api}/repos/{self.depot}/contents/{chemin}"
        if methode == "GET":
            url += f"?ref={self.branche}"
        entetes = {
            "Authorization": "Bearer " + self.jeton,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "termux-controle-pont",
        }
        donnees = None
        if corps is not None:
            donnees = json.dumps(corps).encode("utf-8")
            entetes["Content-Type"] = "application/json"
        requete = urllib.request.Request(url, data=donnees, headers=entetes, method=methode)
        try:
            with urllib.request.urlopen(requete, timeout=30) as reponse:
                brut = reponse.read()
        except urllib.error.HTTPError as err:
            if err.code == 404 and methode == "GET":
                return None
            detail = ""
            try:
                detail = err.read().decode("utf-8", "replace")[:200]
            except Exception:
                pass
            raise ErreurPont(self._message_erreur(err.code, detail), code=err.code)
        except (urllib.error.URLError, OSError) as err:
            raise ErreurPont(
                f"Pas de connexion à GitHub ({getattr(err, 'reason', err)}). "
                "Vérifie le Wi-Fi puis réessaie."
            )
        if not brut:
            return {}
        try:
            return json.loads(brut.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ErreurPont("Réponse de GitHub illisible.")

    def _message_erreur(self, code, detail=""):
        if code == 401:
            return (
                f"GitHub a refusé le jeton (401). Vérifie le contenu de ~/{FICHIER_JETON_NOM} "
                "(jeton complet, sans espace) ou recrée-le."
            )
        if code == 403:
            return (
                "GitHub refuse l'accès (403) : le jeton n'a sans doute pas la permission "
                f"« Contents: Read and write » sur le dépôt {self.depot}."
            )
        if code == 404:
            return (
                f"Dépôt ou fichier introuvable (404) sur {self.depot} (branche {self.branche}). "
                "Vérifie le nom du dépôt et que le jeton a accès à ce dépôt."
            )
        if code in (409, 422):
            return f"Conflit avec GitHub ({code}) : le fichier vient d'être modifié. Nouvel essai…"
        return f"GitHub a répondu {code}. {detail}".strip()

    def lire(self, chemin):
        """Renvoie (données, sha). (None, None) si le fichier n'existe pas."""
        brut = self._requete("GET", chemin)
        if brut is None:
            return None, None
        sha = brut.get("sha") if isinstance(brut, dict) else None
        contenu = brut.get("content", "") if isinstance(brut, dict) else ""
        try:
            donnees = json.loads(base64.b64decode(contenu).decode("utf-8"))
        except (ValueError, binascii.Error, UnicodeDecodeError):
            raise ErreurPont(f"{chemin} n'est pas un JSON valide dans le dépôt.")
        return donnees, sha

    def _sha_actuel(self, chemin):
        brut = self._requete("GET", chemin)
        return brut.get("sha") if isinstance(brut, dict) else None

    def ecrire(self, chemin, donnees, message):
        """Crée ou remplace un fichier JSON dans le dépôt (commit sur la branche)."""
        contenu = json.dumps(donnees, ensure_ascii=False, indent=2) + "\n"
        texte_base64 = base64.b64encode(contenu.encode("utf-8")).decode("ascii")
        for essai in range(3):
            sha = self._sha_actuel(chemin)
            corps = {"message": message, "content": texte_base64, "branch": self.branche}
            if sha:
                corps["sha"] = sha
            try:
                return self._requete("PUT", chemin, corps)
            except ErreurPont as err:
                if err.code in (409, 422) and essai < 2:
                    time.sleep(1 + essai)
                    continue
                raise


class DepotLocal:
    """Dépôt simulé : un simple dossier sur le disque (option --simulation)."""

    def __init__(self, dossier):
        self.dossier = Path(dossier)
        self.ecritures = []

    def lire(self, chemin):
        fichier = self.dossier / chemin
        if not fichier.is_file():
            return None, None
        try:
            donnees = json.loads(fichier.read_text(encoding="utf-8"))
        except ValueError:
            raise ErreurPont(f"{fichier} n'est pas un JSON valide.")
        return donnees, None

    def ecrire(self, chemin, donnees, message):
        fichier = self.dossier / chemin
        fichier.parent.mkdir(parents=True, exist_ok=True)
        fichier.write_text(json.dumps(donnees, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self.ecritures.append((chemin, message))
        return {"chemin": chemin}


# ---------------------------------------------------------------------------
# Dernier id exécuté
# ---------------------------------------------------------------------------


def chemin_dernier_id():
    return Path.home() / FICHIER_DERNIER_ID_NOM


def lire_dernier_id(chemin=None):
    fichier = Path(chemin) if chemin else chemin_dernier_id()
    try:
        return fichier.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def ecrire_dernier_id(identifiant, chemin=None):
    fichier = Path(chemin) if chemin else chemin_dernier_id()
    fichier.parent.mkdir(parents=True, exist_ok=True)
    fichier.write_text(str(identifiant) + "\n", encoding="utf-8")
    try:
        os.chmod(fichier, 0o600)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Exécution d'une commande
# ---------------------------------------------------------------------------


def executer(commande, delai=DELAI_DEFAUT, dossier=None):
    """Lance « commande » avec bash. Renvoie (code retour, sortie stdout+stderr)."""
    try:
        resultat = subprocess.run(
            ["bash", "-c", commande],
            cwd=str(dossier or Path.home()),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=delai,
        )
        return resultat.returncode, resultat.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired as err:
        brut = err.stdout or b""
        sortie = brut.decode("utf-8", "replace") if isinstance(brut, bytes) else str(brut)
        return 124, sortie + f"\n… (délai de {delai} s dépassé, commande arrêtée)"
    except FileNotFoundError:
        return 127, "bash est introuvable sur ce système."
    except OSError as err:
        return 126, f"Impossible de lancer la commande : {err}"


# ---------------------------------------------------------------------------
# Un passage du pont
# ---------------------------------------------------------------------------


def traiter_une_commande(
    depot,
    fichier_id=None,
    delai=DELAI_DEFAUT,
    max_sortie=SORTIE_MAX,
    executeur=None,
    journal=print,
):
    """Vérifie pont/commande.json et exécute la commande si l'id est nouveau.

    Renvoie le résultat écrit (dict), ou None s'il n'y a rien de nouveau.
    Lève ErreurPont en cas de problème GitHub.
    """
    commande, _sha = depot.lire(CHEMIN_COMMANDE)
    if not isinstance(commande, dict):
        return None
    identifiant = str(commande.get("id") or "").strip()
    texte_commande = str(commande.get("commande") or "")
    if not identifiant or not texte_commande.strip():
        return None
    if identifiant == lire_dernier_id(fichier_id):
        return None

    # Sécurité en plus : si le résultat de cet id est déjà dans le dépôt, ne pas relancer.
    try:
        ancien_resultat, _ = depot.lire(CHEMIN_RESULTAT)
    except ErreurPont:
        ancien_resultat = None
    if isinstance(ancien_resultat, dict) and str(ancien_resultat.get("id") or "") == identifiant:
        ecrire_dernier_id(identifiant, fichier_id)
        journal(f"[pont] Commande {identifiant} déjà traitée (résultat présent). Rien à faire.")
        return None

    # On note l'id AVANT d'exécuter : même si Termux s'arrête en plein milieu,
    # la commande ne sera jamais relancée.
    ecrire_dernier_id(identifiant, fichier_id)
    journal(f"[pont] Commande reçue ({identifiant}) : {texte_commande}")
    if executeur is None:
        code, sortie = executer(texte_commande, delai=delai)
    else:
        code, sortie = executeur(texte_commande, delai)

    resultat = {
        "id": identifiant,
        "code": code,
        "sortie": tronquer(sortie, max_sortie),
        "fini": maintenant(),
    }
    depot.ecrire(CHEMIN_RESULTAT, resultat, f"pont: résultat de la commande {identifiant}")
    journal(f"[pont] Terminé ({identifiant}) : code {code}, {len(resultat['sortie'])} caractères de sortie.")
    return resultat


# ---------------------------------------------------------------------------
# Ligne de commande
# ---------------------------------------------------------------------------


def construire_parseur():
    parseur = argparse.ArgumentParser(
        prog="pont.py",
        description="Pont avec Buffy : exécute les commandes déposées dans pont/commande.json sur GitHub.",
    )
    parseur.add_argument("--version", action="version", version="Pont Termux Contrôle " + VERSION)
    parseur.add_argument("--depot", default=DEPOT_DEFAUT, help="dépôt GitHub (owner/nom)")
    parseur.add_argument("--branche", default=BRANCHE_DEFAUT, help="branche du dépôt (main par défaut)")
    parseur.add_argument(
        "--intervalle", type=int, default=INTERVALLE_DEFAUT,
        help=f"secondes entre deux vérifications ({INTERVALLE_DEFAUT} par défaut)",
    )
    parseur.add_argument(
        "--delai", type=int, default=DELAI_DEFAUT,
        help=f"secondes maximum pour une commande ({DELAI_DEFAUT} par défaut)",
    )
    parseur.add_argument(
        "--max-sortie", type=int, default=SORTIE_MAX,
        help=f"caractères maximum gardés pour la sortie ({SORTIE_MAX} par défaut)",
    )
    parseur.add_argument(
        "--une-fois", action="store_true",
        help="fait un seul passage (utile pour un test ou un lancement manuel), puis quitte",
    )
    parseur.add_argument(
        "--simulation", action="store_true",
        help="utilise un dossier local au lieu de GitHub (aucun appel réseau, aucun jeton)",
    )
    parseur.add_argument(
        "--dossier", default=None,
        help="dossier du dépôt simulé (avec --simulation ; défaut : le dossier du projet)",
    )
    parseur.add_argument(
        "--fichier-id", default=None,
        help=f"fichier qui garde le dernier id exécuté (défaut : ~/{FICHIER_DERNIER_ID_NOM})",
    )
    return parseur


def main(argv=None):
    args = construire_parseur().parse_args(argv)
    try:
        if args.simulation:
            dossier = Path(args.dossier) if args.dossier else BASE_DIR
            depot = DepotLocal(dossier)
            print(f"[pont] Mode simulation : dépôt local {dossier} (aucun appel à GitHub).")
        else:
            jeton = lire_jeton()
            depot = DepotGitHub(jeton, depot=args.depot, branche=args.branche)
            print(f"[pont] Dépôt GitHub : {args.depot} (branche {args.branche}).")

        if args.une_fois:
            resultat = traiter_une_commande(
                depot, fichier_id=args.fichier_id, delai=args.delai, max_sortie=args.max_sortie
            )
            if resultat is None:
                print("[pont] Aucune nouvelle commande.")
            return 0

        print(f"[pont] Vérifie toutes les {args.intervalle} s ; délai max par commande : {args.delai} s.")
        print("[pont] Laisse Termux ouvert. Ctrl+C pour arrêter.")
        while True:
            try:
                resultat = traiter_une_commande(
                    depot, fichier_id=args.fichier_id, delai=args.delai, max_sortie=args.max_sortie
                )
                if resultat is None:
                    print(f"[pont] {maintenant()} rien de nouveau, j'attends (Ctrl+C pour arrêter).")
            except ErreurPont as err:
                print(f"[pont] Erreur : {err}")
            time.sleep(max(1, args.intervalle))
    except KeyboardInterrupt:
        print("\n[pont] Arrêté. Pour relancer : python ~/termux-controle/pont.py")
        return 0
    except ErreurPont as err:
        print(f"[pont] Erreur : {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
