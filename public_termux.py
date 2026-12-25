# -*- coding: utf-8 -*-
"""Mode public de Termux Contrôle : jeton secret local + tunnel cloudflared.

- Le jeton est rangé dans ~/.termux-controle-token (droits 600), créé une seule fois.
- Le serveur HTTP local (page web + /mcp) écoute sur 127.0.0.1:8081, protégé par le jeton.
- cloudflared ouvre une URL publique https://xxxx.trycloudflare.com qui change à chaque lancement.
"""

import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import termux_controle as noyau
import web_termux

MOTIF_URL_TUNNEL = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")


def chemin_jeton():
    """Emplacement du fichier du jeton secret."""
    return Path.home() / ".termux-controle-token"


def lire_ou_creer_jeton(chemin=None, renouveler=False):
    """Lit le jeton secret, ou le crée une fois (droits 600)."""
    chemin = Path(chemin) if chemin else chemin_jeton()
    if not renouveler and chemin.is_file():
        jeton = chemin.read_text(encoding="utf-8").strip()
        if jeton:
            try:
                os.chmod(chemin, 0o600)
            except OSError:
                pass
            return jeton
    jeton = secrets.token_urlsafe(32)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    ancien_umask = os.umask(0o077)
    try:
        chemin.write_text(jeton + "\n", encoding="utf-8")
        os.chmod(chemin, 0o600)
    finally:
        os.umask(ancien_umask)
    return jeton


def jeton_valide(entete, jeton):
    """Vérifie un en-tête « Authorization: Bearer <jeton> »."""
    if not entete or not jeton:
        return False
    morceaux = str(entete).strip().split(None, 1)
    if len(morceaux) != 2 or morceaux[0].lower() != "bearer":
        return False
    return secrets.compare_digest(morceaux[1].strip(), str(jeton))


def extraire_url_tunnel(ligne):
    """Trouve l'adresse https://xxx.trycloudflare.com dans une ligne de cloudflared."""
    trouve = MOTIF_URL_TUNNEL.search(ligne or "")
    return trouve.group(0) if trouve else None


def trouver_cloudflared():
    chemin = os.environ.get("TERMUX_CONTROLE_CLOUDFLARED", "").strip()
    if chemin:
        return chemin
    return shutil.which("cloudflared")


def arreter_tunnel(processus):
    """Arrête proprement le processus cloudflared."""
    if processus is None or processus.poll() is not None:
        return
    try:
        processus.terminate()
        processus.wait(timeout=5)
    except Exception:
        try:
            processus.kill()
        except Exception:
            pass


def demarrer_tunnel(port=noyau.PORT_DEFAUT, delai=60):
    """Démarre cloudflared Quick Tunnel. Renvoie (processus, url https://...)."""
    chemin = trouver_cloudflared()
    if not chemin:
        raise noyau.ErreurTermux(
            "cloudflared n'est pas installé.\n"
            "Dans Termux, lance : pkg install cloudflared\n"
            "Puis relance : python termux_controle.py public"
        )
    args = [chemin, "tunnel", "--url", f"http://127.0.0.1:{port}", "--no-autoupdate"]
    try:
        processus = subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
    except OSError as erreur:
        raise noyau.ErreurTermux(f"Impossible de lancer cloudflared : {erreur}")

    lignes = queue.Queue()

    def lire():
        try:
            for ligne in processus.stdout:
                lignes.put(ligne)
        finally:
            lignes.put(None)

    threading.Thread(target=lire, daemon=True).start()

    url = None
    debut = time.time()
    while time.time() - debut < delai:
        try:
            ligne = lignes.get(timeout=0.5)
        except queue.Empty:
            if processus.poll() is not None:
                break
            continue
        if ligne is None:
            break
        url = extraire_url_tunnel(ligne)
        if url:
            break
    if not url:
        arreter_tunnel(processus)
        raise noyau.ErreurTermux(
            "Le tunnel cloudflared n'a pas donné d'adresse https://….trycloudflare.com.\n"
            "Vérifie ta connexion internet, puis relance « python termux_controle.py public »."
        )
    return processus, url


