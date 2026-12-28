# -*- coding: utf-8 -*-
"""Tests du pont avec Buffy (pont.py), sans téléphone et sans vrai GitHub."""

import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

import pont  # noqa: E402


def ecrire_json(fichier, donnees):
    fichier.parent.mkdir(parents=True, exist_ok=True)
    fichier.write_text(json.dumps(donnees), encoding="utf-8")


class TestTronquer(unittest.TestCase):
    def test_texte_court_inchange(self):
        self.assertEqual(pont.tronquer("bonjour", 100), "bonjour")
        self.assertEqual(pont.tronquer(None, 100), "")

    def test_texte_long_coupe_a_la_limite(self):
        sortie = pont.tronquer("a" * 5000, 200)
        self.assertLessEqual(len(sortie), 200)
        self.assertTrue(sortie.startswith("a" * 100))
        self.assertIn("coupé", sortie)
        self.assertIn("caractères en plus", sortie)


class TestJeton(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.chemin = Path(self.dossier.name) / ".termux-controle-github"

    def tearDown(self):
        self.dossier.cleanup()

    def test_jeton_dans_le_fichier(self):
        self.chemin.write_text("ghp_exemple\n", encoding="utf-8")
        self.assertEqual(pont.lire_jeton(self.chemin), "ghp_exemple")

    def test_variable_environnement_prioritaire(self):
        self.chemin.write_text("dans-fichier\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "dans-env"}):
            self.assertEqual(pont.lire_jeton(self.chemin), "dans-env")

    def test_fichier_vide(self):
        self.chemin.write_text("\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "", "GH_TOKEN": ""}):
            with self.assertRaises(pont.ErreurPont) as ctx:
                pont.lire_jeton(self.chemin)
        self.assertIn("est vide", str(ctx.exception))

    def test_fichier_absent_message_clair(self):
        env = {"GITHUB_TOKEN": "", "GH_TOKEN": "", "TERMUX_CONTROLE_JETON_GITHUB": str(self.chemin)}
        with mock.patch.dict(os.environ, env):
            with self.assertRaises(pont.ErreurPont) as ctx:
                pont.lire_jeton()
        texte = str(ctx.exception)
        self.assertIn("Jeton GitHub introuvable", texte)
        self.assertIn(str(self.chemin), texte)
        self.assertIn("Contents: Read and write", texte)


class TestDernierId(unittest.TestCase):
    def test_absent_puis_ecrit(self):
        with tempfile.TemporaryDirectory() as dossier:
            fichier = Path(dossier) / ".pont-termux-id"
            self.assertEqual(pont.lire_dernier_id(fichier), "")
            pont.ecrire_dernier_id("id-1", fichier)
            self.assertEqual(pont.lire_dernier_id(fichier), "id-1")
            pont.ecrire_dernier_id("id-2", fichier)
            self.assertEqual(pont.lire_dernier_id(fichier), "id-2")
            self.assertEqual(fichier.stat().st_mode & 0o777, 0o600)


class TestDepotLocal(unittest.TestCase):
    def test_lire_et_ecrire(self):
        with tempfile.TemporaryDirectory() as dossier:
            depot = pont.DepotLocal(dossier)
            self.assertEqual(depot.lire("pont/commande.json"), (None, None))
            depot.ecrire("pont/resultat.json", {"id": "a", "code": 0}, "msg")
            self.assertEqual(depot.lire("pont/resultat.json"), ({"id": "a", "code": 0}, None))
            self.assertEqual(depot.ecritures, [("pont/resultat.json", "msg")])

    def test_json_invalide(self):
        with tempfile.TemporaryDirectory() as dossier:
            (Path(dossier) / "pont").mkdir()
            (Path(dossier) / "pont" / "commande.json").write_text("{pas du json", encoding="utf-8")
            with self.assertRaises(pont.ErreurPont):
                pont.DepotLocal(dossier).lire("pont/commande.json")


class FausseReponse:
    def __init__(self, corps):
        self.corps = corps.encode("utf-8")

    def read(self):
        return self.corps

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class TestDepotGitHub(unittest.TestCase):
    def test_lire_entetes_et_url(self):
        depot = pont.DepotGitHub("secret-xyz", "owner/depot", "main")
        vus = []

        def faux_urlopen(requete, timeout=30):
            vus.append(requete)
            return FausseReponse(json.dumps({"content": "e30=", "sha": "abc123"}))

        with mock.patch.object(pont.urllib.request, "urlopen", faux_urlopen):
            donnees, sha = depot.lire("pont/commande.json")
        self.assertEqual(donnees, {})
        self.assertEqual(sha, "abc123")
        requete = vus[0]
        self.assertEqual(
            requete.full_url,
            "https://api.github.com/repos/owner/depot/contents/pont/commande.json?ref=main",
        )
        self.assertEqual(requete.get_header("Authorization"), "Bearer secret-xyz")
        self.assertEqual(requete.get_method(), "GET")

    def test_fichier_absent_404(self):
        depot = pont.DepotGitHub("secret-xyz")

        def faux_urlopen(requete, timeout=30):
            raise urllib.error.HTTPError(requete.full_url, 404, "Not Found", {}, None)

        with mock.patch.object(pont.urllib.request, "urlopen", faux_urlopen):
            self.assertEqual(depot.lire("pont/commande.json"), (None, None))

    def test_jeton_refuse_401_sans_fuite(self):
        depot = pont.DepotGitHub("secret-xyz")

        def faux_urlopen(requete, timeout=30):
            raise urllib.error.HTTPError(requete.full_url, 401, "Unauthorized", {}, None)

        with mock.patch.object(pont.urllib.request, "urlopen", faux_urlopen):
            with self.assertRaises(pont.ErreurPont) as ctx:
                depot.lire("pont/commande.json")
        self.assertEqual(ctx.exception.code, 401)
        self.assertIn("401", str(ctx.exception))
        self.assertNotIn("secret-xyz", str(ctx.exception))

    def test_panne_reseau(self):
        depot = pont.DepotGitHub("secret-xyz")

        def faux_urlopen(requete, timeout=30):
            raise urllib.error.URLError("DNS")

        with mock.patch.object(pont.urllib.request, "urlopen", faux_urlopen):
            with self.assertRaises(pont.ErreurPont) as ctx:
                depot.lire("pont/commande.json")
        self.assertIn("Pas de connexion", str(ctx.exception))

    def test_ecrire_base64_et_branche(self):
        depot = pont.DepotGitHub("secret-xyz", "owner/depot", "main")
        vus = []

        def faux_urlopen(requete, timeout=30):
            vus.append(requete)
            if requete.get_method() == "GET":
                raise urllib.error.HTTPError(requete.full_url, 404, "Not Found", {}, None)
            return FausseReponse(json.dumps({"content": {"sha": "nouveau"}}))

        with mock.patch.object(pont.urllib.request, "urlopen", faux_urlopen):
            depot.ecrire("pont/resultat.json", {"id": "a", "code": 0}, "pont: test")
        self.assertEqual(len(vus), 2)
        put = vus[1]
        self.assertEqual(put.get_method(), "PUT")
        corps = json.loads(put.data.decode("utf-8"))
        self.assertEqual(corps["branch"], "main")
        self.assertEqual(corps["message"], "pont: test")
        self.assertNotIn("sha", corps)
        self.assertEqual(
            json.loads(base64.b64decode(corps["content"]).decode("utf-8")),
            {"id": "a", "code": 0},
        )


class FauxGitHub(pont.DepotGitHub):
    """Faux dépôt GitHub en mémoire : GET/PUT sur des fichiers JSON."""

    def __init__(self, conflits=0):
        super().__init__("jeton-de-test")
        self.fichiers = {}
        self.appels = []
        self.conflits = conflits

    def _requete(self, methode, chemin, corps=None):
        self.appels.append((methode, chemin, corps))
        if methode == "GET":
            if chemin not in self.fichiers:
                return None
            contenu, sha = self.fichiers[chemin]
            return {"content": base64.b64encode(contenu).decode("ascii"), "sha": sha}
        if self.conflits > 0:
            self.conflits -= 1
            raise pont.ErreurPont("conflit", code=409)
        contenu = base64.b64decode(corps["content"])
        actuel = self.fichiers.get(chemin)
        if actuel and corps.get("sha") != actuel[1]:
            raise pont.ErreurPont("conflit", code=409)
        sha = "sha" + str(len(self.fichiers) + 1 + len(self.appels))
        self.fichiers[chemin] = (contenu, sha)
        return {"content": {"sha": sha}}


class TestTraiterUneCommande(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.racine = Path(self.dossier.name)
        self.depot = pont.DepotLocal(self.racine / "depot")
        self.fichier_id = self.racine / ".pont-termux-id"

    def tearDown(self):
        self.dossier.cleanup()

    def poser_commande(self, identifiant, commande):
        ecrire_json(self.racine / "depot" / "pont" / "commande.json", {"id": identifiant, "commande": commande, "cree": pont.maintenant()})

    def resultat(self):
        donnees, _ = self.depot.lire("pont/resultat.json")
        return donnees

    def test_commande_executee_et_resultat_ecrit(self):
        self.poser_commande("id-1", "echo bonjour; echo oups >&2")
        journal = []
        resultat = pont.traiter_une_commande(self.depot, fichier_id=self.fichier_id, journal=journal.append)
        self.assertEqual(resultat["id"], "id-1")
        self.assertEqual(resultat["code"], 0)
        self.assertIn("bonjour", resultat["sortie"])
        self.assertIn("oups", resultat["sortie"])
        self.assertRegex(resultat["fini"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        self.assertEqual(self.resultat(), resultat)
        self.assertEqual(pont.lire_dernier_id(self.fichier_id), "id-1")
        self.assertIn("pont: résultat de la commande id-1", self.depot.ecritures[-1][1])

    def test_meme_id_jamais_execute_deux_fois(self):
        appels = []

        def executeur(commande, delai):
            appels.append(commande)
            return 0, "fait"

        self.poser_commande("id-1", "echo premier")
        premier = pont.traiter_une_commande(self.depot, fichier_id=self.fichier_id, executeur=executeur, journal=lambda _t: None)
        self.assertIsNotNone(premier)
        deuxieme = pont.traiter_une_commande(self.depot, fichier_id=self.fichier_id, executeur=executeur, journal=lambda _t: None)
        self.assertIsNone(deuxieme)
        self.assertEqual(appels, ["echo premier"])

    def test_id_deja_present_dans_resultat_jamais_relance(self):
        appels = []

        def executeur(commande, delai):
            appels.append(commande)
            return 0, "fait"

        self.depot.ecrire("pont/resultat.json", {"id": "id-1", "code": 0, "sortie": "déjà", "fini": "2026-01-01T00:00:00Z"}, "m")
        self.poser_commande("id-1", "echo encore")
        resultat = pont.traiter_une_commande(self.depot, fichier_id=self.fichier_id, executeur=executeur, journal=lambda _t: None)
        self.assertIsNone(resultat)
        self.assertEqual(appels, [])
        self.assertEqual(pont.lire_dernier_id(self.fichier_id), "id-1")

    def test_code_retour_non_nul(self):
        self.poser_commande("id-2", "echo erreur >&2; exit 3")
        resultat = pont.traiter_une_commande(self.depot, fichier_id=self.fichier_id, journal=lambda _t: None)
        self.assertEqual(resultat["code"], 3)
        self.assertIn("erreur", resultat["sortie"])

    def test_delai_depasse(self):
        self.poser_commande("id-3", "sleep 5")
        resultat = pont.traiter_une_commande(self.depot, fichier_id=self.fichier_id, delai=1, journal=lambda _t: None)
        self.assertEqual(resultat["code"], 124)
        self.assertIn("délai de 1 s dépassé", resultat["sortie"])

    def test_sortie_tronquee(self):
        self.poser_commande("id-4", "head -c 6000 /dev/zero | tr '\\0' 'a'")
        resultat = pont.traiter_une_commande(self.depot, fichier_id=self.fichier_id, max_sortie=150, journal=lambda _t: None)
        self.assertLessEqual(len(resultat["sortie"]), 150)
        self.assertIn("coupé", resultat["sortie"])

    def test_id_vide_ou_commande_vide_ignore(self):
        for donnees in ({"id": "", "commande": "", "cree": ""}, {"id": "x", "commande": "   ", "cree": ""}, {"commande": "echo hi"}):
            ecrire_json(self.racine / "depot" / "pont" / "commande.json", donnees)
            self.assertIsNone(pont.traiter_une_commande(self.depot, fichier_id=self.fichier_id, journal=lambda _t: None))
        self.assertEqual(pont.lire_dernier_id(self.fichier_id), "")

    def test_fichier_commande_absent(self):
        self.assertIsNone(pont.traiter_une_commande(self.depot, fichier_id=self.fichier_id, journal=lambda _t: None))

    def test_echec_envoi_du_resultat_ne_relance_pas(self):
        appels = []

        def executeur(commande, delai):
            appels.append(commande)
            return 0, "ok"

        class DepotCasse(pont.DepotLocal):
            def ecrire(self, chemin, donnees, message):
                raise pont.ErreurPont("plus de réseau")

        depot_casse = DepotCasse(self.racine / "depot")
        self.poser_commande("id-5", "echo une seule fois")
        with self.assertRaises(pont.ErreurPont):
            pont.traiter_une_commande(depot_casse, fichier_id=self.fichier_id, executeur=executeur, journal=lambda _t: None)
        self.assertEqual(pont.lire_dernier_id(self.fichier_id), "id-5")
        self.assertIsNone(pont.traiter_une_commande(depot_casse, fichier_id=self.fichier_id, executeur=executeur, journal=lambda _t: None))
        self.assertEqual(appels, ["echo une seule fois"])

    def test_depot_github_simule(self):
        faux = FauxGitHub()
        faux.fichiers["pont/commande.json"] = (
            json.dumps({"id": "gh-1", "commande": "echo github", "cree": pont.maintenant()}).encode("utf-8"),
            "sha0",
        )
        resultat = pont.traiter_une_commande(faux, fichier_id=self.fichier_id, journal=lambda _t: None)
        self.assertEqual(resultat["id"], "gh-1")
        self.assertIn("github", resultat["sortie"])
        # Le résultat est bien dans le faux dépôt GitHub.
        donnees, sha = faux.lire("pont/resultat.json")
        self.assertEqual(donnees["id"], "gh-1")
        self.assertTrue(sha)
        # Deuxième passage : rien de nouveau, aucun nouvel envoi du résultat.
        avant = [a for a in faux.appels if a[0] == "PUT"]
        self.assertIsNone(pont.traiter_une_commande(faux, fichier_id=self.fichier_id, journal=lambda _t: None))
        apres = [a for a in faux.appels if a[0] == "PUT"]
        self.assertEqual(len(avant), 1)
        self.assertEqual(len(apres), 1)

    def test_depot_github_reessai_apres_conflit(self):
        faux = FauxGitHub(conflits=1)
        faux.fichiers["pont/commande.json"] = (
            json.dumps({"id": "gh-2", "commande": "echo ok", "cree": pont.maintenant()}).encode("utf-8"),
            "sha0",
        )
        with mock.patch.object(pont.time, "sleep", lambda _s: None):
            resultat = pont.traiter_une_commande(faux, fichier_id=self.fichier_id, journal=lambda _t: None)
        self.assertEqual(resultat["id"], "gh-2")
        donnees, _ = faux.lire("pont/resultat.json")
        self.assertEqual(donnees["id"], "gh-2")


class TestLigneDeCommande(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        self.racine = Path(self.dossier.name)
        self.env = dict(os.environ)
        self.env["HOME"] = str(self.racine)
        for cle in ("GITHUB_TOKEN", "GH_TOKEN", "TERMUX_CONTROLE_JETON_GITHUB"):
            self.env.pop(cle, None)

    def tearDown(self):
        self.dossier.cleanup()

    def lancer(self, *args):
        return subprocess.run(
            [sys.executable, str(RACINE / "pont.py"), *args],
            cwd=str(RACINE),
            env=self.env,
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_simulation_une_fois_puis_idempotence(self):
        depot_simule = self.racine
        compteur = self.racine / "compteur.txt"
        ecrire_json(self.racine / "pont" / "commande.json", {"id": "cli-1", "commande": f"echo passage >> {compteur}; echo bonjour", "cree": pont.maintenant()})

        premier = self.lancer("--simulation", "--une-fois", "--dossier", str(depot_simule))
        self.assertEqual(premier.returncode, 0, premier.stderr)
        self.assertIn("Commande reçue (cli-1)", premier.stdout)
        resultat = json.loads((self.racine / "pont" / "resultat.json").read_text(encoding="utf-8"))
        self.assertEqual(resultat["id"], "cli-1")
        self.assertEqual(resultat["code"], 0)
        self.assertIn("bonjour", resultat["sortie"])
        self.assertEqual((self.racine / ".pont-termux-id").read_text(encoding="utf-8").strip(), "cli-1")
        self.assertEqual(len(compteur.read_text(encoding="utf-8").splitlines()), 1)

        deuxieme = self.lancer("--simulation", "--une-fois", "--dossier", str(depot_simule))
        self.assertEqual(deuxieme.returncode, 0, deuxieme.stderr)
        self.assertIn("Aucune nouvelle commande", deuxieme.stdout)
        self.assertEqual(len(compteur.read_text(encoding="utf-8").splitlines()), 1)

    def test_sans_jeton_message_clair(self):
        resultat = self.lancer("--une-fois")
        self.assertEqual(resultat.returncode, 1)
        self.assertIn("Jeton GitHub introuvable", resultat.stderr)
        self.assertIn(".termux-controle-github", resultat.stderr)

    def test_version(self):
        resultat = self.lancer("--version")
        self.assertEqual(resultat.returncode, 0)
        self.assertIn("Pont Termux Contrôle", resultat.stdout)


if __name__ == "__main__":
    unittest.main()
