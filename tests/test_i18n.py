"""Mehrsprachigkeit: Vollständigkeit der Sprachdateien, Schlüssel im Code, Server und Katalog."""

import glob
import json
import os
import re
import tempfile
import threading
import unittest
import urllib.request

from icb import i18n
from icb.catalog import load_catalog, load_texts, translate, untranslated
from icb.server import make_server

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PH = re.compile(r"\{(\w+)\}")


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return fh.read()


class LanguageFilesTest(unittest.TestCase):
    def setUp(self):
        self.de = i18n.messages("de")

    def test_all_languages_complete(self):
        """Jede Sprache hat dieselben Schlüssel und Platzhalter wie Deutsch."""
        langs = [x["code"] for x in i18n.languages()]
        self.assertEqual(langs[0], "de")
        self.assertIn("en", langs)
        for code in langs[1:]:
            msgs = i18n.messages(code)
            self.assertEqual(sorted(set(self.de) - set(msgs)), [], "%s: fehlende Schlüssel" % code)
            self.assertEqual(sorted(set(msgs) - set(self.de)), [], "%s: unbekannte Schlüssel" % code)
            for k, v in self.de.items():
                if k == "_meta":
                    continue
                self.assertEqual(
                    set(PH.findall(v)), set(PH.findall(msgs[k])), "%s: Platzhalter in %s" % (code, k)
                )

    def test_ui_keys_exist(self):
        js = read("web", "app.js")
        keys = set(re.findall(r'\bt\(\s*"([\w.]+)"', js))
        # t(bedingung ? "a" : "b")
        for a, b in re.findall(r'\bt\([^;]*?\?\s*"([\w.]+)"\s*:\s*"([\w.]+)"', js):
            keys |= {a, b}
        html = read("web", "index.html")
        keys |= set(re.findall(r'data-i18n(?:-[\w-]+)?="([\w.]+)"', html))
        self.assertGreater(len(keys), 100)
        self.assertEqual(sorted(keys - set(self.de)), [])

    def test_server_keys_exist(self):
        keys = set()
        for p in glob.glob(os.path.join(ROOT, "icb", "*.py")):
            with open(p, encoding="utf-8") as fh:
                keys |= set(re.findall(r'\btr\(\s*"([\w.]+)"', fh.read()))
        self.assertGreater(len(keys), 40)
        self.assertEqual(sorted(keys - set(self.de)), [])

    def test_tr_fallback_and_placeholders(self):
        i18n.set_lang("en-US")
        try:
            self.assertEqual(i18n.get_lang(), "en")
            self.assertEqual(i18n.tr("srv.saved", path="/x"), "Saved: /x")
            self.assertEqual(i18n.tr("gibt.es.nicht"), "gibt.es.nicht")
            # {tag:KEY} ist kein Platzhalter
            self.assertEqual(i18n.fmt("{tag:team}/{name}", name="a"), "{tag:team}/a")
        finally:
            i18n.set_lang(None)
        self.assertEqual(i18n.get_lang(), "de")
        i18n.set_lang("xx")
        self.assertEqual(i18n.get_lang(), "de")


class CatalogTranslationTest(unittest.TestCase):
    def test_english_complete(self):
        self.assertEqual(untranslated("en"), [])

    def test_translate_keeps_original(self):
        plugins, cats, _ = load_catalog()
        texts = load_texts("en")
        p2, c2 = translate(plugins, cats, texts)
        host = next(p for p in p2 if p["key"] == "com.instana.plugin.host")
        orig = next(p for p in plugins if p["key"] == "com.instana.plugin.host")
        tags = next(f for f in host["fields"] if f["k"] == "tags")
        self.assertNotEqual(tags["d"], next(f for f in orig["fields"] if f["k"] == "tags")["d"])
        self.assertEqual(len(c2), len(cats))
        self.assertEqual({p["cat"] for p in p2} - set(c2), set())


class ServerLanguageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo_dir = tempfile.TemporaryDirectory()
        cls.httpd = make_server(port=0, repo=cls.repo_dir.name)
        cls.base = "http://127.0.0.1:%d" % cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.repo_dir.cleanup()

    def get(self, path, lang=None):
        req = urllib.request.Request(self.base + path, headers={"X-ICB-Lang": lang} if lang else {})
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())

    def post(self, path, body, lang):
        req = urllib.request.Request(
            self.base + path,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "X-ICB-Lang": lang},
        )
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())

    def test_languages_and_files(self):
        info = self.get("/api/info")
        self.assertEqual([x["code"] for x in info["languages"]][:1], ["de"])
        self.assertEqual(self.get("/i18n/en.json")["_meta"]["name"], "English")
        with self.assertRaises(urllib.error.HTTPError):
            self.get("/i18n/..%2Fapp.json")

    def test_messages_follow_language(self):
        y = "com.instana.plugin.host:\n  tags: [a]\n"
        self.assertTrue(self.post("/api/validate", {"yaml": y}, "en")["message"].startswith("YAML is valid"))
        self.assertTrue(
            self.post("/api/validate", {"yaml": y}, "de")["message"].startswith("YAML ist gültig")
        )
        self.assertEqual(self.post("/api/merge", {"paths": []}, "en")["message"], "No files selected.")

    def test_catalog_in_english(self):
        de = self.get("/api/catalog")
        en = self.get("/api/catalog", "en")
        self.assertEqual(en["lang"], "en")
        self.assertEqual(len(de["plugins"]), len(en["plugins"]))
        self.assertNotEqual(de["categories"], en["categories"])
        # Deutsch bleibt unverändert (Übersetzung arbeitet auf einer Kopie)
        self.assertEqual(self.get("/api/catalog")["categories"], de["categories"])


if __name__ == "__main__":
    unittest.main()
