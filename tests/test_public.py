# -*- coding: utf-8 -*-
"""Tests du mode public : jeton, MCP Streamable HTTP (/mcp) et tunnel simulé."""

import http.client
import json
import os
import queue
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

import public_termux  # noqa: E402
import termux_controle as tc  # noqa: E402
import web_termux  # noqa: E402


def appel_http(port, methode, chemin, corps=None, entetes=None, hote="127.0.0.1"):
    """Petit client HTTP réel (http.client) pour parler au serveur local."""
    connexion = http.client.HTTPConnection(hote, port, timeout=10)
    donnees = None
    if corps is not None:
        donnees = corps.encode("utf-8") if isinstance(corps, str) else json.dumps(corps).encode("utf-8")
    tete = {"Content-Type": "application/json"}
    if entetes:
        tete.update(entetes)
    connexion.request(methode, chemin, body=donnees, headers=tete)
    reponse = connexion.getresponse()
    brut = reponse.read().decode("utf-8")
    entetes_reponse = {k.lower(): v for k, v in reponse.getheaders()}
    connexion.close()
    try:
        data = json.loads(brut) if brut else None
    except ValueError:
        data = brut
    return reponse.status, entetes_reponse, data


def port_libre():
    tampon = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    tampon.bind(("127.0.0.1", 0))
    port = tampon.getsockname()[1]
    tampon.close()
    return port


class TestJeton(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.chemin = Path(self.dossier.name) / ".termux-controle-token"

    def tearDown(self):
        self.dossier.cleanup()

    def test_creation_droits_et_stabilite(self):
        jeton = public_termux.lire_ou_creer_jeton(self.chemin)
        self.assertGreaterEqual(len(jeton), 32)
        self.assertTrue(self.chemin.is_file())
        self.assertEqual(stat.S_IMODE(self.chemin.stat().st_mode), 0o600)
        self.assertEqual(self.chemin.read_text(encoding="utf-8").strip(), jeton)
        self.assertEqual(public_termux.lire_ou_creer_jeton(self.chemin), jeton)
        nouveau = public_termux.lire_ou_creer_jeton(self.chemin, renouveler=True)
        self.assertNotEqual(nouveau, jeton)
        self.assertEqual(self.chemin.read_text(encoding="utf-8").strip(), nouveau)

    def test_jeton_valide(self):
        self.assertTrue(public_termux.jeton_valide("Bearer abc123", "abc123"))
        self.assertTrue(public_termux.jeton_valide("bearer abc123", "abc123"))
        self.assertFalse(public_termux.jeton_valide("Bearer autre", "abc123"))
        self.assertFalse(public_termux.jeton_valide("Basic abc123", "abc123"))
        self.assertFalse(public_termux.jeton_valide("abc123", "abc123"))
        self.assertFalse(public_termux.jeton_valide(None, "abc123"))
        self.assertFalse(public_termux.jeton_valide("Bearer abc123", ""))

    def test_extraire_url_tunnel(self):
        ligne = "2026-12-25T21:00:00Z INF |  https://joyeux-lapin-bleu-42.trycloudflare.com  |"
        self.assertEqual(public_termux.extraire_url_tunnel(ligne), "https://joyeux-lapin-bleu-42.trycloudflare.com")
        self.assertIsNone(public_termux.extraire_url_tunnel("INF Starting tunnel"))
        self.assertIsNone(public_termux.extraire_url_tunnel(""))
        self.assertIsNone(public_termux.extraire_url_tunnel("https://example.com"))

    def test_trouver_cloudflared_variable_env(self):
        ancien = os.environ.get("TERMUX_CONTROLE_CLOUDFLARED")
        os.environ["TERMUX_CONTROLE_CLOUDFLARED"] = "/chemin/factice/cloudflared"
        try:
            self.assertEqual(public_termux.trouver_cloudflared(), "/chemin/factice/cloudflared")
        finally:
            if ancien is None:
                os.environ.pop("TERMUX_CONTROLE_CLOUDFLARED", None)
            else:
                os.environ["TERMUX_CONTROLE_CLOUDFLARED"] = ancien


class TestShellLimites(unittest.TestCase):
    def setUp(self):
        self._vrai_executeur = tc._executeur
        self._vrai_presente = tc._commande_presente
        self._vrai_simulation = tc.SIMULATION
        tc.SIMULATION = False
        tc._commande_presente = lambda nom: True
        self.timeouts = []

    def tearDown(self):
        tc._executeur = self._vrai_executeur
        tc._commande_presente = self._vrai_presente
        tc.SIMULATION = self._vrai_simulation

    def test_commande_trop_longue_refusee(self):
        res = tc.executer_action("shell", {"commande": "echo " + "x" * tc.LONGUEUR_MAX_SHELL})
        self.assertFalse(res["ok"])
        self.assertIn("trop longue", res["erreur"])
        self.assertIn(str(tc.LONGUEUR_MAX_SHELL), res["erreur"])

    def test_delai_plafonne(self):
        def faux(args, timeout=10, entree=None, cwd=None):
            self.timeouts.append(timeout)
            return 0, "ok\n", ""

        tc._executeur = faux
        res = tc.executer_action("shell", {"commande": "echo ok", "delai_s": 9999})
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.timeouts[-1], tc.DELAI_MAX_SHELL)
        res = tc.executer_action("shell", {"commande": "echo ok", "delai_s": 0})
        self.assertTrue(res["ok"])
        self.assertEqual(self.timeouts[-1], 1)

    def test_commande_a_la_limite_acceptee(self):
        tc._executeur = lambda args, timeout=10, entree=None, cwd=None: (0, "ok\n", "")
        commande = "a" * tc.LONGUEUR_MAX_SHELL
        res = tc.executer_action("shell", {"commande": commande})
        self.assertTrue(res["ok"], res)


