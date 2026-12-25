from contextlib import redirect_stderr, redirect_stdout
from html.parser import HTMLParser
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree
import re

from examples.generate import build
from pinproof.__main__ import main


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)


class CLITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        build(cls.root / "data")

    def cmd(self, *args):
        text, error = StringIO(), StringIO()
        with redirect_stdout(text), redirect_stderr(error):
            code = main([str(a) for a in args])
        return code, text.getvalue(), error.getvalue()

    def source(self, name):
        return self.root / "data" / name / "lamp.eprj3"

    def test_standalone_and_status(self):
        for case, code in [("base", 0), ("reverse", 1), ("open", 1), ("mixed", 1),
                           ("repair", 0), ("rename", 0), ("merge", 1), ("unsupported", 2)]:
            with self.subTest(case=case):
                result = self.root / (case + ".json")
                report = self.root / (case + ".html")
                actual, out, err = self.cmd("compare", self.source("base"), self.source(case),
                                            "--json", result, "--html", report)
                self.assertEqual(actual, code)
                if code == 2:
                    self.assertIn("BUS", err)
                    self.assertFalse(report.exists() or result.exists())
                    continue
                self.assertIn("REVIEW" if code else "PASS", out)
                data = json.loads(result.read_text(encoding="utf-8"))
                self.assertEqual(data["status"], "review" if code else "pass")
                page = report.read_text(encoding="utf-8")
                self.assertNotIn(str(self.root), page)
                self.assertIn("Content-Security-Policy", page)
                self.assertIn("逐脚记录", page)
                diagrams = re.findall("<svg xmlns=.*?</svg>", page)
                self.assertEqual(len(diagrams), 2)
                for plot in diagrams:
                    ElementTree.fromstring(plot)

    def test_no_overwrite(self):
        target = self.root / "existing.json"
        target.write_text("preserve me")
        missing = self.root / "other.html"
        code, _, _ = self.cmd("compare", self.source("base"), self.source("reverse"),
                               "--html", missing, "--json", target)
        self.assertEqual(code, 2)
        self.assertFalse(missing.exists())
        self.assertEqual(target.read_text(), "preserve me")
        self.assertEqual(self.cmd("inspect", self.source("base"), "--json",
                                  self.root / "other.eprj3")[0], 2)

    def test_escaped_display_names(self):
        path = self.source("rename")
        original = path.read_bytes()
        self.addCleanup(path.write_bytes, original)
        manifest = json.loads(original.decode("utf-8"))
        manifest["name"] = "X <br> & Y"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        report = self.root / "escape.html"
        code, _, _ = self.cmd("compare", self.source("base"), path, "--html", report)
        self.assertEqual(code, 0)
        strings = report.read_text(encoding="utf-8")
        parser = Tags()
        parser.feed(strings)
        self.assertNotIn("br", parser.tags)
        self.assertNotIn("script", parser.tags)
        self.assertIn("X &lt;br&gt; &amp; Y", strings)

    def test_names_and_inspect(self):
        code, text, _ = self.cmd("compare", self.source("base"), self.source("rename"),
                                  "--strict-names")
        self.assertEqual(code, 1)
        self.assertIn("LED_IN", text)
        output = self.root / "inspect.json"
        code, _, _ = self.cmd("inspect", self.source("base"), "--json", output)
        self.assertEqual(code, 0)
        data = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(len(data["nets"]), 4)
        self.assertEqual(data["pins"]["D1.1"]["role"], "A")

    def test_independent_reference(self):
        table = Path(__file__).resolve().parents[1] / "examples" / "expected.json"
        self.assertEqual(self.cmd("verify", self.source("base"), table)[0], 0)
        code, text, _ = self.cmd("verify", self.source("reverse"), table)
        self.assertEqual(code, 1)
        self.assertIn("2 处差异", text)
        tmp = self.root / "table.json"
        data = json.loads(table.read_text(encoding="utf-8"))
        data["rows"][0]["lcsc"] = "C123"
        tmp.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.cmd("verify", self.source("base"), tmp)[0], 1)
        data["rows"].append(data["rows"][0])
        tmp.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.cmd("verify", self.source("base"), tmp)[0], 2)
