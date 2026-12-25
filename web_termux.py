# -*- coding: utf-8 -*-
"""Serveur HTTP de Termux Contrôle : page web, API locale et MCP Streamable HTTP (/mcp)."""

import hmac
import json
import sys
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import mcp_termux
import termux_controle as noyau

BASE_DIR = Path(__file__).resolve().parent

# Jeton secret attendu dans « Authorization: Bearer <jeton> » (mode public et /mcp).
JETON_PUBLIC = None
TAILLE_MAX_MCP = 1000000  # 1 Mo maximum par requête MCP


def configurer_jeton(jeton):
    """Définit le jeton secret attendu. None = aucun jeton (mode local seulement)."""
    global JETON_PUBLIC
    JETON_PUBLIC = jeton or None


def _charger_page():
    """Lit page.html à côté de ce fichier."""
    try:
        return (BASE_DIR / "page.html").read_text(encoding="utf-8")
    except OSError:
        return (
            "<!DOCTYPE html><html lang='fr'><meta charset='utf-8'><title>Contrôle Termux</title>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'>"
            "<body style='font-family:sans-serif;padding:24px;background:#f3f8ff;color:#1d3557'>"
            "<h1>Contrôle Termux</h1><p>La page <b>page.html</b> est introuvable à côté de "
            "termux_controle.py. Remets-la dans le dossier du projet.</p></body></html>"
        )


PAGE_HTML = _charger_page()


def _traiter_un_message(message):
    try:
        return mcp_termux.traiter_requete(message)
    except Exception as erreur:  # jamais de plantage
        identifiant = message.get("id") if isinstance(message, dict) else None
        return {
            "jsonrpc": "2.0",
            "id": identifiant,
            "error": {"code": -32603, "message": f"Erreur interne : {erreur}"},
        }


def traiter_corps_mcp(texte):
    """Traite le corps JSON d'une requête MCP HTTP (message seul ou lot).

    Renvoie (code_http, objet_reponse_ou_None). None = notification seule (202).
    """
    try:
        requete = json.loads(texte)
    except (ValueError, TypeError):
        return 400, {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32700, "message": "JSON invalide."},
        }
    if isinstance(requete, list):
        if not requete:
            return 400, {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Lot JSON-RPC vide."},
            }
        reponses = []
        for element in requete:
            reponse = _traiter_un_message(element)
            if reponse is not None:
                reponses.append(reponse)
        if not reponses:
            return 202, None
        return 200, reponses
    reponse = _traiter_un_message(requete)
    if reponse is None:
        return 202, None
    return 200, reponse


