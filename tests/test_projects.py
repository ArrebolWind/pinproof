import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from examples.generate import build
from pinproof.audit import audit
from pinproof.connect import connect
from pinproof.model import FormatError
from pinproof.reader import load_project


class Projects(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "cases"
        build(self.root)
        self.baseline = self.read("base")

    def read(self, case):
        return connect(load_project(self.root / case / "lamp.eprj3"))

    def test_fixtures(self):
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual((len(self.baseline.pins), len(self.baseline.nets)), (10, 4))
        for case, expected in [
            ("base", []), ("reverse", ["polarity"]), ("open", ["open"]),
            ("merge", ["merge"]), ("repair", []), ("mixed", ["polarity", "open"]),
            ("rename", ["renamed"]),
        ]:
            with self.subTest(case=case):
                self.assertEqual([f.code for f in audit(self.baseline, self.read(case))], expected)
        with self.assertRaisesRegex(FormatError, "BUS"):
            self.read("unsupported")
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_manifest_mismatch(self):
        path = self.root / "base" / "lamp.eprj3"
        manifest = json.loads(path.read_text(encoding="utf8"))
        pages = manifest["profile"]["sheets"]
        pages["other"] = pages.pop("page")
        path.write_text(json.dumps(manifest), encoding="utf8")
        with self.assertRaisesRegex(FormatError, "uuid"):
            self.read("base")

    def test_unsafe_path(self):
        path = self.root / "base" / "lamp.eprj3"
        raw = path.read_text(encoding="utf8")
        for title in ("..", "../project", "x/y", "q:"):
            path.write_text(raw.replace("Status", title), encoding="utf8")
            with self.assertRaisesRegex(FormatError, "路径"):
                self.read("base")

    def test_disconnected_file(self):
        path = self.root / "base" / "sch" / "Status" / "P1.esch2"
        single = connect(load_project(path))
        self.assertEqual(single.nets, self.baseline.nets)
        with self.assertRaises(FormatError):
            load_project(path, "Status")

    def test_cross_page_rules(self):
        d = self.root / "base"
        first = d / "sch" / "Status" / "P1.esch2"
        text = first.read_text(encoding="utf8").replace('"page"', '"p2"')
        for ref in ("D1", "J1", "J2", "R1", "TP1", "TP2"):
            text = text.replace(ref, "B_" + ref)
        first.with_name("P2.esch2").write_text(text, encoding="utf8")
        path = d / "lamp.eprj3"
        doc = json.loads(path.read_text(encoding="utf8"))
        doc["profile"]["sheets"]["p2"] = {"title": "P2", "schematic_uuid": "schem"}
        path.write_text(json.dumps(doc), encoding="utf8")
        with self.assertRaises(FormatError):
            self.read("base")
        for mode, count in [(True, 4), (False, 8)]:
            doc["config"] = {"settings": {"UNIVERSAL": {
                "data": {"netLabelCrossPageConnection": mode}}}}
            path.write_text(json.dumps(doc), encoding="utf8")
            actual = self.read("base")
            self.assertEqual((len(actual.pins), len(actual.nets)), (20, count))
