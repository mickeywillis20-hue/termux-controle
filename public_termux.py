# -*- coding: utf-8 -*-
"""Mode public de Termux Contrôle : jeton secret local + tunnel cloudflared.

- Le jeton est rangé dans ~/.termux-controle-token (droits 600), créé une seule fois.
- Le serveur HTTP local (page web + /mcp) écoute sur 127.0.0.1:8081, protégé par le jeton.
- cloudflared ouvre une URL publique https://xxxx.trycloudflare.com qui change à chaque lancement.
- Si ~/.termux-controle-url-fixe existe (ou TERMUX_CONTROLE_URL_FIXE), cette adresse fixe est
  utilisée à la place de cloudflared (par exemple Tailscale Funnel).
"""

import json
import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import termux_controle as noyau
import web_termux

from mcp_termux import OUTILS_MCP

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


def afficher_public(adresse_mcp, jeton, port, fixe=False):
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
    print(f"3. Revois la liste des {NB_OUTILS_ATTENDUS} outils, puis approuve ceux que tu veux.", flush=True)
    print("4. Demande par exemple : « lis la batterie de mon téléphone ».", flush=True)
    print("", flush=True)
    print("IMPORTANT :", flush=True)
    if fixe:
        print("- Cette adresse est fixe : elle ne change pas au redémarrage.", flush=True)
        print("  Laisse Tailscale Funnel (ou ton tunnel fixe) allumé, sinon elle ne répond plus.", flush=True)
    else:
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


MOTIF_URL_FIXE = re.compile(r"^https://[a-zA-Z0-9.-]+$")
CHEMIN_URL_FIXE_NOM = ".termux-controle-url-fixe"


def chemin_url_fixe():
    """Fichier qui contient l'adresse fixe (par exemple Tailscale Funnel)."""
    return Path.home() / CHEMIN_URL_FIXE_NOM


def normaliser_url_fixe(url):
    """Enlève « /mcp » et les « / » de fin. Accepte seulement une adresse https simple."""
    url = str(url or "").strip().rstrip("/")
    if url.lower().endswith("/mcp"):
        url = url[:-4].rstrip("/")
    if not MOTIF_URL_FIXE.fullmatch(url):
        return None
    return url


def lire_url_fixe():
    """Adresse fixe : variable TERMUX_CONTROLE_URL_FIXE, sinon ~/.termux-controle-url-fixe."""
    valeur = os.environ.get("TERMUX_CONTROLE_URL_FIXE", "").strip()
    if not valeur:
        try:
            valeur = chemin_url_fixe().read_text(encoding="utf-8").strip().splitlines()[0].strip()
        except (OSError, IndexError):
            return None
    return normaliser_url_fixe(valeur)


def servir_public(port=noyau.PORT_DEFAUT, nouveau_jeton=False):
    """Démarre le serveur local protégé + le tunnel cloudflared (ou une adresse fixe)."""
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
    url_fixe = lire_url_fixe()
    if url_fixe:
        enregistrer_url_tunnel(url_fixe)
        print("Adresse fixe trouvée : cloudflared n'est pas lancé.", flush=True)
        afficher_public(url_fixe + "/mcp", jeton, port, fixe=True)
        try:
            while True:
                time.sleep(0.5)
        except KeyboardInterrupt:
            print("", flush=True)
            print("Arrêt demandé…", flush=True)
        finally:
            serveur.shutdown()
            serveur.server_close()
            print("Serveur arrêté. À bientôt Julu !", flush=True)
        return 0
    print("Ouverture du tunnel cloudflared… (quelques secondes)", flush=True)
    try:
        processus, url = demarrer_tunnel(port)
    except noyau.ErreurTermux as erreur:
        serveur.shutdown()
        serveur.server_close()
        print("", flush=True)
        print(str(erreur), file=sys.stderr, flush=True)
        return 1
    enregistrer_url_tunnel(url)
    afficher_public(url + "/mcp", jeton, port)
    try:
        while processus.poll() is None:
            time.sleep(0.5)
        print("Le tunnel s'est arrêté tout seul. Relance « python termux_controle.py public ».", flush=True)
    except KeyboardInterrupt:
        print("", flush=True)
        print("Arrêt demandé…", flush=True)
    finally:
        effacer_url_tunnel()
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