class ServeurHTTP(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class GestionnaireHTTP(BaseHTTPRequestHandler):
    server_version = "TermuxControle/" + noyau.VERSION

    def log_message(self, format, *args):
        # On ne journalise que la ligne de requête : jamais l'en-tête Authorization.
        sys.stderr.write("%s - %s\n" % (self.address_string(), format % args))

    # --- outils internes ---

    def _envoyer(self, code, corps, type_contenu="application/json; charset=utf-8", entetes=None):
        donnees = corps.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", type_contenu)
        self.send_header("Content-Length", str(len(donnees)))
        self.send_header("Cache-Control", "no-store")
        for cle, valeur in (entetes or {}).items():
            self.send_header(cle, valeur)
        self.end_headers()
        if self.command != "HEAD" and donnees:
            self.wfile.write(donnees)

    def _json(self, code, objet, entetes=None):
        self._envoyer(code, json.dumps(objet, ensure_ascii=False), entetes=entetes)

    def _jeton_ok(self):
        jeton = JETON_PUBLIC
        if not jeton:
            return False
        entete = (self.headers.get("Authorization") or "").strip()
        morceaux = entete.split(None, 1)
        if len(morceaux) != 2 or morceaux[0].lower() != "bearer":
            return False
        return hmac.compare_digest(morceaux[1].strip(), jeton)

    def _hote_local(self):
        hote = (self.headers.get("Host") or "").strip().lower()
        if hote.startswith("["):
            nom = hote.split("]")[0] + "]"
        elif ":" in hote:
            nom = hote.split(":", 1)[0]
        else:
            nom = hote
        return nom in ("127.0.0.1", "localhost", "::1", "[::1]", "")

    def _api_autorisee(self):
        # Accès direct sur le téléphone (127.0.0.1) : libre. Accès distant (tunnel) : jeton obligatoire.
        return self._hote_local() or self._jeton_ok()

    def _refuser(self):
        self._json(
            401,
            {
                "ok": False,
                "erreur": "Jeton manquant ou invalide. En-tête attendu : Authorization: Bearer <jeton>.",
            },
            entetes={"WWW-Authenticate": 'Bearer realm="termux-controle"'},
        )

    def _lire_corps(self, taille_max):
        try:
            longueur = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            longueur = 0
        if longueur <= 0 or longueur > taille_max:
            return None
        try:
            return self.rfile.read(longueur).decode("utf-8")
        except UnicodeDecodeError:
            return None

    def _sans_flux(self):
        self._json(
            405,
            {
                "jsonrpc": "2.0",
                "id": None,
                "error": {
                    "code": -32000,
                    "message": "Ce serveur MCP répond en POST JSON sur /mcp. Ouvrir un flux SSE n'est pas nécessaire.",
                },
            },
            entetes={"Allow": "POST"},
        )

    # --- MCP Streamable HTTP ---

    def _traiter_mcp(self):
        if not self._jeton_ok():
            self._refuser()
            return
        texte = self._lire_corps(TAILLE_MAX_MCP)
        if texte is None:
            self._json(
                400,
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": "Corps vide, trop grand ou illisible."},
                },
            )
            return
        code, reponse = traiter_corps_mcp(texte)
        if reponse is None:
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._json(code, reponse)

    # --- requêtes HTTP ---

    def do_GET(self):
        chemin = self.path.split("?", 1)[0]
        if chemin in ("/", "/index.html"):
            self._envoyer(200, PAGE_HTML, "text/html; charset=utf-8")
        elif chemin == "/mcp":
            if not self._jeton_ok():
                self._refuser()
                return
            self._sans_flux()
        elif chemin == "/api/etat":
            if not self._api_autorisee():
                self._refuser()
                return
            self._json(200, noyau.construire_etat())
        elif chemin == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
        else:
            self._json(404, {"ok": False, "erreur": "Page introuvable."})

    def do_POST(self):
        chemin = self.path.split("?", 1)[0]
        if chemin == "/mcp":
            self._traiter_mcp()
            return
        if chemin != "/api/action":
            self._json(404, {"ok": False, "erreur": "Page introuvable."})
            return
        if not self._api_autorisee():
            self._refuser()
            return
        texte = self._lire_corps(200000)
        if texte is None:
            self._json(400, {"ok": False, "erreur": "Requête vide ou trop grande."})
            return
        try:
            corps = json.loads(texte)
        except ValueError:
            self._json(400, {"ok": False, "erreur": "Je n'ai pas compris la requête (JSON invalide)."})
            return
        if not isinstance(corps, dict):
            self._json(400, {"ok": False, "erreur": "Je n'ai pas compris la requête."})
            return
        action = corps.get("action")
        params = corps.get("params") if isinstance(corps.get("params"), dict) else {}
        self._json(200, noyau.executer_action(action, params))

    def do_DELETE(self):
        chemin = self.path.split("?", 1)[0]
        if chemin == "/mcp":
            if not self._jeton_ok():
                self._refuser()
                return
            self._json(
                405,
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32000, "message": "Pas de session MCP à fermer : ce serveur est sans état."},
                },
                entetes={"Allow": "POST"},
            )
        else:
            self._json(404, {"ok": False, "erreur": "Page introuvable."})


def servir_web(hote="127.0.0.1", port=noyau.PORT_DEFAUT, ouvrir_navigateur=False):
    if not JETON_PUBLIC:
        try:
            from public_termux import lire_ou_creer_jeton

            configurer_jeton(lire_ou_creer_jeton())
        except Exception as erreur:
            sys.stderr.write("Jeton indisponible (%s) : /mcp restera fermé.\n" % erreur)
    serveur = ServeurHTTP((hote, port), GestionnaireHTTP)
    adresse = f"http://{hote}:{port}"
    print(f"Tableau de bord Termux Contrôle : {adresse}", flush=True)
    if noyau.SIMULATION:
        print("Mode simulation actif : rien n'est envoyé au vrai téléphone.", flush=True)
    print("Ouvre cette adresse dans le navigateur de ton téléphone.", flush=True)
    print("Le serveur MCP HTTP est sur /mcp (protégé par le jeton : python termux_controle.py jeton).", flush=True)
    print("Pour arrêter : Ctrl+C", flush=True)
    if ouvrir_navigateur:
        try:
            urllib.request.urlopen(adresse, timeout=2).read(1)
        except Exception:
            pass
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        print("\nServeur arrêté. À bientôt Julu !", flush=True)
    finally:
        serveur.server_close()
