# -*- coding: utf-8 -*-
"""Tests de l'adresse fixe du mode public (par exemple Tailscale Funnel)."""

import os
import tempfile
import unittest

import public_termux


class TestUrlFixe(unittest.TestCase):
    def setUp(self):
        self._env = os.environ.pop("TERMUX_CONTROLE_URL_FIXE", None)
        self._home = os.environ.get("HOME")
        self._dossier = tempfile.TemporaryDirectory()
        os.environ["HOME"] = self._dossier.name

    def tearDown(self):
        if self._home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._home
        if self._env is not None:
            os.environ["TERMUX_CONTROLE_URL_FIXE"] = self._env
        else:
            os.environ.pop("TERMUX_CONTROLE_URL_FIXE", None)
        self._dossier.cleanup()

    def test_normaliser_url_fixe(self):
        self.assertEqual(
            public_termux.normaliser_url_fixe("https://mon-phone.tail1234.ts.net/mcp"),
            "https://mon-phone.tail1234.ts.net",
        )
        self.assertEqual(
            public_termux.normaliser_url_fixe("https://mon-phone.tail1234.ts.net/"),
            "https://mon-phone.tail1234.ts.net",
        )
        self.assertIsNone(public_termux.normaliser_url_fixe("http://mon-phone.tail1234.ts.net"))
        self.assertIsNone(public_termux.normaliser_url_fixe("pas une url"))
        self.assertIsNone(public_termux.normaliser_url_fixe(""))

    def test_lire_url_fixe_fichier_et_variable(self):
        self.assertIsNone(public_termux.lire_url_fixe())
        public_termux.chemin_url_fixe().write_text("https://mon-phone.tail1234.ts.net/mcp\n", encoding="utf-8")
        self.assertEqual(public_termux.lire_url_fixe(), "https://mon-phone.tail1234.ts.net")
        os.environ["TERMUX_CONTROLE_URL_FIXE"] = "https://autre.tail9999.ts.net"
        self.assertEqual(public_termux.lire_url_fixe(), "https://autre.tail9999.ts.net")