# ---------------------------------------------------------------------------
# Diagnostic : jeton, serveur local, tunnel, et quoi coller dans Freebuff
# ---------------------------------------------------------------------------

CHEMIN_TUNNEL_NOM = ".termux-controle-tunnel"
MESSAGE_INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
MESSAGE_LISTE = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
NB_OUTILS_ATTENDUS = len(OUTILS_MCP)


def chemin_tunnel():
    """Emplacement du fichier qui garde l'URL du dernier tunnel ouvert."""
    return Path.home() / CHEMIN_TUNNEL_NOM


def enregistrer_url_tunnel(url):
    """Note l'URL du tunnel pour que « diagnostic » puisse la retrouver."""
    try:
        chemin = chemin_tunnel()
        chemin.write_text(str(url).strip() + "\n", encoding="utf-8")
        os.chmod(chemin, 0o600)
    except OSError:
        pass


def effacer_url_tunnel():
    try:
        chemin_tunnel().unlink()
    except OSError:
        pass


def lire_url_tunnel(chemin=None):
    """Relit l'URL du tunnel notée par le dernier « public » (ou None)."""
    chemin = Path(chemin) if chemin else chemin_tunnel()
    try:
        url = chemin.read_text(encoding="utf-8").strip().splitlines()[0].strip()
    except (OSError, IndexError):
        return None
    if not MOTIF_URL_TUNNEL.fullmatch(url):
        return None
    return url


def normaliser_url_tunnel(url):
    """Enlève « /mcp » et les « / » de fin. Renvoie https://xxxx.trycloudflare.com, ou None."""
    url = str(url or "").strip().rstrip("/")
    if url.lower().endswith("/mcp"):
        url = url[:-4].rstrip("/")
    if not MOTIF_URL_TUNNEL.fullmatch(url):
        return None
    return url


def _raison_reseau(erreur):
    raison = getattr(erreur, "reason", None) or erreur
    return str(raison) or type(erreur).__name__


def requete_mcp(url, jeton=None, corps=None, delai=10):
    """POST JSON sur une URL MCP. Renvoie (code_http, texte). Lève OSError si le réseau échoue."""
    donnees = json.dumps(corps if corps is not None else {}).encode("utf-8")
    requete = urllib.request.Request(url, data=donnees, method="POST")
    requete.add_header("Content-Type", "application/json")
    requete.add_header("Accept", "application/json, text/event-stream")
    if jeton:
        requete.add_header("Authorization", "Bearer " + str(jeton))
    try:
        with urllib.request.urlopen(requete, timeout=delai) as reponse:
            return reponse.status, reponse.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as erreur:
        try:
            texte = erreur.read().decode("utf-8", "replace")
        except Exception:
            texte = ""
        return erreur.code, texte


def verifier_mcp(url, jeton, delai=10):
    """Envoie initialize puis tools/list à une adresse MCP. Renvoie (ok, nb_outils, detail)."""
    try:
        code, texte = requete_mcp(url, jeton=jeton, corps=MESSAGE_INIT, delai=delai)
    except OSError as erreur:
        return False, 0, "pas de réponse (" + _raison_reseau(erreur) + ")"
    if code == 401:
        return False, 0, "jeton refusé (401)"
    if code != 200:
        return False, 0, f"réponse inattendue (code {code})"
    try:
        nom = json.loads(texte)["result"]["serverInfo"]["name"]
    except (ValueError, KeyError, TypeError):
        return False, 0, "réponse initialize illisible"
    if nom != "termux-controle":
        return False, 0, f"le serveur s'appelle « {nom} », pas « termux-controle »"
    try:
        code, texte = requete_mcp(url, jeton=jeton, corps=MESSAGE_LISTE, delai=delai)
    except OSError as erreur:
        return False, 0, "tools/list : pas de réponse (" + _raison_reseau(erreur) + ")"
    if code == 401:
        return False, 0, "jeton refusé (401)"
    if code != 200:
        return False, 0, f"tools/list : code {code}"
    try:
        outils = json.loads(texte)["result"]["tools"]
    except (ValueError, KeyError, TypeError):
        return False, 0, "tools/list : réponse illisible"
    if not isinstance(outils, list) or not outils:
        return False, 0, "tools/list : aucun outil renvoyé"
    return True, len(outils), ""


