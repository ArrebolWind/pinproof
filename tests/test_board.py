"""Validate the read-only PCB comparison on generated lamp records only."""

from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from examples.board_demo import build
from pinproof.__main__ import main
from pinproof.board import check_board
from pinproof.desktop_core import review_board
from pinproof.model import FormatError


class CheckBoard(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.samples = self.root / "examples"
        build(self.samples)
        self.good = self.samples / "synced/lamp.eprj3"
        self.board = self.good.parent / "pcb/lamp.epcb2"

    def read(self, case):
        return self.samples / case / "lamp.eprj3"

    def invoke(self, *args):
        with redirect_stdout(StringIO()) as stdout, redirect_stderr(StringIO()) as stderr:
            code = main(["board", *map(str, args)])
        return code, stdout.getvalue(), stderr.getvalue()

    def change(self, src, dst):
        text = self.board.read_text("utf-8")
        self.assertIn(src, text)
        self.board.write_text(text.replace(src, dst, 1), "utf-8")

    def test_pad_count_and_pin_count_differ(self):
        data = check_board(self.good)
        self.assertEqual((data["physical_pads"], data["pcb_logical_pins"]), (11, 10))
        self.assertEqual((data["matched_groups"], data["schematic_groups"]), (4, 4))
        self.assertEqual(data["scope"], "page-local")
        self.assertFalse(data["copper_checked"] or data["cross_page_checked"])
        self.assertEqual(data["issues"], [])
        self.assertEqual(self.invoke(self.good)[0], 0)

    def test_mismatches_and_associated_members(self):
        for case, kind, affected, direct in (("stale", "name", 3, 3),
                                             ("swap", "rewire", 6, 2),
                                             ("detached", "split", 3, 1)):
            with self.subTest(case=case):
                src = self.read(case)
                page = self.root / (case + ".html")
                doc = page.with_suffix(".json")
                code, text, err = self.invoke(src, "--html", page, "--json", doc)
                self.assertEqual((code, err), (1, ""))
                result = review_board(src)
                self.assertEqual(result.html, page.read_text("utf8"))
                self.assertEqual(result.data, json.loads(doc.read_bytes()))
                item, = result.data["issues"]
                self.assertEqual((item["kind"], len(item["pins"])), (kind, affected))
                self.assertEqual(result.data["names"]["different"], direct)
                self.assertIn("未检查跨页", result.html)
                self.assertNotIn(str(self.root), result.html + doc.read_text("utf8"))
                self.assertNotIn("<script", result.html)
                self.assertTrue("LED_A" in result.html if case == "stale" else "OUT" in text)

    def test_pcb_merge_groups(self):
        body = self.board.read_text("utf8")
        self.board.write_text(body.replace('"padNet":"OUT"', '"padNet":"LED_IN"'), "utf8")
        issue, = check_board(self.good)["issues"]
        self.assertEqual((issue["kind"], issue["schematic_groups"], issue["pcb_groups"]),
                         ("merge", 2, 1))

    def test_special_characters_are_text(self):
        self.change('"padNet":"OUT"', '"padNet":"</style><script>Bad</script>"')
        result = review_board(self.good)
        self.assertIn("&lt;script&gt;", result.html)
        self.assertNotIn("<script>", result.html)

    def test_ambiguous_board_in_manifest(self):
        data = json.loads(self.good.read_bytes())
        data["profile"]["boards"]["board"]["uuid"] = "other"
        self.good.write_text(json.dumps(data), "utf-8")
        with self.assertRaises(FormatError):
            check_board(self.good)

    def test_invalid_sheet_id(self):
        sheet = self.good.parent / "sch/Status/P1.esch2"
        sheet.write_text(sheet.read_text("utf8").replace('"uuid":"page"', '"uuid":"other"'), "utf8")
        with self.assertRaises(FormatError):
            check_board(self.good)

    def test_multiple_assignments_on_same_logical_pin(self):
        self.change('"padNet":"GND"', '"padNet":"ALIAS"')
        with self.assertRaisesRegex(FormatError, "同一逻辑脚"):
            check_board(self.good)

    def test_no_guessing_on_invalid_board(self):
        page = self.root / "reject.html"
        for content in ("", "broken", "[]||{}|", "{}||{}|", '{"type":"DELETE_DOC"}||{}|'):
            with self.subTest(content=content):
                self.board.write_text(content, "utf8")
                self.assertEqual(self.invoke(self.good, "--html", page)[0], 2)
                self.assertFalse(page.exists())

    def test_refuse_unsupported_swap_and_tombstone(self):
        text = self.board.read_text("utf8")
        self.change('"pinSwap":false', '"pinSwap":true')
        self.assertEqual(self.invoke(self.good)[0], 2)
        self.board.write_text(text, "utf8")
        self.change('{"padNet":"OUT"}|', '|')
        self.assertEqual(self.invoke(self.good)[0], 2)

    def test_does_not_accept_folder_or_sheet(self):
        for selection in (self.good.parent, self.good.parent / "sch/Status/P1.esch2"):
            self.assertEqual(self.invoke(selection)[0], 2)

    def test_refuse_changed_input(self):
        with patch("pinproof.board.fingerprint", side_effect=["first", "second"]):
            with self.assertRaisesRegex(FormatError, "已变化"):
                check_board(self.good)

    def test_no_output_in_project_or_overwrite(self):
        json_file = self.root / "result.json"
        json_file.write_bytes(b"existing")
        page = self.root / "result.html"
        self.assertEqual(self.invoke(self.good, "--html", page, "--json", json_file)[0], 2)
        self.assertFalse(page.exists())
        self.assertEqual(json_file.read_bytes(), b"existing")
        bad_path = self.good.parent / "sch/test.html"
        self.assertEqual(self.invoke(self.good, "--html", bad_path)[0], 2)
        self.assertFalse(bad_path.exists())

    def test_inputs_do_not_change(self):
        def snapshot():
            return {p: p.read_bytes() for p in self.samples.rglob("*") if p.is_file()}
        start = snapshot()
        for manifest in self.samples.rglob("*.eprj3"):
            self.assertIn(self.invoke(manifest)[0], (0, 1))
        self.assertEqual(start, snapshot())
