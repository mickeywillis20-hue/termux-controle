# -*- coding: utf-8 -*-
"""Serveur MCP de Termux Contrôle : JSON-RPC 2.0 sur l'entrée/sortie standard."""

import json
import sys

from termux_controle import VERSION, executer_action

# ---------------------------------------------------------------------------
# Serveur MCP (JSON-RPC 2.0 sur stdin / stdout)
# ---------------------------------------------------------------------------

PROTOCOLE_MCP = "2024-11-05"

OUTILS_MCP = [
    {
        "name": "termux_batterie",
        "description": "Lire l'état de la batterie du téléphone Android de Julu (pourcentage, charge, température). À utiliser pour « batterie », « autonomie », « charge du téléphone ».",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "action": "batterie",
        "params": lambda a: {},
    },
    {
        "name": "termux_wifi",
        "description": "Lire les informations du réseau Wi-Fi connecté sur le téléphone (nom du réseau SSID, adresse IP, débit).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "action": "wifi",
        "params": lambda a: {},
    },
    {
        "name": "termux_volume",
        "description": "Lire les volumes du téléphone ou régler le volume d'un flux (sonneries ring, alarme alarm, médias music, notifications, système system, appels call). Sans flux : affiche tous les volumes. Avec flux et niveau : règle le volume.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "flux": {
                    "type": "string",
                    "enum": ["ring", "alarm", "music", "notification", "system", "call"],
                    "description": "Flux à lire ou régler.",
                },
                "niveau": {
                    "type": "integer",
                    "minimum": 0,
                    "description": "Nouveau volume entre 0 et le maximum du flux (souvent 7 ou 15).",
                },
            },
            "additionalProperties": False,
        },
        "action": "volume",
        "params": lambda a: {"flux": a.get("flux"), "niveau": a.get("niveau")},
    },
    {
        "name": "termux_mode_sonnerie",
        "description": "Changer le mode sonnerie du téléphone : normal (sonne), vibreur (vibrate) ou silence (silent). Utilise la commande Android cmd audio set-ringer-mode.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mode": {
                    "type": "string",
                    "enum": ["normal", "vibreur", "silence"],
                    "description": "Nouveau mode sonnerie.",
                }
            },
            "required": ["mode"],
            "additionalProperties": False,
        },
        "action": "mode_sonnerie",
        "params": lambda a: {"mode": a.get("mode")},
    },
    {
        "name": "termux_torche",
        "description": "Allumer ou éteindre la lampe torche du téléphone.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "etat": {"type": "string", "enum": ["on", "off"], "description": "on pour allumer, off pour éteindre."}
            },
            "required": ["etat"],
            "additionalProperties": False,
        },
        "action": "torche",
        "params": lambda a: {"etat": a.get("etat")},
    },
    {
        "name": "termux_vibrer",
        "description": "Faire vibrer le téléphone pendant une durée en millisecondes (600 ms par défaut).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "duree_ms": {"type": "integer", "minimum": 1, "maximum": 60000, "description": "Durée de la vibration en millisecondes."},
                "forcer": {"type": "boolean", "description": "Forcer la vibration même si le téléphone est en mode silencieux."},
            },
            "additionalProperties": False,
        },
        "action": "vibrer",
        "params": lambda a: {"duree_ms": a.get("duree_ms", 600), "forcer": a.get("forcer", False)},
    },
    {
        "name": "termux_notification",
        "description": "Afficher une notification de test sur le téléphone, avec un titre et un contenu.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "titre": {"type": "string", "description": "Titre de la notification."},
                "contenu": {"type": "string", "description": "Texte de la notification."},
            },
            "additionalProperties": False,
        },
        "action": "notification",
        "params": lambda a: {"titre": a.get("titre"), "contenu": a.get("contenu")},
    },
    {
        "name": "termux_toast",
        "description": "Afficher un petit message toast en bas de l'écran du téléphone.",
        "inputSchema": {
            "type": "object",
            "properties": {"texte": {"type": "string", "description": "Texte à afficher."}},
            "required": ["texte"],
            "additionalProperties": False,
        },
        "action": "toast",
        "params": lambda a: {"texte": a.get("texte")},
    },
    {
        "name": "termux_presse_papier",
        "description": "Lire le presse-papier du téléphone (action lire) ou y écrire un texte (action ecrire avec texte).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["lire", "ecrire"], "description": "lire ou ecrire."},
                "texte": {"type": "string", "description": "Texte à écrire (seulement pour ecrire)."},
            },
            "additionalProperties": False,
        },
        "action": "presse_papier",
        "params": lambda a: {"action": a.get("action"), "texte": a.get("texte")},
    },
    {
        "name": "termux_ouvrir_url",
        "description": "Ouvrir une adresse http ou https dans le navigateur du téléphone.",
        "inputSchema": {
            "type": "object",
            "properties": {"url": {"type": "string", "description": "Adresse complète qui commence par http:// ou https://."}},
            "required": ["url"],
            "additionalProperties": False,
        },
        "action": "ouvrir_url",
        "params": lambda a: {"url": a.get("url")},
    },
    {
        "name": "termux_lancer_script",
        "description": "Lancer un script maison de Julu dans Termux : sonneries (gestionnaire de sonneries) ou photos (mes photos).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "script": {"type": "string", "enum": ["sonneries", "photos"], "description": "Nom du script à lancer."}
            },
            "required": ["script"],
            "additionalProperties": False,
        },
        "action": "lancer_script",
        "params": lambda a: {"nom": a.get("script")},
    },
    {
        "name": "termux_shell",
        "description": "Lancer une commande shell simple dans Termux sur le téléphone et renvoyer le code retour et la sortie.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "commande": {"type": "string", "description": "Commande shell à lancer, par exemple uname -a."},
                "delai_s": {"type": "integer", "minimum": 1, "maximum": 120, "description": "Délai maximum en secondes (30 par défaut)."},
            },
            "required": ["commande"],
            "additionalProperties": False,
        },
        "action": "shell",
        "params": lambda a: {"commande": a.get("commande"), "delai_s": a.get("delai_s", 30)},
    },
    {
        "name": "termux_verifier",
        "description": "Vérifier que l'appli Termux:API et les commandes termux-api sont installées et prêtes sur le téléphone.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "action": "verifier",
        "params": lambda a: {},
    },
]