def cloudflared_en_cours():
    """Renvoie True si un processus cloudflared tourne, False sinon, None si on ne peut pas savoir."""
    proc = Path("/proc")
    if not proc.is_dir():
        return None
    try:
        entrees = list(proc.iterdir())
    except OSError:
        return None
    for entree in entrees:
        if not entree.name.isdigit():
            continue
        try:
            cmdline = (entree / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        if "cloudflared" in cmdline:
            return True
    return False


def commande_diagnostic(port=noyau.PORT_DEFAUT, url=None):
    """Commande « diagnostic » : vérifie jeton, serveur local et tunnel, puis donne quoi coller."""
    print("", flush=True)
    print("============================================================", flush=True)
    print("  Termux Contrôle — diagnostic", flush=True)
    print("============================================================", flush=True)
    print("À lancer dans un second onglet Termux, pendant que « public » tourne.", flush=True)
    problemes = []

    # 1) Jeton
    chemin = chemin_jeton()
    existait = chemin.is_file()
    jeton = lire_ou_creer_jeton()
    if existait:
        print(f"[OK] Jeton : {chemin} trouvé (droits 600).", flush=True)
    else:
        print(f"[OK] Jeton : {chemin} absent, il vient d'être créé (droits 600).", flush=True)

    # 2) Serveur local
    base_locale = f"http://127.0.0.1:{port}"
    local_ok = False
    try:
        with urllib.request.urlopen(base_locale + "/", timeout=5) as reponse:
            page = reponse.read().decode("utf-8", "replace")
            code_page = reponse.status
    except urllib.error.HTTPError as erreur:
        code_page = erreur.code
        page = ""
    except (urllib.error.URLError, OSError):
        code_page = None
        page = ""
    if code_page == 200 and "Termux" in page:
        print(f"[OK] Serveur local : {base_locale} répond (page web OK).", flush=True)
        local_ok = True
    elif code_page is None:
        print(f"[KO] Serveur local : rien ne répond sur {base_locale}.", flush=True)
        problemes.append("serveur")
    else:
        print(f"[KO] Serveur local : {base_locale} répond code {code_page}, ce n'est pas la page de Termux Contrôle.", flush=True)
        problemes.append("serveur")
    if not local_ok:
        print("     → Lance d'abord « python termux_controle.py public » dans un onglet,", flush=True)
        print("       puis relance ce diagnostic dans un autre onglet.", flush=True)

    # 3) MCP local et protection par jeton
    if local_ok:
        try:
            code, _ = requete_mcp(base_locale + "/mcp", jeton=None, corps=MESSAGE_INIT, delai=5)
            if code == 401:
                print("[OK] Protection : /mcp sans jeton répond 401 (accès refusé).", flush=True)
            else:
                print(f"[KO] Protection : /mcp sans jeton répond {code} au lieu de 401.", flush=True)
                problemes.append("protection")
        except OSError as erreur:
            print(f"[KO] Protection : test sans jeton impossible ({_raison_reseau(erreur)}).", flush=True)
            problemes.append("protection")
        ok, nb, detail = verifier_mcp(base_locale + "/mcp", jeton, delai=8)
        if ok and nb == NB_OUTILS_ATTENDUS:
            print(f"[OK] MCP local : jeton accepté, {nb} outils listés.", flush=True)
        elif ok:
            print(f"[KO] MCP local : jeton accepté, mais {nb} outils au lieu de {NB_OUTILS_ATTENDUS}.", flush=True)
            problemes.append("mcp")
        else:
            print(f"[KO] MCP local : échec — {detail}.", flush=True)
            problemes.append("mcp")
            if detail.startswith("jeton refusé"):
                print("     → Le serveur qui tourne n'utilise pas le même jeton que le fichier.", flush=True)
                print("       Ferme-le (Ctrl+C) et relance : python termux_controle.py public", flush=True)

    # 4) Tunnel
    base = normaliser_url_tunnel(url) if url else lire_url_tunnel()
    tunnel_ok = False
    if not base:
        if url:
            print(f"[KO] Tunnel : « {url} » n'est pas une adresse https://….trycloudflare.com.", flush=True)
        else:
            print("[KO] Tunnel : aucune URL de tunnel enregistrée (le mode public n'a pas encore tourné).", flush=True)
        problemes.append("tunnel")
        if cloudflared_en_cours():
            print("     → cloudflared tourne, mais son URL n'est pas notée.", flush=True)
            print("       Relance « python termux_controle.py public » pour qu'elle soit enregistrée.", flush=True)
        elif not url:
            print("     → Dans un autre onglet Termux : python termux_controle.py public", flush=True)
    else:
        ok, nb, detail = verifier_mcp(base + "/mcp", jeton, delai=15)
        if ok and nb == NB_OUTILS_ATTENDUS:
            print(f"[OK] Tunnel : {base}/mcp répond (jeton accepté, {nb} outils).", flush=True)
            tunnel_ok = True
        elif ok:
            print(f"[KO] Tunnel : {base}/mcp répond, mais {nb} outils au lieu de {NB_OUTILS_ATTENDUS}.", flush=True)
            problemes.append("tunnel")
        else:
            print(f"[KO] Tunnel : {base}/mcp ne répond pas : {detail}.", flush=True)
            problemes.append("tunnel")
            if detail.startswith("jeton refusé"):
                print("     → Jeton refusé par le serveur : relance « public » pour qu'il utilise le jeton du fichier.", flush=True)
            elif cloudflared_en_cours():
                print("     → cloudflared tourne, mais cette URL ne répond pas : elle vient d'un ancien lancement.", flush=True)
                print("       Relance « python termux_controle.py public » et remets la nouvelle URL dans Freebuff.", flush=True)
            else:
                print("     → cloudflared ne tourne pas ici. Dans un autre onglet Termux : python termux_controle.py public", flush=True)

    # 5) Termux:API (bonus)
    if not noyau.SIMULATION:
        manquantes = [commande for commande in noyau.COMMANDES_TERMUX if not noyau._commande_presente(commande)]
        if manquantes:
            print("[KO] Termux:API : commandes introuvables : " + ", ".join(manquantes) + ".", flush=True)
            print("     → pkg install termux-api (et l'appli Termux:API depuis F-Droid).", flush=True)
            problemes.append("termux-api")
        else:
            print(f"[OK] Termux:API : les {len(noyau.COMMANDES_TERMUX)} commandes sont là.", flush=True)
    else:
        print("[i]  Mode simulation actif : les commandes Termux:API ne sont pas vérifiées.", flush=True)

    # 6) Ce qu'il faut coller dans Freebuff
    print("", flush=True)
    if problemes:
        print("Résultat : il reste des points à corriger (lignes [KO] ci-dessus).", flush=True)
    else:
        print("Résultat : tout est prêt pour Freebuff.", flush=True)
    print("", flush=True)
    print("À coller dans Freebuff : More → Integrations → Custom MCP", flush=True)
    if tunnel_ok:
        print("  URL du serveur MCP : " + base + "/mcp", flush=True)
    elif base:
        print("  URL du serveur MCP : " + base + "/mcp   (attention : ne répond pas pour l'instant)", flush=True)
    else:
        print("  URL du serveur MCP : (aucune URL de tunnel active)", flush=True)
    print("  Jeton (Bearer)     : " + jeton, flush=True)
    print(f"  Puis : Review tools → approuve les {NB_OUTILS_ATTENDUS} outils → demande « lis la batterie de mon téléphone ».", flush=True)
    print("", flush=True)
    return 1 if problemes else 0