class TestServeurMcpHttp(unittest.TestCase):
    JETON = "jeton-de-test-tres-long-0123456789abcdef"

    @classmethod
    def setUpClass(cls):
        tc.activer_simulation()
        web_termux.configurer_jeton(cls.JETON)
        cls.serveur = web_termux.ServeurHTTP(("127.0.0.1", 0), web_termux.GestionnaireHTTP)
        cls.port = cls.serveur.server_address[1]
        threading.Thread(target=cls.serveur.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.serveur.shutdown()
        cls.serveur.server_close()
        web_termux.configurer_jeton(None)
        tc.SIMULATION = False

    def mcp(self, message, jeton="ok", entetes=None):
        tete = {}
        if jeton == "ok":
            tete["Authorization"] = "Bearer " + self.JETON
        elif jeton:
            tete["Authorization"] = "Bearer " + jeton
        if entetes:
            tete.update(entetes)
        return appel_http(self.port, "POST", "/mcp", corps=message, entetes=tete)

    def rpc(self, methode, params=None, identifiant=1, jeton="ok"):
        message = {"jsonrpc": "2.0", "method": methode}
        if identifiant is not None:
            message["id"] = identifiant
        if params is not None:
            message["params"] = params
        return self.mcp(message, jeton=jeton)

    # --- authentification ---

    def test_mcp_sans_jeton_401(self):
        code, entetes, corps = self.rpc("initialize", {"protocolVersion": "2024-11-05"}, jeton=None)
        self.assertEqual(code, 401)
        self.assertIn("Bearer", entetes.get("www-authenticate", ""))
        self.assertIn("Jeton", corps["erreur"])
        self.assertNotIn(self.JETON, json.dumps(corps))

    def test_mcp_mauvais_jeton_401(self):
        code, _, corps = self.rpc("tools/list", jeton="mauvais-jeton")
        self.assertEqual(code, 401)
        self.assertNotIn(self.JETON, json.dumps(corps))

    def test_mcp_entete_mal_forme_401(self):
        code, _, _ = appel_http(self.port, "POST", "/mcp", corps={"jsonrpc": "2.0", "id": 1, "method": "ping"},
                                entetes={"Authorization": self.JETON})
        self.assertEqual(code, 401)

    # --- protocole MCP ---

    def test_initialize(self):
        code, entetes, corps = self.rpc(
            "initialize",
            {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "Freebuff", "version": "1"}},
        )
        self.assertEqual(code, 200)
        self.assertIn("application/json", entetes.get("content-type", ""))
        self.assertEqual(corps["result"]["protocolVersion"], "2025-03-26")
        self.assertEqual(corps["result"]["serverInfo"]["name"], "termux-controle")
        self.assertIn("tools", corps["result"]["capabilities"])

    def test_notification_202_sans_corps(self):
        code, _, corps = self.rpc("notifications/initialized", identifiant=None)
        self.assertEqual(code, 202)
        self.assertIsNone(corps)

    def test_tools_list_13_outils(self):
        code, _, corps = self.rpc("tools/list")
        self.assertEqual(code, 200)
        outils = corps["result"]["tools"]
        self.assertEqual(len(outils), 13)
        noms = {o["name"] for o in outils}
        self.assertIn("termux_batterie", noms)
        self.assertIn("termux_shell", noms)
        self.assertIn("termux_mode_sonnerie", noms)

    def test_tools_call_batterie(self):
        code, _, corps = self.rpc("tools/call", {"name": "termux_batterie", "arguments": {}}, identifiant=7)
        self.assertEqual(code, 200)
        self.assertEqual(corps["id"], 7)
        self.assertFalse(corps["result"]["isError"])
        self.assertIn("82 %", corps["result"]["content"][0]["text"])

    def test_tools_call_toast(self):
        code, _, corps = self.rpc("tools/call", {"name": "termux_toast", "arguments": {"texte": "Coucou Freebuff"}})
        self.assertEqual(code, 200)
        self.assertFalse(corps["result"]["isError"])
        self.assertIn("Coucou Freebuff", corps["result"]["content"][0]["text"])

    def test_tools_call_outil_inconnu(self):
        code, _, corps = self.rpc("tools/call", {"name": "termux_danser", "arguments": {}})
        self.assertEqual(code, 200)
        self.assertEqual(corps["error"]["code"], -32602)

    def test_lot_json_rpc(self):
        lot = [
            {"jsonrpc": "2.0", "id": 1, "method": "ping"},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ]
        code, _, corps = self.mcp(lot)
        self.assertEqual(code, 200)
        self.assertEqual(len(corps), 2)
        self.assertEqual(corps[0]["id"], 1)
        self.assertEqual(len(corps[1]["result"]["tools"]), 13)

    def test_json_invalide(self):
        code, _, corps = appel_http(self.port, "POST", "/mcp", corps="pas du json",
                                    entetes={"Authorization": "Bearer " + self.JETON})
        self.assertEqual(code, 400)
        self.assertEqual(corps["error"]["code"], -32700)

    def test_get_mcp_sans_sse_renvoie_405(self):
        code, entetes, corps = appel_http(self.port, "GET", "/mcp", entetes={"Authorization": "Bearer " + self.JETON})
        self.assertEqual(code, 405)
        self.assertEqual(entetes.get("allow"), "POST")
        self.assertIn("error", corps)

    def test_get_mcp_sans_jeton_401(self):
        code, _, _ = appel_http(self.port, "GET", "/mcp")
        self.assertEqual(code, 401)

    def test_delete_mcp_renvoie_405(self):
        code, entetes, _ = appel_http(self.port, "DELETE", "/mcp", entetes={"Authorization": "Bearer " + self.JETON})
        self.assertEqual(code, 405)
        self.assertEqual(entetes.get("allow"), "POST")

    # --- API locale et distante ---

    def test_api_etat_local_sans_jeton(self):
        code, _, corps = appel_http(self.port, "GET", "/api/etat")
        self.assertEqual(code, 200)
        self.assertTrue(corps["api"]["ok"])

    def test_api_etat_distant_sans_jeton_401(self):
        code, _, _ = appel_http(self.port, "GET", "/api/etat", entetes={"Host": "abc-def.trycloudflare.com"})
        self.assertEqual(code, 401)

    def test_api_etat_distant_avec_jeton(self):
        code, _, corps = appel_http(
            self.port, "GET", "/api/etat",
            entetes={"Host": "abc-def.trycloudflare.com", "Authorization": "Bearer " + self.JETON},
        )
        self.assertEqual(code, 200)
        self.assertIn("82 %", corps["batterie"]["rapport"])

    def test_api_action_distante_sans_jeton_401(self):
        code, _, _ = appel_http(
            self.port, "POST", "/api/action", corps={"action": "shell", "params": {"commande": "id"}},
            entetes={"Host": "abc-def.trycloudflare.com"},
        )
        self.assertEqual(code, 401)

    def test_page_publique_sans_jeton(self):
        code, entetes, corps = appel_http(self.port, "GET", "/", entetes={"Host": "abc-def.trycloudflare.com"})
        self.assertEqual(code, 200)
        self.assertIn("text/html", entetes.get("content-type", ""))
        self.assertIn("Contrôle Termux", corps)