def _outils_publics():
    return [
        {"name": o["name"], "description": o["description"], "inputSchema": o["inputSchema"]}
        for o in OUTILS_MCP
    ]


def traiter_requete(requete):
    """Traite une requête JSON-RPC MCP. Renvoie la réponse, ou None pour une notification."""
    if not isinstance(requete, dict):
        return {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32600, "message": "Requête JSON-RPC invalide."},
        }
    methode = requete.get("method")
    identifiant = requete.get("id")
    params = requete.get("params") if isinstance(requete.get("params"), dict) else {}
    est_notification = "id" not in requete

    if methode == "initialize":
        version_demandee = params.get("protocolVersion") or PROTOCOLE_MCP
        resultat = {
            "protocolVersion": version_demandee,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "termux-controle", "version": VERSION},
            "instructions": "Outils pour contrôler le téléphone Android de Julu via Termux. "
            "Toutes les réponses sont en français.",
        }
        return None if est_notification else {"jsonrpc": "2.0", "id": identifiant, "result": resultat}

    if methode in ("notifications/initialized", "notifications/cancelled"):
        return None

    if methode == "ping":
        return None if est_notification else {"jsonrpc": "2.0", "id": identifiant, "result": {}}

    if methode == "tools/list":
        resultat = {"tools": _outils_publics()}
        return None if est_notification else {"jsonrpc": "2.0", "id": identifiant, "result": resultat}

    if methode == "tools/call":
        nom = params.get("name")
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        outil = next((o for o in OUTILS_MCP if o["name"] == nom), None)
        if outil is None:
            if est_notification:
                return None
            return {
                "jsonrpc": "2.0",
                "id": identifiant,
                "error": {"code": -32602, "message": f"Outil inconnu : « {nom} »."},
            }
        reponse = executer_action(outil["action"], outil["params"](arguments))
        if reponse.get("ok"):
            texte = reponse.get("rapport", "")
        else:
            texte = reponse.get("erreur", "Erreur inconnue.")
        resultat = {
            "content": [{"type": "text", "text": texte}],
            "isError": not reponse.get("ok", False),
        }
        return None if est_notification else {"jsonrpc": "2.0", "id": identifiant, "result": resultat}

    if est_notification:
        return None
    return {
        "jsonrpc": "2.0",
        "id": identifiant,
        "error": {"code": -32601, "message": f"Méthode inconnue : « {methode} »."},
    }


def servir_mcp():
    """Boucle du serveur MCP : lit des lignes JSON sur stdin, écrit sur stdout."""
    sys.stderr.write("Serveur MCP Termux Contrôle prêt (stdio).\n")
    sys.stderr.flush()
    for ligne in sys.stdin:
        ligne = ligne.strip()
        if not ligne:
            continue
        try:
            requete = json.loads(ligne)
        except ValueError:
            reponse = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "JSON invalide."},
            }
        else:
            try:
                reponse = traiter_requete(requete)
            except Exception as erreur:  # jamais de plantage
                identifiant = requete.get("id") if isinstance(requete, dict) else None
                reponse = {
                    "jsonrpc": "2.0",
                    "id": identifiant,
                    "error": {"code": -32603, "message": f"Erreur interne : {erreur}"},
                }
        if reponse is not None:
            sys.stdout.write(json.dumps(reponse, ensure_ascii=False) + "\n")
            sys.stdout.flush()
