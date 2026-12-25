# -*- coding: utf-8 -*-
"""Page web de contrôle de Termux Contrôle (servie par Termux)."""

import json
import sys
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import termux_controle as noyau

BASE_DIR = Path(__file__).resolve().parent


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


# ---------------------------------------------------------------------------
# Page web
# ---------------------------------------------------------------------------

PAGE_HTML = _charger_page()


class ServeurHTTP(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class GestionnaireHTTP(BaseHTTPRequestHandler):
    server_version = "TermuxControle/" + noyau.VERSION

    def log_message(self, format, *args):
        # Journal discret sur stderr (stdout reste propre).
        sys.stderr.write("%s - %s\n" % (self.address_string(), format % args))

    def _envoyer(self, code, corps, type_contenu="application/json; charset=utf-8"):
        donnees = corps.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", type_contenu)
        self.send_header("Content-Length", str(len(donnees)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(donnees)

    def _json(self, code, objet):
        self._envoyer(code, json.dumps(objet, ensure_ascii=False))

    def do_GET(self):
        chemin = self.path.split("?", 1)[0]
        if chemin in ("/", "/index.html"):
            self._envoyer(200, PAGE_HTML, "text/html; charset=utf-8")
        elif chemin == "/api/etat":
            self._json(200, noyau.construire_etat())
        elif chemin == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
        else:
            self._json(404, {"ok": False, "erreur": "Page introuvable."})

    def do_POST(self):
        chemin = self.path.split("?", 1)[0]
        if chemin != "/api/action":
            self._json(404, {"ok": False, "erreur": "Page introuvable."})
            return
        try:
            longueur = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            longueur = 0
        if longueur <= 0 or longueur > 200000:
            self._json(400, {"ok": False, "erreur": "Requête vide ou trop grande."})
            return
        try:
            corps = json.loads(self.rfile.read(longueur).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._json(400, {"ok": False, "erreur": "Je n'ai pas compris la requête (JSON invalide)."})
            return
        if not isinstance(corps, dict):
            self._json(400, {"ok": False, "erreur": "Je n'ai pas compris la requête."})
            return
        action = corps.get("action")
        params = corps.get("params") if isinstance(corps.get("params"), dict) else {}
        self._json(200, noyau.executer_action(action, params))


def servir_web(hote="127.0.0.1", port=noyau.PORT_DEFAUT, ouvrir_navigateur=False):
    serveur = ServeurHTTP((hote, port), GestionnaireHTTP)
    adresse = f"http://{hote}:{port}"
    print(f"Tableau de bord Termux Contrôle : {adresse}", flush=True)
    if noyau.SIMULATION:
        print("Mode simulation actif : rien n'est envoyé au vrai téléphone.", flush=True)
    print("Ouvre cette adresse dans le navigateur de ton téléphone.", flush=True)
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
