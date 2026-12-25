#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Termux Contrôle — le lanceur unique, pour deux usages :

1. Une page web de contrôle (tableau de bord) servie par Termux :
       python termux_controle.py web
   puis ouvrir http://127.0.0.1:8081 dans le navigateur du téléphone.

2. Un serveur MCP (JSON-RPC sur l'entrée/sortie standard) pour Freebuff :
       python termux_controle.py mcp

3. Un accès public protégé par jeton, via un tunnel cloudflared :
       python termux_controle.py public
   (URL https://xxxx.trycloudflare.com/mcp + jeton à coller dans Freebuff)
   pour revoir le jeton : python termux_controle.py jeton

4. Un diagnostic (jeton, serveur local, tunnel), qui réaffiche l'URL et le jeton
   à coller dans Freebuff :
       python termux_controle.py diagnostic

Fichiers du projet (à garder dans le même dossier) :
- termux_controle.py : ce lanceur + toutes les actions et la simulation
- page.html : la page web (bleus pastel, gros boutons)
- web_termux.py : serveur HTTP local : page, API et MCP Streamable HTTP (/mcp)
- mcp_termux.py : les outils MCP et JSON-RPC pour Freebuff (stdio)
- public_termux.py : jeton secret (~/.termux-controle-token) + tunnel cloudflared

Aucune dépendance externe : Python 3 et le paquet termux-api suffisent.
Pas de root. Les commandes viennent de termux-api (Termux:API) et de
« cmd audio set-ringer-mode » pour le mode sonnerie.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

# Quand on lance ce fichier directement (python termux_controle.py ...), on l'enregistre
# aussi sous le nom « termux_controle » pour que web_termux et mcp_termux partagent
# exactement le même module (même drapeau SIMULATION, même état).
if __name__ == "__main__" and "termux_controle" not in sys.modules:
    sys.modules["termux_controle"] = sys.modules[__name__]

VERSION = "1.2.0"
BASE_DIR = Path(__file__).resolve().parent
PORT_DEFAUT = 8081

# Limites de sécurité pour la commande shell (page web et outil MCP termux_shell).
LONGUEUR_MAX_SHELL = 500
DELAI_MAX_SHELL = 60

MESSAGE_API = (
    "L'appli Termux:API n'est pas installée ou ne répond pas.\n"
    "Installe « Termux:API » depuis F-Droid, puis lance « pkg install termux-api » dans Termux."
)

# Commandes termux-api utilisées par l'appli.
COMMANDES_TERMUX = [
    "termux-battery-status",
    "termux-wifi-connectioninfo",
    "termux-volume",
    "termux-torch",
    "termux-vibrate",
    "termux-notification",
    "termux-toast",
    "termux-clipboard-get",
    "termux-clipboard-set",
    "termux-open",
]

NOMS_FLUX = {
    "ring": "Sonneries",
    "alarm": "Alarme",
    "music": "Médias",
    "notification": "Notifications",
    "system": "Système",
    "call": "Appels",
}

STATUTS_BATTERIE = {
    "CHARGING": "en charge",
    "DISCHARGING": "se décharge",
    "FULL": "pleine",
    "NOT_CHARGING": "branchée, pas en charge",
    "UNKNOWN": "inconnu",
}

BRANCHEMENTS = {
    "PLUGGED_AC": "secteur",
    "PLUGGED_USB": "USB",
    "PLUGGED_WIRELESS": "sans fil",
    "UNPLUGGED": "débranchée",
    "UNKNOWN": "inconnu",
}

MODES_SONNERIE = {
    "normal": ("normal", "normal"),
    "vibreur": ("vibrate", "vibreur"),
    "vibrate": ("vibrate", "vibreur"),
    "silence": ("silent", "silence"),
    "silent": ("silent", "silence"),
}

# Scripts maison de Julu. On peut forcer le chemin avec les variables d'env.
SCRIPT_CONFIG = {
    "sonneries": {
        "libelle": "Gestionnaire de sonneries",
        "variable": "TERMUX_CONTROLE_SCRIPT_SONNERIES",
        "noms": [
            "gestionnaire-sonneries.sh",
            "gestionnaire_sonneries.sh",
            "gestionnaire-sonneries",
            "sonneries.sh",
            "sonneries",
        ],
    },
    "photos": {
        "libelle": "Mes photos",
        "variable": "TERMUX_CONTROLE_SCRIPT_PHOTOS",
        "noms": ["mes-photos.sh", "mes_photos.sh", "mes-photos", "photos.sh", "photos"],
    },
}

SIMULATION = False

_SIM = {
    "torche": False,
    "sonnerie": "normal",
    "presse_papier": "Coucou depuis Termux !",
    "volumes": [
        {"stream": "ring", "volume": 5, "max_volume": 7, "muted": False},
        {"stream": "notification", "volume": 4, "max_volume": 7, "muted": False},
        {"stream": "music", "volume": 9, "max_volume": 15, "muted": False},
        {"stream": "alarm", "volume": 6, "max_volume": 7, "muted": False},
    ],
}


class ErreurTermux(Exception):
    """Erreur lisible, en français, renvoyée telle quelle à l'utilisateur."""


def activer_simulation():
    """Mode démo : rien n'est envoyé au téléphone, tout est simulé."""
    global SIMULATION
    SIMULATION = True
    _SIM["torche"] = False
    _SIM["sonnerie"] = "normal"


# ---------------------------------------------------------------------------
# Exécution des commandes
# ---------------------------------------------------------------------------


def _executeur(args, timeout=10, entree=None, cwd=None):
    """Lance une commande. Renvoie (code, sortie, erreur). Utilisé par les tests."""
    try:
        processus = subprocess.run(
            args,
            input=entree,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=cwd,
        )
        return processus.returncode, processus.stdout or "", processus.stderr or ""
    except FileNotFoundError:
        return 127, "", "commande introuvable : " + str(args[0])
    except subprocess.TimeoutExpired:
        return 124, "", f"délai dépassé ({timeout} s)"
    except OSError as erreur:
        return 126, "", str(erreur)


def _commande_presente(nom):
    if SIMULATION:
        return True
    return shutil.which(nom) is not None


def _executeur_simulation(args, timeout=10, entree=None, cwd=None):
    nom = str(args[0])
    if nom == "termux-battery-status":
        return 0, json.dumps({
            "health": "GOOD",
            "percentage": 82,
            "plugged": "PLUGGED_AC",
            "status": "CHARGING",
            "temperature": 31.0,
            "current": 1200,
        }), ""
    if nom == "termux-wifi-connectioninfo":
        return 0, json.dumps({
            "connectionInfo": {
                "SSID": "Wifi de la maison",
                "IP": "192.168.1.42",
                "link_speed": 433,
                "frequency": 5180,
            }
        }), ""
    if nom == "termux-volume":
        if len(args) >= 3:
            flux, niveau = str(args[1]), int(args[2])
            for volume in _SIM["volumes"]:
                if volume["stream"] == flux:
                    volume["volume"] = max(0, min(niveau, volume["max_volume"]))
            return 0, "", ""
        return 0, json.dumps(_SIM["volumes"]), ""
    if nom == "termux-torch":
        _SIM["torche"] = str(args[1]).lower() == "on"
        return 0, "", ""
    if nom == "termux-vibrate":
        return 0, "", ""
    if nom == "termux-notification":
        return 0, "", ""
    if nom == "termux-toast":
        return 0, "", ""
    if nom == "termux-clipboard-get":
        return 0, _SIM["presse_papier"], ""
    if nom == "termux-clipboard-set":
        _SIM["presse_papier"] = str(args[1]) if len(args) > 1 else ""
        return 0, "", ""
    if nom == "termux-open":
        return 0, "", ""
    if nom == "cmd":
        if "set-ringer-mode" in args and len(args) >= 4:
            mode = str(args[3]).lower()
            _SIM["sonnerie"] = {"normal": "normal", "vibrate": "vibreur", "silent": "silence"}.get(mode, mode)
            return 0, "", ""
        if "get-ringer-mode" in args:
            inverse = {"normal": "normal", "vibreur": "vibrate", "silence": "silent"}
            return 0, inverse.get(_SIM["sonnerie"], "normal"), ""
        return 0, "", ""
    if nom == "sh":
        commande = " ".join(str(a) for a in args[2:]) if len(args) >= 3 else ""
        return 0, f"(simulation) commande reçue : {commande}\n", ""
    return 0, f"(simulation) commande reçue : {' '.join(str(a) for a in args)}\n", ""


def _executeur_actif(args, timeout=10, entree=None, cwd=None):
    if SIMULATION:
        return _executeur_simulation(args, timeout=timeout, entree=entree, cwd=cwd)
    return _executeur(args, timeout=timeout, entree=entree, cwd=cwd)


def _lancer_termux(args, timeout=15):
    """Lance une commande termux-api et renvoie sa sortie, ou lève ErreurTermux."""
    nom = str(args[0])
    if not _commande_presente(nom):
        raise ErreurTermux(f"La commande « {nom} » est introuvable.\n" + MESSAGE_API)
    code, sortie, erreur = _executeur_actif(args, timeout=timeout)
    if code == 127:
        raise ErreurTermux(f"La commande « {nom} » est introuvable.\n" + MESSAGE_API)
    if code == 124:
        raise ErreurTermux(f"La commande « {nom} » a mis trop de temps à répondre ({timeout} s).")
    if code != 0:
        detail = (erreur or sortie or "").strip() or f"code retour {code}"
        raise ErreurTermux(f"La commande « {nom} » a échoué : {detail}\n" + MESSAGE_API)
    return sortie


def _json_termux(args, timeout=15):
    sortie = _lancer_termux(args, timeout=timeout)
    try:
        return json.loads(sortie)
    except (ValueError, TypeError):
        raise ErreurTermux(f"Je n'ai pas compris la réponse de « {args[0]} ».")


def _tronquer(texte, limite=4000):
    texte = texte or ""
    if len(texte) <= limite:
        return texte
    return texte[:limite] + f"\n… (coupé, {len(texte) - limite} caractères en plus)"


# ---------------------------------------------------------------------------
# Actions partagées (page web + serveur MCP)
# ---------------------------------------------------------------------------


def action_verifier(_params=None):
    if SIMULATION:
        return {
            "rapport": "Mode simulation actif : toutes les commandes sont simulées, rien n'est envoyé au téléphone.",
            "donnees": {"simulation": True, "manquantes": []},
        }
    manquantes = [commande for commande in COMMANDES_TERMUX if not _commande_presente(commande)]
    if manquantes:
        raise ErreurTermux(
            "Il manque des commandes Termux : " + ", ".join(manquantes) + ".\n" + MESSAGE_API
        )
    return {
        "rapport": f"Termux:API est prêt : les {len(COMMANDES_TERMUX)} commandes sont là.",
        "donnees": {"simulation": False, "manquantes": []},
    }


def action_batterie(_params=None):
    donnees = _json_termux(["termux-battery-status"])
    if not isinstance(donnees, dict):
        raise ErreurTermux("Je n'ai pas compris la réponse de termux-battery-status.")
    pourcentage = donnees.get("percentage")
    statut = STATUTS_BATTERIE.get(str(donnees.get("status", "")).upper(), str(donnees.get("status", "inconnu")).lower())
    branchement = BRANCHEMENTS.get(str(donnees.get("plugged", "")).upper(), "inconnu")
    morceaux = []
    if pourcentage is not None:
        morceaux.append(f"Batterie : {pourcentage} %")
    else:
        morceaux.append("Batterie : pourcentage inconnu")
    morceaux.append(statut)
    morceaux.append("branchée sur " + branchement if branchement != "débranchée" else "débranchée")
    temperature = donnees.get("temperature")
    if isinstance(temperature, (int, float)):
        morceaux.append(f"{temperature:g} °C")
    return {"rapport": ", ".join(morceaux) + ".", "donnees": donnees}


def action_wifi(_params=None):
    donnees = _json_termux(["termux-wifi-connectioninfo"])
    infos = donnees
    if isinstance(donnees, dict) and isinstance(donnees.get("connectionInfo"), dict):
        infos = donnees["connectionInfo"]
    if not isinstance(infos, dict):
        raise ErreurTermux("Je n'ai pas compris la réponse de termux-wifi-connectioninfo.")
    ssid = str(infos.get("SSID") or infos.get("ssid") or "").strip()
    if not ssid or ssid == "<unknown ssid>":
        return {
            "rapport": "Wi-Fi : pas de réseau connecté (ou nom caché par Android).",
            "donnees": donnees,
        }
    ip = infos.get("IP") or infos.get("ip") or "?"
    vitesse = infos.get("link_speed") or infos.get("linkSpeed")
    rapport = f"Wi-Fi : connecté à « {ssid} », adresse IP {ip}"
    if vitesse:
        rapport += f", débit {vitesse} Mbps"
    rapport += "."
    return {"rapport": rapport, "donnees": donnees}


def _lire_volumes():
    sortie = _lancer_termux(["termux-volume"])
    try:
        donnees = json.loads(sortie)
    except (ValueError, TypeError):
        raise ErreurTermux("Je n'ai pas compris la réponse de termux-volume.")
    if not isinstance(donnees, list):
        raise ErreurTermux("Je n'ai pas compris la réponse de termux-volume.")
    return donnees


def _nom_flux(volume):
    flux = str(volume.get("stream", ""))
    return NOMS_FLUX.get(flux.lower(), flux or "Volume")


def action_volume(params=None):
    params = params or {}
    flux = params.get("flux")
    niveau = params.get("niveau")
    volumes = _lire_volumes()
    if flux is None and niveau is None:
        lignes = []
        for volume in volumes:
            ligne = f"{_nom_flux(volume)} : {volume.get('volume')}/{volume.get('max_volume')}"
            if volume.get("muted"):
                ligne += " (muet)"
            lignes.append(ligne)
        return {"rapport": "Volumes actuels :\n" + "\n".join(lignes), "donnees": volumes}
    flux = str(flux or "").strip().lower()
    courant = None
    for volume in volumes:
        if str(volume.get("stream", "")).lower() == flux:
            courant = volume
            break
    if courant is None:
        choix = ", ".join(str(v.get("stream")) for v in volumes) or "(aucun)"
        raise ErreurTermux(f"Flux de volume inconnu : « {flux} ». Choix possibles : {choix}.")
    maximum = int(courant.get("max_volume") or 15)
    if niveau is None:
        return {
            "rapport": f"{_nom_flux(courant)} : {courant.get('volume')}/{maximum}.",
            "donnees": courant,
        }
    try:
        niveau = int(niveau)
    except (TypeError, ValueError):
        raise ErreurTermux(f"Le niveau de volume doit être un nombre entier entre 0 et {maximum}.")
    if not 0 <= niveau <= maximum:
        raise ErreurTermux(f"Le niveau de volume doit être entre 0 et {maximum}.")
    _lancer_termux(["termux-volume", flux, str(niveau)])
    return {
        "rapport": f"Volume « {_nom_flux(courant)} » réglé sur {niveau}/{maximum}.",
        "donnees": {"flux": flux, "niveau": niveau, "max_volume": maximum},
    }


def action_mode_sonnerie(params=None):
    params = params or {}
    mode = str(params.get("mode", "")).strip().lower()
    if mode not in MODES_SONNERIE:
        raise ErreurTermux("Mode sonnerie inconnu. Choisis : normal, vibreur ou silence.")
    android, libelle = MODES_SONNERIE[mode]
    if not _commande_presente("cmd") and not SIMULATION:
        raise ErreurTermux("La commande Android « cmd » est introuvable sur ce téléphone.")
    code, sortie, erreur = _executeur_actif(
        ["cmd", "audio", "set-ringer-mode", android], timeout=10
    )
    if code != 0:
        detail = (erreur or sortie or "").strip() or f"code retour {code}"
        raise ErreurTermux(
            f"Android a refusé de changer le mode sonnerie ({detail}).\n"
            "Essaie avec le mode normal, ou change le mode à la main dans les réglages du téléphone."
        )
    return {"rapport": f"Mode sonnerie réglé sur « {libelle} ».", "donnees": {"mode": libelle}}


def etat_sonnerie():
    """Lit le mode sonnerie actuel si Android le permet (sinon mode inconnu)."""
    if SIMULATION:
        mode = _SIM["sonnerie"]
        return {"ok": True, "mode": mode, "rapport": f"Mode sonnerie : {mode}."}
    code, sortie, _erreur = _executeur_actif(["cmd", "audio", "get-ringer-mode"], timeout=10)
    if code != 0:
        return {"ok": False, "mode": None, "rapport": "Mode sonnerie actuel inconnu."}
    brut = sortie.strip().lower()
    mode = None
    if "silent" in brut or "silence" in brut:
        mode = "silence"
    elif "vibrate" in brut:
        mode = "vibreur"
    elif "normal" in brut or "ring" in brut:
        mode = "normal"
    if mode is None:
        return {"ok": False, "mode": None, "rapport": "Mode sonnerie actuel inconnu."}
    return {"ok": True, "mode": mode, "rapport": f"Mode sonnerie : {mode}."}


def action_torche(params=None):
    params = params or {}
    etat = str(params.get("etat", "")).strip().lower()
    if etat in ("on", "allumer", "allume", "true", "1"):
        etat = "on"
    elif etat in ("off", "eteindre", "éteindre", "false", "0"):
        etat = "off"
    else:
        raise ErreurTermux("Dis-moi « on » pour allumer la lampe ou « off » pour l'éteindre.")
    _lancer_termux(["termux-torch", etat])
    return {
        "rapport": "Lampe torche allumée." if etat == "on" else "Lampe torche éteinte.",
        "donnees": {"etat": etat},
    }


def action_vibrer(params=None):
    params = params or {}
    try:
        duree = int(params.get("duree_ms", 600))
    except (TypeError, ValueError):
        raise ErreurTermux("La durée de vibration doit être un nombre de millisecondes.")
    duree = max(1, min(duree, 60000))
    args = ["termux-vibrate", "-d", str(duree)]
    if params.get("forcer"):
        args.append("-f")
    _lancer_termux(args)
    return {"rapport": f"Vibration lancée ({duree} ms).", "donnees": {"duree_ms": duree}}


def action_notification(params=None):
    params = params or {}
    titre = str(params.get("titre") or "Coucou de Termux").strip()
    contenu = str(params.get("contenu") or "Ta notification de test est bien arrivée !").strip()
    _lancer_termux(["termux-notification", "--title", titre, "--content", contenu])
    return {"rapport": f"Notification envoyée : « {titre} ».", "donnees": {"titre": titre, "contenu": contenu}}


def action_toast(params=None):
    params = params or {}
    texte = str(params.get("texte") or "").strip()
    if not texte:
        raise ErreurTermux("Écris un petit texte à afficher dans le toast.")
    _lancer_termux(["termux-toast", texte])
    return {"rapport": f"Toast affiché : « {texte} ».", "donnees": {"texte": texte}}


def action_presse_papier(params=None):
    params = params or {}
    action = str(params.get("action", "")).strip().lower()
    texte = params.get("texte")
    if not action:
        action = "ecrire" if texte is not None else "lire"
    if action in ("lire", "get", "read"):
        contenu = _lancer_termux(["termux-clipboard-get"])
        if not contenu:
            return {"rapport": "Le presse-papier est vide.", "donnees": {"texte": ""}}
        return {"rapport": "Contenu du presse-papier :\n" + contenu, "donnees": {"texte": contenu}}
    if action in ("ecrire", "set", "write"):
        if texte is None:
            raise ErreurTermux("Dis-moi quel texte écrire dans le presse-papier.")
        texte = str(texte)
        _lancer_termux(["termux-clipboard-set", texte])
        return {"rapport": "C'est écrit dans le presse-papier.", "donnees": {"texte": texte}}
    raise ErreurTermux("Action presse-papier inconnue. Choisis « lire » ou « ecrire ».")


def action_ouvrir_url(params=None):
    params = params or {}
    url = str(params.get("url") or "").strip()
    if not re.match(r"^https?://\S+$", url):
        raise ErreurTermux("Donne-moi une adresse qui commence par http:// ou https:// (par exemple https://freebuff.com).")
    _lancer_termux(["termux-open", url])
    return {"rapport": f"J'ouvre {url} dans le navigateur.", "donnees": {"url": url}}


def trouver_script(cle):
    """Cherche un script maison. Renvoie son chemin ou None."""
    conf = SCRIPT_CONFIG.get(cle)
    if not conf:
        return None
    valeur = os.environ.get(conf["variable"], "").strip()
    if valeur:
        chemin = Path(valeur).expanduser()
        return chemin if chemin.is_file() else None
    dossiers = [
        BASE_DIR,
        BASE_DIR / "scripts",
        Path.home(),
        Path.home() / "bin",
        Path.home() / "scripts",
    ]
    for dossier in dossiers:
        for nom in conf["noms"]:
            chemin = dossier / nom
            if chemin.is_file():
                return chemin
    return None


def action_lancer_script(params=None):
    params = params or {}
    nom = str(params.get("nom") or params.get("script") or "").strip().lower()
    if nom not in SCRIPT_CONFIG:
        raise ErreurTermux("Script inconnu. Choix possibles : " + ", ".join(SCRIPT_CONFIG) + ".")
    conf = SCRIPT_CONFIG[nom]
    chemin = trouver_script(nom)
    if chemin is None:
        raise ErreurTermux(
            f"Je n'ai pas trouvé le script « {conf['libelle']} ».\n"
            f"Mets-le dans {BASE_DIR / 'scripts'} (par exemple {conf['noms'][0]}), "
            f"ou indique son chemin dans la variable {conf['variable']}."
        )
    if chemin.suffix == ".py":
        commande = [sys.executable, str(chemin)]
    elif chemin.suffix == ".sh":
        commande = ["bash", str(chemin)]
    else:
        commande = [str(chemin)]
    code, sortie, erreur = _executeur_actif(commande, timeout=180, cwd=str(chemin.parent))
    if code == 124:
        raise ErreurTermux(f"Le script « {conf['libelle']} » a dépassé 180 s, je l'ai arrêté.")
    if code == 127:
        raise ErreurTermux(f"Impossible de lancer le script « {conf['libelle']} » : {erreur.strip() or 'commande introuvable'}.")
    contenu = (sortie or "") + (("\n[erreur]\n" + erreur) if (erreur or "").strip() else "")
    if code != 0:
        raise ErreurTermux(
            f"Le script « {conf['libelle']} » a fini avec le code {code}.\n"
            + (_tronquer(contenu.strip(), 4000) or "(aucune sortie)")
        )
    return {
        "rapport": f"Script « {conf['libelle']} » lancé (code 0).\n"
        + (_tronquer(contenu.strip(), 4000) or "(aucune sortie)"),
        "donnees": {"nom": nom, "chemin": str(chemin), "code": code, "sortie": sortie, "erreur": erreur},
    }


def action_shell(params=None):
    params = params or {}
    commande = str(params.get("commande") or "").strip()
    if not commande:
        raise ErreurTermux("Écris une commande à lancer (par exemple : uname -a).")
    if len(commande) > LONGUEUR_MAX_SHELL:
        raise ErreurTermux(
            f"Commande trop longue ({len(commande)} caractères). Maximum : {LONGUEUR_MAX_SHELL}."
        )
    try:
        delai = int(params.get("delai_s", 30))
    except (TypeError, ValueError):
        delai = 30
    delai = max(1, min(delai, DELAI_MAX_SHELL))
    code, sortie, erreur = _executeur_actif(
        ["sh", "-c", commande], timeout=delai, cwd=str(Path.home())
    )
    if code == 124:
        raise ErreurTermux(f"La commande a dépassé le délai de {delai} s, je l'ai arrêtée.")
    contenu = (sortie or "") + (("\n[erreur]\n" + erreur) if (erreur or "").strip() else "")
    corps = _tronquer(contenu.strip(), 8000) or "(aucune sortie)"
    return {
        "rapport": f"Code retour : {code}\n{corps}",
        "donnees": {"code": code, "sortie": sortie, "erreur": erreur},
    }


ACTIONS = {
    "verifier": action_verifier,
    "batterie": action_batterie,
    "wifi": action_wifi,
    "volume": action_volume,
    "mode_sonnerie": action_mode_sonnerie,
    "torche": action_torche,
    "vibrer": action_vibrer,
    "notification": action_notification,
    "toast": action_toast,
    "presse_papier": action_presse_papier,
    "ouvrir_url": action_ouvrir_url,
    "lancer_script": action_lancer_script,
    "shell": action_shell,
}


def executer_action(nom, params=None):
    """Point d'entrée commun. Ne lève jamais : renvoie {ok, rapport} ou {ok, erreur}."""
    fonction = ACTIONS.get(str(nom))
    if fonction is None:
        return {"ok": False, "erreur": f"Action inconnue : « {nom} »."}
    try:
        resultat = fonction(params or {})
        return {
            "ok": True,
            "rapport": resultat.get("rapport", ""),
            "donnees": resultat.get("donnees"),
        }
    except ErreurTermux as erreur:
        return {"ok": False, "erreur": str(erreur)}
    except Exception as erreur:  # sécurité : jamais de plantage
        return {"ok": False, "erreur": f"Oups, erreur inattendue : {type(erreur).__name__}: {erreur}"}


def construire_etat():
    etat = {
        "simulation": SIMULATION,
        "version": VERSION,
        "api": executer_action("verifier"),
        "batterie": executer_action("batterie"),
        "wifi": executer_action("wifi"),
        "volumes": executer_action("volume"),
        "sonnerie": etat_sonnerie(),
        "scripts": {cle: trouver_script(cle) is not None for cle in SCRIPT_CONFIG},
    }
    return etat


# ---------------------------------------------------------------------------
# Point d'entrée
# ---------------------------------------------------------------------------


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parseur = argparse.ArgumentParser(
        prog="termux_controle.py",
        description="Contrôle Termux : page web de contrôle + serveur MCP pour Freebuff.",
    )
    parseur.add_argument("--version", action="version", version="Termux Contrôle " + VERSION)
    sous = parseur.add_subparsers(dest="commande")
    web = sous.add_parser("web", help="Lancer la page web de contrôle (par défaut sur http://127.0.0.1:8081).")
    web.add_argument("--port", type=int, default=PORT_DEFAUT, help="Port d'écoute (8081 par défaut).")
    web.add_argument("--host", default="127.0.0.1", help="Adresse d'écoute (127.0.0.1 par défaut).")
    web.add_argument("--simulation", action="store_true", help="Mode démo : rien n'est envoyé au téléphone.")
    mcp = sous.add_parser("mcp", help="Lancer le serveur MCP sur l'entrée/sortie standard (pour Freebuff).")
    mcp.add_argument("--simulation", action="store_true", help="Mode démo : rien n'est envoyé au téléphone.")
    public = sous.add_parser("public", help="Serveur protégé par jeton + tunnel cloudflared (URL /mcp pour Freebuff).")
    public.add_argument("--port", type=int, default=PORT_DEFAUT, help="Port local d'écoute (8081 par défaut).")
    public.add_argument("--simulation", action="store_true", help="Mode démo : rien n'est envoyé au téléphone.")
    public.add_argument("--nouveau-jeton", action="store_true", help="Régénérer le jeton secret avant de démarrer.")
    jeton = sous.add_parser("jeton", help="Afficher le jeton secret du mode public.")
    jeton.add_argument("--nouveau", action="store_true", help="Régénérer le jeton secret.")
    diagnostic = sous.add_parser(
        "diagnostic",
        help="Vérifier le jeton, le serveur local et le tunnel, puis afficher quoi coller dans Freebuff.",
    )
    diagnostic.add_argument("--port", type=int, default=PORT_DEFAUT, help="Port local du serveur (8081 par défaut).")
    diagnostic.add_argument("--url", default="", help="URL du tunnel à tester (https://xxxx.trycloudflare.com).")

    args = parseur.parse_args(argv)

    if args.commande is None:
        parseur.print_help()
        return 0

    if getattr(args, "simulation", False) or os.environ.get("TERMUX_CONTROLE_SIMULATION") == "1":
        activer_simulation()

    if args.commande == "web":
        from web_termux import servir_web
        servir_web(hote=args.host, port=args.port)
        return 0
    if args.commande == "mcp":
        from mcp_termux import servir_mcp
        servir_mcp()
        return 0
    if args.commande == "public":
        from public_termux import servir_public
        return servir_public(port=args.port, nouveau_jeton=args.nouveau_jeton)
    if args.commande == "jeton":
        from public_termux import commande_jeton
        return commande_jeton(nouveau=args.nouveau)
    if args.commande == "diagnostic":
        from public_termux import commande_diagnostic
        return commande_diagnostic(port=args.port, url=args.url or None)
    parseur.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
