# -*- coding: utf-8 -*-
"""Tests hors téléphone : les commandes sont simulées."""

import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

import termux_controle as tc  # noqa: E402
import mcp_termux  # noqa: E402
import web_termux  # noqa: E402


class BaseSimulee(unittest.TestCase):
    def setUp(self):
        self._vrai_executeur = tc._executeur
        self._vrai_presente = tc._commande_presente
        self._vrai_simulation = tc.SIMULATION
        self.appels = []
        self.reponses = []
        tc.SIMULATION = False
        tc._commande_presente = lambda nom: True

        def faux_executeur(args, timeout=10, entree=None, cwd=None):
            self.appels.append(list(args))
            if self.reponses:
                return self.reponses.pop(0)
            return 0, "", ""

        tc._executeur = faux_executeur

    def tearDown(self):
        tc._executeur = self._vrai_executeur
        tc._commande_presente = self._vrai_presente
        tc.SIMULATION = self._vrai_simulation


class TestBatterieWifi(BaseSimulee):
    def test_batterie_ok(self):
        tc._executeur = lambda args, timeout=10, entree=None, cwd=None: (
            0,
            json.dumps({"percentage": 82, "status": "CHARGING", "plugged": "PLUGGED_AC", "temperature": 31.0}),
            "",
        )
        res = tc.executer_action("batterie")
        self.assertTrue(res["ok"])
        self.assertIn("82 %", res["rapport"])
        self.assertIn("en charge", res["rapport"])
        self.assertIn("secteur", res["rapport"])

    def test_batterie_sans_appli_termux_api(self):
        self.reponses = [(1, "", "Failed to run termux-battery-status")]
        res = tc.executer_action("batterie")
        self.assertFalse(res["ok"])
        self.assertIn("Termux:API", res["erreur"])

    def test_commande_absente_message_clair(self):
        tc._commande_presente = lambda nom: False
        res = tc.executer_action("batterie")
        self.assertFalse(res["ok"])
        self.assertIn("Termux:API", res["erreur"])
        self.assertIn("pkg install termux-api", res["erreur"])

    def test_batterie_reponse_invalide(self):
        self.reponses = [(0, "pas du json", "")]
        res = tc.executer_action("batterie")
        self.assertFalse(res["ok"])
        self.assertIn("pas compris", res["erreur"])

    def test_wifi_imbrique(self):
        self.reponses = [(0, json.dumps({"connectionInfo": {"SSID": "Wifi maison", "IP": "192.168.1.42"}}), "")]
        res = tc.executer_action("wifi")
        self.assertTrue(res["ok"])
        self.assertIn("Wifi maison", res["rapport"])
        self.assertIn("192.168.1.42", res["rapport"])

    def test_wifi_plat_et_absent(self):
        self.reponses = [(0, json.dumps({"SSID": "<unknown ssid>"}), "")]
        res = tc.executer_action("wifi")
        self.assertTrue(res["ok"])
        self.assertIn("pas de réseau", res["rapport"])

    def test_wifi_plat(self):
        self.reponses = [(0, json.dumps({"SSID": "Chez Julu", "IP": "10.0.0.3"}), "")]
        res = tc.executer_action("wifi")
        self.assertTrue(res["ok"])
        self.assertIn("Chez Julu", res["rapport"])


