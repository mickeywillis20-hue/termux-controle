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
    {
        "name": "termux_infos_appareil",
        "description": "Lire les informations du téléphone : marque, modèle, version Android et niveau d'API.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "action": "infos_appareil",
        "params": lambda a: {},
    },
    {
        "name": "termux_stockage",
        "description": "Lire l'espace de stockage du téléphone : espace total, utilisé et libre.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "action": "stockage",
        "params": lambda a: {},
    },
    {
        "name": "termux_luminosite",
        "description": "Lire la luminosité de l'écran, ou la régler avec une valeur entre 0 et 255.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "valeur": {"type": "integer", "minimum": 0, "maximum": 255, "description": "Nouvelle luminosité entre 0 et 255. Sans valeur : lit la luminosité actuelle."}
            },
            "additionalProperties": False,
        },
        "action": "luminosite",
        "params": lambda a: {"valeur": a.get("valeur")},
    },
    {
        "name": "termux_localisation",
        "description": "Lire la position du téléphone (latitude, longitude, précision) avec le fournisseur network, gps ou passive.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "fournisseur": {"type": "string", "enum": ["network", "gps", "passive"], "description": "Méthode de localisation (network par défaut)."}
            },
            "additionalProperties": False,
        },
        "action": "localisation",
        "params": lambda a: {"fournisseur": a.get("fournisseur")},
    },
    {
        "name": "termux_capteurs",
        "description": "Lister les capteurs du téléphone (accéléromètre, gyroscope, lumière…), ou lire une mesure d'un capteur avec son nom.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "nom": {"type": "string", "description": "Nom du capteur à lire, par exemple accelerometer. Sans nom : liste les capteurs."}
            },
            "additionalProperties": False,
        },
        "action": "capteurs",
        "params": lambda a: {"nom": a.get("nom")},
    },
    {
        "name": "termux_notifications",
        "description": "Lire les notifications actuellement affichées sur le téléphone (titre, texte, application).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limite": {"type": "integer", "minimum": 1, "maximum": 100, "description": "Nombre maximum de notifications (20 par défaut)."}
            },
            "additionalProperties": False,
        },
        "action": "notifications",
        "params": lambda a: {"limite": a.get("limite", 20)},
    },
    {
        "name": "termux_applications",
        "description": "Lister les applications installées sur le téléphone (noms de paquets), avec un filtre facultatif.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "filtre": {"type": "string", "description": "Texte à chercher dans le nom du paquet, par exemple chrome."}
            },
            "additionalProperties": False,
        },
        "action": "applications",
        "params": lambda a: {"filtre": a.get("filtre")},
    },
    {
        "name": "termux_sms",
        "description": "Lire les derniers SMS reçus sur le téléphone (expéditeur, date, texte).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limite": {"type": "integer", "minimum": 1, "maximum": 50, "description": "Nombre maximum de SMS (10 par défaut)."}
            },
            "additionalProperties": False,
        },
        "action": "sms",
        "params": lambda a: {"limite": a.get("limite", 10)},
    },
    {
        "name": "termux_contacts",
        "description": "Lire ou chercher dans les contacts du téléphone (nom et numéro), avec un filtre facultatif.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "filtre": {"type": "string", "description": "Texte à chercher dans le nom ou le numéro."},
                "limite": {"type": "integer", "minimum": 1, "maximum": 200, "description": "Nombre maximum de contacts (50 par défaut)."}
            },
            "additionalProperties": False,
        },
        "action": "contacts",
        "params": lambda a: {"filtre": a.get("filtre"), "limite": a.get("limite", 50)},
    },
    {
        "name": "termux_journal_appels",
        "description": "Lire les derniers appels du journal du téléphone (nom, numéro, type, date).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limite": {"type": "integer", "minimum": 1, "maximum": 50, "description": "Nombre maximum d'appels (10 par défaut)."}
            },
            "additionalProperties": False,
        },
        "action": "journal_appels",
        "params": lambda a: {"limite": a.get("limite", 10)},
    },
    {
        "name": "termux_lister_fichiers",
        "description": "Lister les fichiers et dossiers d'un dossier du téléphone (taille des fichiers, dossiers marqués d'un /).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "chemin": {"type": "string", "description": "Dossier à lister, par exemple /sdcard/Download (~ par défaut)."},
                "cacher": {"type": "boolean", "description": "Afficher aussi les fichiers cachés qui commencent par un point."}
            },
            "additionalProperties": False,
        },
        "action": "lister_fichiers",
        "params": lambda a: {"chemin": a.get("chemin"), "cacher": a.get("cacher", False)},
    },
    {
        "name": "termux_lire_fichier",
        "description": "Lire le contenu texte d'un fichier du téléphone, avec le numéro de ligne de début et le nombre de lignes à lire.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "chemin": {"type": "string", "description": "Chemin complet du fichier à lire."},
                "debut": {"type": "integer", "minimum": 1, "description": "Première ligne à lire (1 par défaut)."},
                "limite_lignes": {"type": "integer", "minimum": 1, "maximum": 2000, "description": "Nombre maximum de lignes (200 par défaut)."}
            },
            "required": ["chemin"],
            "additionalProperties": False,
        },
        "action": "lire_fichier",
        "params": lambda a: {"chemin": a.get("chemin"), "debut": a.get("debut", 1), "limite_lignes": a.get("limite_lignes", 200)},
    },
    {
        "name": "termux_ecrire_fichier",
        "description": "Écrire un texte dans un fichier du téléphone, ou l'ajouter à la fin du fichier avec ajouter=true. Crée le dossier parent si besoin.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "chemin": {"type": "string", "description": "Chemin complet du fichier à écrire."},
                "contenu": {"type": "string", "description": "Texte à écrire dans le fichier."},
                "ajouter": {"type": "boolean", "description": "true pour ajouter à la fin du fichier au lieu de remplacer son contenu."}
            },
            "required": ["chemin", "contenu"],
            "additionalProperties": False,
        },
        "action": "ecrire_fichier",
        "params": lambda a: {"chemin": a.get("chemin"), "contenu": a.get("contenu"), "ajouter": a.get("ajouter", False)},
    },
    {
        "name": "termux_chercher_fichiers",
        "description": "Chercher des fichiers par leur nom dans un dossier du téléphone, et aussi dans leur contenu avec dans_contenu=true.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "terme": {"type": "string", "description": "Texte à chercher dans les noms de fichiers (ou dans leur contenu)."},
                "dossier": {"type": "string", "description": "Dossier de départ de la recherche (~ par défaut)."},
                "dans_contenu": {"type": "boolean", "description": "true pour chercher aussi dans le texte des fichiers."},
                "max": {"type": "integer", "minimum": 1, "maximum": 200, "description": "Nombre maximum de résultats (50 par défaut)."}
            },
            "required": ["terme"],
            "additionalProperties": False,
        },
        "action": "chercher_fichiers",
        "params": lambda a: {"terme": a.get("terme"), "dossier": a.get("dossier"), "dans_contenu": a.get("dans_contenu", False), "max": a.get("max", 50)},
    },
    {
        "name": "termux_toucher",
        "description": "Toucher l'écran du téléphone aux coordonnées x et y (en pixels).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "x": {"type": "integer", "minimum": 0, "description": "Position horizontale en pixels."},
                "y": {"type": "integer", "minimum": 0, "description": "Position verticale en pixels."}
            },
            "required": ["x", "y"],
            "additionalProperties": False,
        },
        "action": "toucher",
        "params": lambda a: {"x": a.get("x"), "y": a.get("y")},
    },
    {
        "name": "termux_glisser",
        "description": "Glisser le doigt sur l'écran du téléphone d'un point (x1, y1) vers un point (x2, y2).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "x1": {"type": "integer", "minimum": 0, "description": "Position horizontale de départ."},
                "y1": {"type": "integer", "minimum": 0, "description": "Position verticale de départ."},
                "x2": {"type": "integer", "minimum": 0, "description": "Position horizontale d'arrivée."},
                "y2": {"type": "integer", "minimum": 0, "description": "Position verticale d'arrivée."},
                "duree_ms": {"type": "integer", "minimum": 50, "maximum": 10000, "description": "Durée du glissement en millisecondes (300 par défaut)."}
            },
            "required": ["x1", "y1", "x2", "y2"],
            "additionalProperties": False,
        },
        "action": "glisser",
        "params": lambda a: {"x1": a.get("x1"), "y1": a.get("y1"), "x2": a.get("x2"), "y2": a.get("y2"), "duree_ms": a.get("duree_ms", 300)},
    },
    {
        "name": "termux_saisir_texte",
        "description": "Taper un texte dans le champ actif du téléphone. Avec valider=true, appuie sur Entrée après le texte.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "texte": {"type": "string", "description": "Texte à taper."},
                "valider": {"type": "boolean", "description": "true pour appuyer sur Entrée après la saisie."}
            },
            "required": ["texte"],
            "additionalProperties": False,
        },
        "action": "saisir_texte",
        "params": lambda a: {"texte": a.get("texte"), "valider": a.get("valider", False)},
    },
    {
        "name": "termux_touche",
        "description": "Appuyer sur une touche du téléphone : retour, accueil, recentes, entree, supprimer, volume_plus, volume_moins, power ou recherche.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "touche": {"type": "string", "enum": ["retour", "accueil", "recentes", "entree", "supprimer", "volume_plus", "volume_moins", "power", "recherche"], "description": "Touche à presser."}
            },
            "required": ["touche"],
            "additionalProperties": False,
        },
        "action": "touche",
        "params": lambda a: {"touche": a.get("touche")},
    },
    {
        "name": "termux_capture_ecran",
        "description": "Prendre une capture d'écran du téléphone et l'enregistrer dans un fichier PNG.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "chemin": {"type": "string", "description": "Fichier PNG à créer (dans ~ par défaut)."}
            },
            "additionalProperties": False,
        },
        "action": "capture_ecran",
        "params": lambda a: {"chemin": a.get("chemin")},
    },
    {
        "name": "termux_photo",
        "description": "Prendre une photo avec la caméra du téléphone et l'enregistrer dans un fichier JPEG.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "camera": {"type": "integer", "minimum": 0, "maximum": 20, "description": "Numéro de caméra (0 = arrière, 1 = avant en général)."},
                "chemin": {"type": "string", "description": "Fichier JPEG à créer (dans ~ par défaut)."}
            },
            "additionalProperties": False,
        },
        "action": "photo",
        "params": lambda a: {"camera": a.get("camera", 0), "chemin": a.get("chemin")},
    },
    {
        "name": "termux_ouvrir_app",
        "description": "Ouvrir une application installée sur le téléphone avec son nom de paquet, par exemple com.android.chrome.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "paquet": {"type": "string", "description": "Nom du paquet de l'application, par exemple com.termux."}
            },
            "required": ["paquet"],
            "additionalProperties": False,
        },
        "action": "ouvrir_app",
        "params": lambda a: {"paquet": a.get("paquet")},
    },
    {
        "name": "termux_media",
        "description": "Contrôler le lecteur média du téléphone : play, pause, stop ou info (état du lecteur).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "commande": {"type": "string", "enum": ["play", "pause", "stop", "info"], "description": "Commande à envoyer au lecteur média."}
            },
            "additionalProperties": False,
        },
        "action": "media",
        "params": lambda a: {"commande": a.get("commande", "info")},
    },
    {
        "name": "termux_parler",
        "description": "Faire lire un texte à voix haute par la synthèse vocale du téléphone.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "texte": {"type": "string", "description": "Texte à dire à voix haute."},
                "langue": {"type": "string", "description": "Code de langue facultatif, par exemple fr."}
            },
            "required": ["texte"],
            "additionalProperties": False,
        },
        "action": "parler",
        "params": lambda a: {"texte": a.get("texte"), "langue": a.get("langue")},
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
