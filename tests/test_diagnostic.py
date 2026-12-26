# -*- coding: utf-8 -*-
"""Tests de la commande « diagnostic » : jeton, serveur local, tunnel simulé."""

import contextlib
import io
import os
import queue
import signal
import socket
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


def port_libre():
    tampon = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    tampon.bind(("127.0.0.1", 0))
    port = tampon.getsockname()[1]
    tampon.close()
    return port


class TestUrlTunnel(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.dossier.cleanup()

    def test_normaliser_url_tunnel(self):
        self.assertEqual(
            public_termux.normaliser_url_tunnel("https://abc-def.trycloudflare.com/mcp"),
            "https://abc-def.trycloudflare.com",
        )
        self.assertEqual(
            public_termux.normaliser_url_tunnel("https://abc-def.trycloudflare.com/"),
            "https://abc-def.trycloudflare.com",
        )
        self.assertEqual(
            public_termux.normaliser_url_tunnel("  https://abc-def.trycloudflare.com/mcp/  "),
            "https://abc-def.trycloudflare.com",
        )
        self.assertIsNone(public_termux.normaliser_url_tunnel("https://example.com"))
        self.assertIsNone(public_termux.normaliser_url_tunnel(""))
        self.assertIsNone(public_termux.normaliser_url_tunnel(None))

    def test_lire_url_tunnel(self):
        chemin = Path(self.dossier.name) / "tunnel"
        chemin.write_text("https://abc-def.trycloudflare.com\n", encoding="utf-8")
        self.assertEqual(public_termux.lire_url_tunnel(chemin), "https://abc-def.trycloudflare.com")
        chemin.write_text("pas une url\n", encoding="utf-8")
        self.assertIsNone(public_termux.lire_url_tunnel(chemin))
        chemin.write_text("", encoding="utf-8")
        self.assertIsNone(public_termux.lire_url_tunnel(chemin))
        self.assertIsNone(public_termux.lire_url_tunnel(Path(self.dossier.name) / "absent"))


class TestDiagnostic(unittest.TestCase):
    """Commande « diagnostic » : serveur local réel, tunnel redirigé vers ce même serveur."""

    JETON = "jeton-diagnostic-0123456789abcdef0123456789"
    TUNNEL = "https://demo-diagnostic-julu.trycloudflare.com"

    def setUp(self):
        self._simulation = tc.SIMULATION
        tc.activer_simulation()
        self._ancien_home = os.environ.get("HOME")
        self._dossier = tempfile.TemporaryDirectory()
        self.home = Path(self._dossier.name)
        os.environ["HOME"] = str(self.home)
        # Le fichier du jeton existe déjà avec le même jeton que le serveur de test.
        (self.home / ".termux-controle-token").write_text(self.JETON + "\n", encoding="utf-8")
        self._vrai_verifier = public_termux.verifier_mcp
        self.appels = []

    def tearDown(self):
        public_termux.verifier_mcp = self._vrai_verifier
        if self._ancien_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._ancien_home
        self._dossier.cleanup()
        tc.SIMULATION = self._simulation

    def demarrer_serveur(self):
        web_termux.configurer_jeton(self.JETON)
        serveur = web_termux.ServeurHTTP(("127.0.0.1", 0), web_termux.GestionnaireHTTP)
        threading.Thread(target=serveur.serve_forever, daemon=True).start()
        self.addCleanup(web_termux.configurer_jeton, None)
        self.addCleanup(serveur.server_close)
        self.addCleanup(serveur.shutdown)
        return serveur.server_address[1]

    def rediriger_tunnel(self, port, reponse_tunnel=None):
        """Fait croire que https://….trycloudflare.com tombe sur le serveur local."""
        vrai = self._vrai_verifier
        base_locale = f"http://127.0.0.1:{port}"

        def verifier(url, jeton, delai=10):
            self.appels.append(url)
            if url.startswith(self.TUNNEL):
                if reponse_tunnel is not None:
                    return reponse_tunnel
                return vrai(base_locale + "/mcp", jeton, delai=delai)
            return vrai(url, jeton, delai=delai)

        public_termux.verifier_mcp = verifier

    def lancer(self, port, url=None):
        tampon = io.StringIO()
        with contextlib.redirect_stdout(tampon):
            code = public_termux.commande_diagnostic(port=port, url=url)
        return code, tampon.getvalue()

    def test_tout_est_pret(self):
        port = self.demarrer_serveur()
        public_termux.enregistrer_url_tunnel(self.TUNNEL)
        self.rediriger_tunnel(port)
        code, texte = self.lancer(port)
        self.assertEqual(code, 0, texte)
        self.assertIn("[OK] Jeton : " + str(self.home / ".termux-controle-token") + " trouvé (droits 600).", texte)
        self.assertIn("[OK] Serveur local", texte)
        self.assertIn("[OK] Protection : /mcp sans jeton répond 401", texte)
        self.assertIn(f"[OK] MCP local : jeton accepté, {public_termux.NB_OUTILS_ATTENDUS} outils listés.", texte)
        self.assertIn("[OK] Tunnel : " + self.TUNNEL + f"/mcp répond (jeton accepté, {public_termux.NB_OUTILS_ATTENDUS} outils).", texte)
        self.assertIn("Résultat : tout est prêt pour Freebuff.", texte)
        self.assertIn("  URL du serveur MCP : " + self.TUNNEL + "/mcp", texte)
        self.assertIn("  Jeton (Bearer)     : " + self.JETON, texte)
        self.assertIn("Review tools", texte)
        self.assertIn(f"http://127.0.0.1:{port}/mcp", self.appels)

    def test_tunnel_mort(self):
        port = self.demarrer_serveur()
        public_termux.enregistrer_url_tunnel(self.TUNNEL)
        self.rediriger_tunnel(port, reponse_tunnel=(False, 0, "réponse inattendue (code 530)"))
        code, texte = self.lancer(port)
        self.assertEqual(code, 1, texte)
        self.assertIn("[KO] Tunnel : " + self.TUNNEL + "/mcp ne répond pas", texte)
        self.assertIn("ne répond pas pour l'instant", texte)
        self.assertIn("Résultat : il reste des points à corriger", texte)
        self.assertIn("  Jeton (Bearer)     : " + self.JETON, texte)

    def test_url_passee_en_option(self):
        port = self.demarrer_serveur()
        self.rediriger_tunnel(port)
        code, texte = self.lancer(port, url=self.TUNNEL + "/mcp")
        self.assertEqual(code, 0, texte)
        self.assertIn("[OK] Tunnel : " + self.TUNNEL + "/mcp répond", texte)

    def test_url_invalide_en_option(self):
        port = self.demarrer_serveur()
        code, texte = self.lancer(port, url="https://example.com/mcp")
        self.assertEqual(code, 1, texte)
        self.assertIn("[KO] Tunnel : « https://example.com/mcp » n'est pas une adresse", texte)
        self.assertIn("aucune URL de tunnel active", texte)

    def test_fichier_tunnel_absent(self):
        port = self.demarrer_serveur()
        code, texte = self.lancer(port)
        self.assertEqual(code, 1, texte)
        self.assertIn("[KO] Tunnel : aucune URL de tunnel enregistrée", texte)
        self.assertIn(f"[OK] MCP local : jeton accepté, {public_termux.NB_OUTILS_ATTENDUS} outils listés.", texte)
        self.assertIn("aucune URL de tunnel active", texte)

    def test_mauvais_jeton_dans_le_serveur(self):
        port = self.demarrer_serveur()
        # Le fichier du jeton existe avec une autre valeur que celle du serveur.
        (self.home / ".termux-controle-token").write_text("un-jeton-different-0123456789abcdef\n", encoding="utf-8")
        public_termux.enregistrer_url_tunnel(self.TUNNEL)
        self.rediriger_tunnel(port)
        code, texte = self.lancer(port)
        self.assertEqual(code, 1, texte)
        self.assertIn("[KO] MCP local : échec — jeton refusé (401).", texte)
        self.assertIn("relance : python termux_controle.py public", texte)
        self.assertIn("[KO] Tunnel : " + self.TUNNEL + "/mcp ne répond pas : jeton refusé (401).", texte)
        self.assertIn("  Jeton (Bearer)     : un-jeton-different-0123456789abcdef", texte)


class TestDiagnosticLigneDeCommande(unittest.TestCase):
    def test_diagnostic_sans_serveur(self):
        port = port_libre()
        with tempfile.TemporaryDirectory() as dossier:
            env = dict(os.environ, HOME=dossier, TERMUX_CONTROLE_SIMULATION="1")
            proc = subprocess.run(
                [sys.executable, str(RACINE / "termux_controle.py"), "diagnostic", "--port", str(port)],
                capture_output=True, text=True, env=env, timeout=30,
            )
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertIn("Termux Contrôle — diagnostic", proc.stdout)
            self.assertIn("[KO] Serveur local", proc.stdout)
            self.assertIn("aucune URL de tunnel active", proc.stdout)
            self.assertIn("[i]  Mode simulation", proc.stdout)
            self.assertNotIn("Traceback", proc.stdout + proc.stderr)
            jeton = (Path(dossier) / ".termux-controle-token").read_text(encoding="utf-8").strip()
            self.assertIn("Jeton (Bearer)     : " + jeton, proc.stdout)

    def test_public_note_url_tunnel_puis_l_efface(self):
        """« public » (faux cloudflared) note l'URL du tunnel ; « diagnostic » la relit."""
        with tempfile.TemporaryDirectory() as dossier:
            home = Path(dossier)
            faux = home / "cloudflared"
            faux.write_text(
                "#!/bin/sh\n"
                "echo 'INF Merci |  https://demo-diagnostic-cli.trycloudflare.com  |' >&2\n"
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
                fichier_tunnel = home / ".termux-controle-tunnel"
                self.assertTrue(fichier_tunnel.is_file())
                self.assertEqual(
                    fichier_tunnel.read_text(encoding="utf-8").strip(),
                    "https://demo-diagnostic-cli.trycloudflare.com",
                )
                # Diagnostic par la ligne de commande, sans --url : il relit le fichier.
                # (L'URL factice ne répond pas : on vérifie seulement qu'elle est relue.)
                proc = subprocess.run(
                    [sys.executable, str(RACINE / "termux_controle.py"), "diagnostic", "--port", str(port)],
                    capture_output=True, text=True, env=env, timeout=60,
                )
                self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                self.assertIn("[OK] Serveur local", proc.stdout)
                self.assertIn(f"[OK] MCP local : jeton accepté, {public_termux.NB_OUTILS_ATTENDUS} outils listés.", proc.stdout)
                self.assertIn(
                    "URL du serveur MCP : https://demo-diagnostic-cli.trycloudflare.com/mcp",
                    proc.stdout,
                )
                self.assertNotIn("Traceback", proc.stdout + proc.stderr)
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
            self.assertIn("arrêté", "\n".join(sortie))
            self.assertFalse((home / ".termux-controle-tunnel").exists())


if __name__ == "__main__":
    unittest.main()