def afficher_public(adresse_mcp, jeton, port):
    """Affiche en français l'URL et le jeton à coller dans Freebuff."""
    print("", flush=True)
    print("============================================================", flush=True)
    print("  Termux Contrôle — mode PUBLIC (protégé par jeton)", flush=True)
    print("============================================================", flush=True)
    print(f"Le serveur local tourne sur http://127.0.0.1:{port} (page web + /mcp).", flush=True)
    print("", flush=True)
    print("À coller dans Freebuff : More → Integrations → Custom MCP", flush=True)
    print("  URL du serveur MCP : " + adresse_mcp, flush=True)
    print("  Jeton (Bearer)     : " + jeton, flush=True)
    print("", flush=True)
    print("1. Colle l'URL ci-dessus dans le champ URL.", flush=True)
    print("2. Colle le jeton dans le champ du jeton (Bearer token).", flush=True)
    print("3. Revois la liste des 13 outils, puis approuve ceux que tu veux.", flush=True)
    print("4. Demande par exemple : « lis la batterie de mon téléphone ».", flush=True)
    print("", flush=True)
    print("IMPORTANT :", flush=True)
    print("- Cette adresse change à chaque redémarrage du tunnel.", flush=True)
    print("  Il faudra la remettre dans Freebuff (sauf si tu prends plus tard un", flush=True)
    print("  tunnel nommé avec ton propre domaine).", flush=True)
    print("- Qui a l'URL ET le jeton peut lancer des commandes shell sur ton téléphone.", flush=True)
    print("  Ne partage ni l'un ni l'autre. Garde le jeton secret.", flush=True)
    print("- Quand tu n'utilises plus Freebuff : Ctrl+C ici pour fermer le tunnel.", flush=True)
    print("- Pour revoir le jeton plus tard : python termux_controle.py jeton", flush=True)
    print("- Conseil : mets Termux en « sans restriction de batterie » pour qu'il", flush=True)
    print("  ne s'endorme pas pendant que le tunnel est ouvert.", flush=True)
    print("============================================================", flush=True)
    print("", flush=True)


def servir_public(port=noyau.PORT_DEFAUT, nouveau_jeton=False):
    """Démarre le serveur local protégé + le tunnel cloudflared. Bloque jusqu'à Ctrl+C."""
    jeton = lire_ou_creer_jeton(renouveler=nouveau_jeton)
    web_termux.configurer_jeton(jeton)
    try:
        serveur = web_termux.ServeurHTTP(("127.0.0.1", port), web_termux.GestionnaireHTTP)
    except OSError as erreur:
        print(
            f"Impossible d'ouvrir le port {port} : {erreur}.\n"
            "Un autre Termux Contrôle tourne peut-être déjà. Ferme-le (Ctrl+C) puis relance.",
            file=sys.stderr,
        )
        return 1
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    print(f"Serveur local prêt sur http://127.0.0.1:{port} (protégé par jeton).", flush=True)
    print("Ouverture du tunnel cloudflared… (quelques secondes)", flush=True)
    try:
        processus, url = demarrer_tunnel(port)
    except noyau.ErreurTermux as erreur:
        serveur.shutdown()
        serveur.server_close()
        print("", flush=True)
        print(str(erreur), file=sys.stderr, flush=True)
        return 1
    afficher_public(url + "/mcp", jeton, port)
    try:
        while processus.poll() is None:
            time.sleep(0.5)
        print("Le tunnel s'est arrêté tout seul. Relance « python termux_controle.py public ».", flush=True)
    except KeyboardInterrupt:
        print("", flush=True)
        print("Arrêt demandé…", flush=True)
    finally:
        arreter_tunnel(processus)
        serveur.shutdown()
        serveur.server_close()
        print("Tunnel fermé et serveur arrêté. À bientôt Julu !", flush=True)
    return 0


def commande_jeton(nouveau=False):
    """Commande « jeton » : affiche le jeton secret (et le régénère si demandé)."""
    jeton = lire_ou_creer_jeton(renouveler=nouveau)
    print(f"Fichier du jeton : {chemin_jeton()} (droits 600)")
    print(f"Jeton actuel     : {jeton}")
    if nouveau:
        print("Nouveau jeton généré : l'ancien ne marche plus. Remets le nouveau dans Freebuff.")
    print("En-tête envoyé par le client : Authorization: Bearer <jeton>")
    print("Dans Freebuff : More → Integrations → Custom MCP → champ du jeton (Bearer token).")
    return 0