class TestPublicBoutEnBout(unittest.TestCase):
    """Lance vraiment « python termux_controle.py public » avec un faux cloudflared."""

    def test_public_avec_faux_tunnel(self):
        with tempfile.TemporaryDirectory() as dossier:
            home = Path(dossier)
            faux = home / "cloudflared"
            faux.write_text(
                "#!/bin/sh\n"
                "echo 'INF Merci |  https://demo-julu-test.trycloudflare.com  |' >&2\n"
                "exec sleep 30\n",
                encoding="utf-8",
            )
            faux.chmod(0o755)
            port = port_libre()
            env = dict(
                os.environ,
                HOME=str(home),
                TERMUX_CONTROLE_CLOUDFLARED=str(faux),
                TERMUX_CONTROLE_SIMULATION="1",
            )
            processus = subprocess.Popen(
                [sys.executable, str(RACINE / "termux_controle.py"), "public", "--port", str(port)],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                env=env,
            )
            lignes = queue.Queue()

            def lire():
                for ligne in processus.stdout:
                    lignes.put(ligne.rstrip("\n"))
                lignes.put(None)

            threading.Thread(target=lire, daemon=True).start()

            sortie = []
            debut = time.time()
            while time.time() - debut < 25:
                try:
                    ligne = lignes.get(timeout=0.5)
                except queue.Empty:
                    if processus.poll() is not None:
                        break
                    continue
                if ligne is None:
                    break
                sortie.append(ligne)
                if "ne s'endorme pas" in ligne:
                    break
            try:
                texte = "\n".join(sortie)
                self.assertIn("URL du serveur MCP : https://demo-julu-test.trycloudflare.com/mcp", texte)
                self.assertIn("custom mcp", texte.lower())
                self.assertIn("change à chaque redémarrage", texte)

                # Le jeton est dans le fichier local (droits 600) et il est affiché.
                fichier_jeton = home / ".termux-controle-token"
                self.assertTrue(fichier_jeton.is_file())
                self.assertEqual(stat.S_IMODE(fichier_jeton.stat().st_mode), 0o600)
                jeton = fichier_jeton.read_text(encoding="utf-8").strip()
                self.assertGreaterEqual(len(jeton), 32)
                self.assertIn("Jeton (Bearer)     : " + jeton, texte)

                # Le serveur local répond vraiment sur /mcp, avec et sans jeton.
                code, _, _ = appel_http(port, "POST", "/mcp", corps={"jsonrpc": "2.0", "id": 1, "method": "ping"})
                self.assertEqual(code, 401)

                tete = {"Authorization": "Bearer " + jeton}
                code, _, corps = appel_http(
                    port, "POST", "/mcp",
                    corps={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": "termux_batterie", "arguments": {}}},
                    entetes=tete,
                )
                self.assertEqual(code, 200)
                self.assertIn("82 %", corps["result"]["content"][0]["text"])

                code, _, corps = appel_http(port, "GET", "/")
                self.assertEqual(code, 200)
                self.assertIn("Contrôle Termux", corps)
            finally:
                if processus.poll() is None:
                    processus.send_signal(signal.SIGINT)
                try:
                    processus.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    processus.kill()
                    processus.wait(timeout=5)
                while True:
                    try:
                        ligne = lignes.get(timeout=1)
                    except queue.Empty:
                        break
                    if ligne is None:
                        break
                    sortie.append(ligne)
            texte_final = "\n".join(sortie)
            self.assertIn("arrêté", texte_final)
            self.assertNotIn("Traceback", texte_final)

    def test_jeton_commande_cli(self):
        with tempfile.TemporaryDirectory() as dossier:
            env = dict(os.environ, HOME=dossier, TERMUX_CONTROLE_SIMULATION="1")
            proc = subprocess.run(
                [sys.executable, str(RACINE / "termux_controle.py"), "jeton"],
                capture_output=True, text=True, env=env, timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            jeton = (Path(dossier) / ".termux-controle-token").read_text(encoding="utf-8").strip()
            self.assertIn("Jeton actuel     : " + jeton, proc.stdout)
            self.assertIn("droits 600", proc.stdout)

    def test_raccourci_widget_present(self):
        raccourci = RACINE / "shortcuts" / "Controle.sh"
        self.assertTrue(raccourci.is_file())
        contenu = raccourci.read_text(encoding="utf-8")
        self.assertIn("termux_controle.py public", contenu)


if __name__ == "__main__":
    unittest.main()