class TestVolumeSonnerie(BaseSimulee):
    VOLUMES = [
        {"stream": "ring", "volume": 5, "max_volume": 7, "muted": False},
        {"stream": "music", "volume": 9, "max_volume": 15, "muted": True},
    ]

    def test_lire_tous_les_volumes(self):
        self.reponses = [(0, json.dumps(self.VOLUMES), "")]
        res = tc.executer_action("volume")
        self.assertTrue(res["ok"])
        self.assertIn("Sonneries : 5/7", res["rapport"])
        self.assertIn("muet", res["rapport"])

    def test_regler_volume(self):
        self.reponses = [(0, json.dumps(self.VOLUMES), ""), (0, "", "")]
        res = tc.executer_action("volume", {"flux": "ring", "niveau": 7})
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.appels[-1], ["termux-volume", "ring", "7"])
        self.assertIn("7/7", res["rapport"])

    def test_volume_flux_inconnu(self):
        self.reponses = [(0, json.dumps(self.VOLUMES), "")]
        res = tc.executer_action("volume", {"flux": "micro", "niveau": 3})
        self.assertFalse(res["ok"])
        self.assertIn("Flux de volume inconnu", res["erreur"])

    def test_volume_niveau_trop_grand(self):
        self.reponses = [(0, json.dumps(self.VOLUMES), "")]
        res = tc.executer_action("volume", {"flux": "ring", "niveau": 99})
        self.assertFalse(res["ok"])
        self.assertIn("entre 0 et 7", res["erreur"])

    def test_mode_sonnerie_vibreur(self):
        res = tc.executer_action("mode_sonnerie", {"mode": "vibreur"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.appels[-1], ["cmd", "audio", "set-ringer-mode", "vibrate"])
        self.assertIn("vibreur", res["rapport"])

    def test_mode_sonnerie_silence(self):
        res = tc.executer_action("mode_sonnerie", {"mode": "silence"})
        self.assertTrue(res["ok"])
        self.assertEqual(self.appels[-1][-1], "silent")

    def test_mode_sonnerie_refuse_par_android(self):
        self.reponses = [(1, "", "Error: ringer mode not allowed")]
        res = tc.executer_action("mode_sonnerie", {"mode": "silence"})
        self.assertFalse(res["ok"])
        self.assertIn("Android a refusé", res["erreur"])

    def test_mode_sonnerie_inconnu(self):
        res = tc.executer_action("mode_sonnerie", {"mode": "disco"})
        self.assertFalse(res["ok"])
        self.assertIn("Mode sonnerie inconnu", res["erreur"])


class TestBoutonsSimples(BaseSimulee):
    def test_torche(self):
        res = tc.executer_action("torche", {"etat": "on"})
        self.assertTrue(res["ok"])
        self.assertEqual(self.appels[-1], ["termux-torch", "on"])
        res = tc.executer_action("torche", {"etat": "off"})
        self.assertEqual(self.appels[-1], ["termux-torch", "off"])

    def test_torche_etat_invalide(self):
        res = tc.executer_action("torche", {"etat": "clignote"})
        self.assertFalse(res["ok"])

    def test_vibrer(self):
        res = tc.executer_action("vibrer", {"duree_ms": 1000})
        self.assertTrue(res["ok"])
        self.assertEqual(self.appels[-1], ["termux-vibrate", "-d", "1000"])
        tc.executer_action("vibrer", {"duree_ms": 200, "forcer": True})
        self.assertEqual(self.appels[-1], ["termux-vibrate", "-d", "200", "-f"])

    def test_notification(self):
        res = tc.executer_action("notification")
        self.assertTrue(res["ok"])
        self.assertEqual(self.appels[-1][0], "termux-notification")
        self.assertIn("--title", self.appels[-1])

    def test_toast(self):
        res = tc.executer_action("toast", {"texte": "Salut Julu"})
        self.assertTrue(res["ok"])
        self.assertEqual(self.appels[-1], ["termux-toast", "Salut Julu"])
        self.assertFalse(tc.executer_action("toast", {"texte": "  "})["ok"])

    def test_presse_papier_lire_ecrire(self):
        self.reponses = [(0, "Mon texte copié", "")]
        res = tc.executer_action("presse_papier", {"action": "lire"})
        self.assertTrue(res["ok"])
        self.assertEqual(res["donnees"]["texte"], "Mon texte copié")
        res = tc.executer_action("presse_papier", {"action": "ecrire", "texte": "Coucou"})
        self.assertTrue(res["ok"])
        self.assertEqual(self.appels[-1], ["termux-clipboard-set", "Coucou"])

    def test_presse_papier_vide(self):
        self.reponses = [(0, "", "")]
        res = tc.executer_action("presse_papier", {"action": "lire"})
        self.assertTrue(res["ok"])
        self.assertIn("vide", res["rapport"])

    def test_ouvrir_url(self):
        res = tc.executer_action("ouvrir_url", {"url": "https://freebuff.com"})
        self.assertTrue(res["ok"])
        self.assertEqual(self.appels[-1], ["termux-open", "https://freebuff.com"])
        res = tc.executer_action("ouvrir_url", {"url": "javascript:alert(1)"})
        self.assertFalse(res["ok"])
        self.assertIn("http", res["erreur"])

    def test_verifier_quand_tout_est_la(self):
        res = tc.executer_action("verifier")
        self.assertTrue(res["ok"])
        self.assertIn("prêt", res["rapport"])

    def test_action_inconnue(self):
        res = tc.executer_action("danser")
        self.assertFalse(res["ok"])
        self.assertIn("Action inconnue", res["erreur"])


class TestScriptsEtShell(BaseSimulee):
    def setUp(self):
        super().setUp()
        self.dossier = tempfile.TemporaryDirectory()
        self._env_sauve = {k: os.environ.get(k) for k in ("TERMUX_CONTROLE_SCRIPT_SONNERIES", "TERMUX_CONTROLE_SCRIPT_PHOTOS")}
        for k in self._env_sauve:
            os.environ.pop(k, None)

    def tearDown(self):
        self.dossier.cleanup()
        for k, v in self._env_sauve.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        super().tearDown()

    def test_script_introuvable(self):
        os.environ["TERMUX_CONTROLE_SCRIPT_PHOTOS"] = str(Path(self.dossier.name) / "absent.sh")
        res = tc.executer_action("lancer_script", {"nom": "photos"})
        self.assertFalse(res["ok"])
        self.assertIn("TERMUX_CONTROLE_SCRIPT_PHOTOS", res["erreur"])

    def test_script_sh_trouve_et_lance(self):
        script = Path(self.dossier.name) / "gestionnaire-sonneries.sh"
        script.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        os.environ["TERMUX_CONTROLE_SCRIPT_SONNERIES"] = str(script)
        self.reponses = [(0, "Sonneries mises à jour\n", "")]
        res = tc.executer_action("lancer_script", {"nom": "sonneries"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.appels[-1], ["bash", str(script)])
        self.assertIn("Sonneries mises à jour", res["rapport"])

    def test_script_echoue(self):
        script = Path(self.dossier.name) / "mes-photos.sh"
        script.write_text("#!/bin/sh\nexit 3\n", encoding="utf-8")
        os.environ["TERMUX_CONTROLE_SCRIPT_PHOTOS"] = str(script)
        self.reponses = [(3, "oups", "")]
        res = tc.executer_action("lancer_script", {"nom": "photos"})
        self.assertFalse(res["ok"])
        self.assertIn("code 3", res["erreur"])

    def test_script_inconnu(self):
        res = tc.executer_action("lancer_script", {"nom": "meteo"})
        self.assertFalse(res["ok"])
        self.assertIn("Script inconnu", res["erreur"])

    def test_shell_ok(self):
        self.reponses = [(0, "Linux localhost 6.1\n", "")]
        res = tc.executer_action("shell", {"commande": "uname -a"})
        self.assertTrue(res["ok"])
        self.assertEqual(self.appels[-1], ["sh", "-c", "uname -a"])
        self.assertIn("Code retour : 0", res["rapport"])
        self.assertIn("Linux localhost", res["rapport"])

    def test_shell_erreur_stderr(self):
        self.reponses = [(2, "", "ls: impossible d'accéder")]
        res = tc.executer_action("shell", {"commande": "ls /nimporte"})
        self.assertTrue(res["ok"])
        self.assertIn("Code retour : 2", res["rapport"])
        self.assertIn("impossible d'accéder", res["rapport"])

    def test_shell_vide(self):
        res = tc.executer_action("shell", {"commande": "  "})
        self.assertFalse(res["ok"])

    def test_shell_delai_depasse(self):
        self.reponses = [(124, "", "délai dépassé (30 s)")]
        res = tc.executer_action("shell", {"commande": "dormir"})
        self.assertFalse(res["ok"])
        self.assertIn("délai", res["erreur"])


class TestNouveauxOutils(BaseSimulee):
    def test_infos_appareil(self):
        tc._executeur = lambda args, timeout=10, entree=None, cwd=None: (
            0, {"ro.product.brand": "Xiaomi", "ro.product.model": "Redmi", "ro.build.version.release": "14", "ro.build.version.sdk": "34"}.get(args[1], ""), ""
        )
        res = tc.executer_action("infos_appareil")
        self.assertTrue(res["ok"], res)
        self.assertIn("Xiaomi Redmi", res["rapport"])
        self.assertIn("Android 14", res["rapport"])

    def test_stockage(self):
        res = tc.executer_action("stockage")
        self.assertTrue(res["ok"], res)
        self.assertIn("Go", res["rapport"])

    def test_luminosite_lire_et_regler(self):
        self.reponses = [(0, "128\n", "")]
        res = tc.executer_action("luminosite")
        self.assertTrue(res["ok"], res)
        self.assertIn("128/255", res["rapport"])
        res = tc.executer_action("luminosite", {"valeur": 40})
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.appels[-1], ["termux-brightness", "40"])
        self.assertFalse(tc.executer_action("luminosite", {"valeur": 999})["ok"])

    def test_localisation(self):
        self.reponses = [(0, json.dumps({"latitude": 48.85, "longitude": 2.35, "accuracy": 15.0}), "")]
        res = tc.executer_action("localisation", {"fournisseur": "gps"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.appels[-1], ["termux-location", "-p", "gps"])
        self.assertIn("48.85", res["rapport"])

    def test_capteurs_liste_et_mesure(self):
        self.reponses = [(0, json.dumps({"sensors": ["accelerometer", "light"]}), "")]
        res = tc.executer_action("capteurs")
        self.assertTrue(res["ok"], res)
        self.assertIn("accelerometer", res["rapport"])
        self.reponses = [(0, json.dumps({"accelerometer": {"values": [0.1, 9.8, 0.2]}}), "")]
        res = tc.executer_action("capteurs", {"nom": "accelerometer"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.appels[-1], ["termux-sensor", "-s", "accelerometer", "-n", "1"])

    def test_notifications_applications_sms_contacts_appels(self):
        self.reponses = [(0, json.dumps([{"title": "Message", "content": "Salut", "packageName": "com.app"}]), "")]
        res = tc.executer_action("notifications")
        self.assertTrue(res["ok"], res)
        self.assertIn("Message", res["rapport"])
        self.reponses = [(0, "package:com.termux\npackage:com.android.chrome\n", "")]
        res = tc.executer_action("applications", {"filtre": "chrome"})
        self.assertTrue(res["ok"], res)
        self.assertIn("com.android.chrome", res["rapport"])
        self.assertNotIn("com.termux", res["rapport"])
        self.reponses = [(0, json.dumps([{"number": "+336", "body": "Coucou", "received": "2026-12-25"}]), "")]
        res = tc.executer_action("sms", {"limite": 3})
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.appels[-1], ["termux-sms-list", "-l", "3"])
        self.assertIn("Coucou", res["rapport"])
        self.reponses = [(0, json.dumps([{"name": "Julu", "number": "+337"}]), "")]
        res = tc.executer_action("contacts")
        self.assertTrue(res["ok"], res)
        self.assertIn("Julu", res["rapport"])
        self.reponses = [(0, json.dumps([{"name": "Julu", "number": "+337", "type": "MISSED", "date": "2026-12-25"}]), "")]
        res = tc.executer_action("journal_appels")
        self.assertTrue(res["ok"], res)
        self.assertIn("appel manqué", res["rapport"])

    def test_fichiers_lire_ecrire_chercher(self):
        with tempfile.TemporaryDirectory() as dossier:
            base = Path(dossier)
            res = tc.executer_action("ecrire_fichier", {"chemin": str(base / "notes" / "liste.txt"), "contenu": "alpha\nbeta\n"})
            self.assertTrue(res["ok"], res)
            res = tc.executer_action("ecrire_fichier", {"chemin": str(base / "notes" / "liste.txt"), "contenu": "gamma\n", "ajouter": True})
            self.assertTrue(res["ok"], res)
            res = tc.executer_action("lire_fichier", {"chemin": str(base / "notes" / "liste.txt")})
            self.assertTrue(res["ok"], res)
            self.assertIn("gamma", res["rapport"])
            res = tc.executer_action("lister_fichiers", {"chemin": str(base)})
            self.assertTrue(res["ok"], res)
            self.assertIn("notes/", res["rapport"])
            res = tc.executer_action("chercher_fichiers", {"terme": "beta", "dossier": str(base), "dans_contenu": True})
            self.assertTrue(res["ok"], res)
            self.assertIn("liste.txt", res["rapport"])
            res = tc.executer_action("lire_fichier", {"chemin": str(base / "absent.txt")})
            self.assertFalse(res["ok"])

    def test_controle_ecran_et_applications(self):
        res = tc.executer_action("toucher", {"x": 100, "y": 200})
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.appels[-1], ["input", "tap", "100", "200"])
        res = tc.executer_action("glisser", {"x1": 0, "y1": 0, "x2": 10, "y2": 500, "duree_ms": 400})
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.appels[-1], ["input", "swipe", "0", "0", "10", "500", "400"])
        res = tc.executer_action("saisir_texte", {"texte": "bonjour julu", "valider": True})
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.appels[-2], ["input", "text", "bonjour%sjulu"])
        self.assertEqual(self.appels[-1], ["input", "keyevent", "66"])
        res = tc.executer_action("touche", {"touche": "retour"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.appels[-1], ["input", "keyevent", "4"])
        self.assertFalse(tc.executer_action("touche", {"touche": "inconnue"})["ok"])
        self.assertFalse(tc.executer_action("toucher", {"x": "abc", "y": 1})["ok"])
        res = tc.executer_action("ouvrir_app", {"paquet": "com.android.chrome"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.appels[-1][0], "monkey")
        self.assertFalse(tc.executer_action("ouvrir_app", {"paquet": "pas un paquet"})["ok"])
        res = tc.executer_action("media", {"commande": "pause"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.appels[-1], ["termux-media-player", "pause"])
        res = tc.executer_action("parler", {"texte": "Bonjour Julu", "langue": "fr"})
        self.assertTrue(res["ok"], res)
        self.assertEqual(self.appels[-1], ["termux-tts-speak", "-l", "fr", "Bonjour Julu"])
        self.assertFalse(tc.executer_action("parler", {"texte": "  "})["ok"])


class TestMcp(BaseSimulee):
    def rpc(self, methode, params=None, identifiant=1):
        requete = {"jsonrpc": "2.0", "method": methode}
        if identifiant is not None:
            requete["id"] = identifiant
        if params is not None:
            requete["params"] = params
        return mcp_termux.traiter_requete(requete)

    def test_initialize(self):
        rep = self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "Freebuff", "version": "1"}})
        self.assertEqual(rep["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(rep["result"]["serverInfo"]["name"], "termux-controle")
        self.assertIn("tools", rep["result"]["capabilities"])

    def test_notification_sans_reponse(self):
        self.assertIsNone(self.rpc("notifications/initialized", identifiant=None))

    def test_ping(self):
        self.assertEqual(self.rpc("ping")["result"], {})

    def test_tools_list(self):
        outils = self.rpc("tools/list")["result"]["tools"]
        noms = {o["name"] for o in outils}
        attendus = {
            "termux_batterie", "termux_wifi", "termux_volume", "termux_mode_sonnerie",
            "termux_torche", "termux_vibrer", "termux_notification", "termux_toast",
            "termux_presse_papier", "termux_ouvrir_url", "termux_lancer_script",
            "termux_shell", "termux_verifier",
            "termux_infos_appareil", "termux_stockage", "termux_luminosite", "termux_localisation",
            "termux_capteurs", "termux_notifications", "termux_applications", "termux_sms",
            "termux_contacts", "termux_journal_appels", "termux_lister_fichiers", "termux_lire_fichier",
            "termux_ecrire_fichier", "termux_chercher_fichiers", "termux_toucher", "termux_glisser",
            "termux_saisir_texte", "termux_touche", "termux_capture_ecran", "termux_photo",
            "termux_ouvrir_app", "termux_media", "termux_parler",
        }
        self.assertEqual(len(outils), 36)
        self.assertEqual(noms, attendus)
        for outil in outils:
            self.assertEqual(outil["inputSchema"]["type"], "object")
            self.assertTrue(outil["description"])

    def test_tools_call_toast(self):
        rep = self.rpc("tools/call", {"name": "termux_toast", "arguments": {"texte": "Coucou Freebuff"}})
        self.assertFalse(rep["result"]["isError"])
        self.assertIn("Coucou Freebuff", rep["result"]["content"][0]["text"])
        self.assertEqual(self.appels[-1], ["termux-toast", "Coucou Freebuff"])

    def test_tools_call_batterie(self):
        self.reponses = [(0, json.dumps({"percentage": 55, "status": "DISCHARGING", "plugged": "UNPLUGGED"}), "")]
        rep = self.rpc("tools/call", {"name": "termux_batterie", "arguments": {}})
        self.assertFalse(rep["result"]["isError"])
        self.assertIn("55 %", rep["result"]["content"][0]["text"])

    def test_tools_call_erreur_propre(self):
        tc._commande_presente = lambda nom: False
        rep = self.rpc("tools/call", {"name": "termux_batterie", "arguments": {}})
        self.assertTrue(rep["result"]["isError"])
        self.assertIn("Termux:API", rep["result"]["content"][0]["text"])

    def test_outil_inconnu(self):
        rep = self.rpc("tools/call", {"name": "termux_danser", "arguments": {}})
        self.assertEqual(rep["error"]["code"], -32602)

    def test_methode_inconnue(self):
        rep = self.rpc("resources/list")
        self.assertEqual(rep["error"]["code"], -32601)

    def test_texte_accents_et_unicode(self):
        rep = self.rpc("tools/call", {"name": "termux_toast", "arguments": {"texte": "Été à Noël 🎄"}})
        texte = json.dumps(rep, ensure_ascii=False)
        self.assertIn("Été à Noël 🎄", texte)


class TestMcpProcessus(unittest.TestCase):
    """Lance vraiment le serveur MCP en sous-processus, en mode simulation."""

    def test_flux_stdio(self):
        env = dict(os.environ, TERMUX_CONTROLE_SIMULATION="1")
        entrees = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "termux_batterie", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "termux_shell", "arguments": {"commande": "echo salut"}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "termux_mode_sonnerie", "arguments": {"mode": "vibreur"}}},
        ]
        texte = "\n".join(json.dumps(e) for e in entrees) + "\n"
        proc = subprocess.run(
            [sys.executable, str(RACINE / "termux_controle.py"), "mcp"],
            input=texte, capture_output=True, text=True, env=env, timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lignes = [l for l in proc.stdout.splitlines() if l.strip()]
        self.assertEqual(len(lignes), 5)
        reponses = {r["id"]: r for r in (json.loads(l) for l in lignes)}
        self.assertEqual(reponses[1]["result"]["serverInfo"]["name"], "termux-controle")
        self.assertEqual(len(reponses[2]["result"]["tools"]), 36)
        self.assertIn("82 %", reponses[3]["result"]["content"][0]["text"])
        self.assertIn("salut", reponses[4]["result"]["content"][0]["text"])
        self.assertIn("vibreur", reponses[5]["result"]["content"][0]["text"])


class TestServeurWeb(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tc.activer_simulation()
        cls.serveur = web_termux.ServeurHTTP(("127.0.0.1", 0), web_termux.GestionnaireHTTP)
        cls.port = cls.serveur.server_address[1]
        cls.fil = threading.Thread(target=cls.serveur.serve_forever, daemon=True)
        cls.fil.start()
        cls.base = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        cls.serveur.shutdown()
        cls.serveur.server_close()
        tc.SIMULATION = False

    def get(self, chemin):
        with urllib.request.urlopen(self.base + chemin, timeout=5) as rep:
            return rep.status, rep.read().decode("utf-8")

    def post(self, action, params=None):
        donnees = json.dumps({"action": action, "params": params or {}}).encode("utf-8")
        requete = urllib.request.Request(
            self.base + "/api/action", data=donnees,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(requete, timeout=5) as rep:
            return json.loads(rep.read().decode("utf-8"))

    def test_page_html(self):
        code, html = self.get("/")
        self.assertEqual(code, 200)
        for attendu in ("Contrôle Termux", "Mode sonnerie", "Lampe torche", "Presse-papier", "Commande shell", "viewport"):
            self.assertIn(attendu, html)

    def test_etat(self):
        code, corps = self.get("/api/etat")
        self.assertEqual(code, 200)
        etat = json.loads(corps)
        self.assertTrue(etat["simulation"])
        self.assertTrue(etat["api"]["ok"])
        self.assertIn("82 %", etat["batterie"]["rapport"])
        self.assertIn("Wifi de la maison", etat["wifi"]["rapport"])
        self.assertTrue(etat["volumes"]["ok"])
        self.assertEqual(etat["sonnerie"]["mode"], "normal")

    def test_action_http(self):
        rep = self.post("toast", {"texte": "Coucou Julu"})
        self.assertTrue(rep["ok"], rep)
        self.assertIn("Coucou Julu", rep["rapport"])

    def test_action_http_echange_wifi(self):
        rep = self.post("wifi")
        self.assertTrue(rep["ok"])
        self.assertIn("Wifi de la maison", rep["rapport"])

    def test_action_http_erreur(self):
        rep = self.post("inconnue")
        self.assertFalse(rep["ok"])
        self.assertIn("Action inconnue", rep["erreur"])

    def test_page_inconnue(self):
        requete = urllib.request.Request(self.base + "/nimporte")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(requete, timeout=5)
        self.assertEqual(ctx.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
