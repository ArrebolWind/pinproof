"""A plan must remain bound to the source design, never to its layout or path."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from examples.generate import build
from pinproof.__main__ import main
from pinproof.connect import connect
from pinproof.intent import baseline_id
from pinproof.model import FormatError, Net
from pinproof.planner import build_plan, planner_html
from pinproof.reader import load_project


class PlannerTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        build(self.root / "fixtures")
        self.base = self.source("base")
        self.nl = connect(load_project(self.base))
        self.plan = self.root / "plan.json"

    def source(self, name):
        return self.root / "fixtures" / name / "lamp.eprj3"

    def cli(self, expected, *args):
        messages = StringIO()
        with redirect_stderr(messages), redirect_stdout(messages):
            result = main([str(arg) for arg in args])
        self.assertEqual(result, expected, messages.getvalue())
        return messages.getvalue()

    def test_rename_expands_to_all_old_pins(self):
        self.cli(0, "plan", self.base, "--rename", "LED_A", "LED_IN", "--json", self.plan)
        plan = json.loads(self.plan.read_text(encoding="utf-8"))
        self.assertEqual(plan["baseline"], baseline_id(self.nl))
        self.assertEqual(plan["changes"], [
            {"pin": key, "field": "net", "from": "LED_A", "to": "LED_IN"}
            for key in ("D1.1", "R1.2", "TP1.1")])
        self.cli(0, "compare", self.base, self.source("rename"), "--intent", self.plan)
        self.cli(1, "compare", self.base, self.base, "--intent", self.plan)

    def test_frozen_baseline_survives_change_in_save_history(self):
        self.cli(0, "plan", self.base, "--json", self.plan)
        self.cli(0, "compare", self.source("repair"), self.base, "--intent", self.plan)
        self.cli(1, "compare", self.base, self.source("reverse"), "--intent", self.plan)

    def test_stale_even_if_selected_pin_still_has_expected_value(self):
        # Changing R1 does not change LED_A. The author still needs to rebase.
        self.cli(0, "plan", self.base, "--rename", "LED_A", "LED_IN", "--json", self.plan)
        page = self.base.parent / "sch" / "Status" / "P1.esch2"
        page.write_text(page.read_text(encoding="utf-8").replace('"1k"', '"10k"'), encoding="utf-8")
        report = self.root / "fail.html"
        message = self.cli(2, "compare", self.base, self.source("rename"), "--intent",
                           self.plan, "--html", report)
        self.assertIn("清单与基准不一致", message)
        self.assertFalse(report.exists())

    def test_lock_preserves_unnamed_partitions_but_ignores_layout(self):
        anon = replace(self.nl, nets=tuple(Net("", n.pins) for n in self.nl.nets))
        separated = replace(anon, nets=tuple(Net("", (k,)) for k in self.nl.pins))
        shifted = {key: replace(p, at=replace(p.at, x=p.at.x + 42)) for key, p in anon.pins.items()}
        self.assertNotEqual(baseline_id(anon), baseline_id(separated))
        self.assertEqual(baseline_id(anon), baseline_id(replace(anon, pins=shifted, nets=anon.nets[::-1])))

    def test_reject_invalid_lock_and_unsafe_rename(self):
        for marker in (None, 0, ["x"], "a" * 63, "0" * 64):
            plan = dict(build_plan(self.nl, []), baseline=marker)
            self.plan.write_text(json.dumps(plan), encoding="utf-8")
            self.cli(2, "compare", self.base, self.base, "--intent", self.plan)
        for changes in [
            [("LED_A", "OUT")], [("LED_A", "LED_A")], [("LED_A", " ")],
            [("ABSENT", "NEW")], [("LED_A", "A"), ("OUT", "A")],
            [("LED_A", "A"), ("LED_A", "B")],
        ]:
            with self.assertRaises(FormatError):
                build_plan(self.nl, changes)
        repeated = replace(self.nl, nets=self.nl.nets + (Net("LED_A", ("R7.1",)),))
        with self.assertRaises(FormatError):
            build_plan(repeated, [("LED_A", "NEW")])

    def test_local_planner_embeds_only_data(self):
        payload = '</script><script>fail("A&B")</script>'
        nl = replace(self.nl, circuit=replace(self.nl.circuit, name=payload))
        document = planner_html(nl, build_plan(nl, [("LED_A", payload)]))
        self.assertNotIn(payload, document)
        self.assertNotIn(str(self.root), document)
        self.assertNotIn("@@PAYLOAD@@", document)
        block = re.search(r'<script[^>]*id="payload"[^>]*>(.*?)</script>', document, re.S)
        data = json.loads(block.group(1))
        self.assertEqual(data["name"], payload)
        self.assertEqual(data["changes"][0]["to"], payload)
        self.assertEqual(len(data["rows"]), 10)
        self.assertEqual(len({p["group"] for p in data["rows"]}), 4)

    def test_preflight_refuses_overwrite(self):
        self.cli(2, "plan", self.base)
        self.plan.write_text("keep", encoding="utf-8")
        page = self.root / "make.html"
        self.cli(2, "plan", self.base, "--json", self.plan, "--html", page)
        self.assertEqual(self.plan.read_text(encoding="utf-8"), "keep")
        self.assertFalse(page.exists())
