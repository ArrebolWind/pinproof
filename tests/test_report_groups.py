"""Grouped review items are a presentation of the original intent rows."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree

from examples.generate import build
from examples.intent_replay import PLAN, variant
from pinproof.__main__ import main
from pinproof.model import Circuit, Net, Netlist, Pin, Point
from pinproof.render import html_report, unexpected_groups


def change(key, field="value", before="1k", after="10k"):
    return {"pin": key, "field": field, "from": before, "to": after}


def netlist(*pairs):
    pins = [Pin(ref, number, "", "", Point("page", 0, 0)) for ref, number in pairs]
    return Netlist(Circuit("test", (), False), {p.key: p for p in pins},
                   tuple(Net("", (p.key,)) for p in pins))


def section(page, name):
    fragment = re.search(f'<section class="changes {name}".*?</section>', page, re.S)
    return ElementTree.fromstring(fragment[0])


class ReportGroups(unittest.TestCase):
    def test_led_replay_preserves_cli_json_and_every_detail(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        inputs = root / "inputs"
        build(inputs)
        variant(inputs, "rename", "extra", {"R1:Value": {"value": "10k"}, "out-1": {"startY": 32}})
        plan = Path(__file__).resolve().parents[1] / "examples" / PLAN
        args = ["compare", inputs / "base/lamp.eprj3", inputs / "extra/lamp.eprj3", "--intent", plan]
        html = root / "extra.html"
        results = []
        for name, flags in (("plain", []), ("with-page", ["--html", html])):
            report = root / (name + ".json")
            output = StringIO()
            with redirect_stdout(output):
                code = main(list(map(str, [*args, "--json", report, *flags])))
            self.assertEqual(code, 1)
            results.append((output.getvalue(), report.read_bytes()))
        self.assertEqual(results[0], results[1])
        self.assertIn("计划外 3 项", results[0][0])
        self.assertEqual(json.loads(results[0][1])["intent"]["unexpected"], [
            change("R1.1"), change("R1.2"), change("TP2.1", "net", "OUT", "")])
        page = html.read_text(encoding="utf-8")
        self.assertIn("3 条记录 · 2 项待复核", page)
        summary = section(page, "review-groups")
        self.assertIn("3 条记录涉及 2 个复核项", "".join(summary.itertext()))
        first, second = summary.findall("ul/li")
        self.assertEqual(first.findtext(".//code"), "R1")
        self.assertIn("同一次改值涉及 2 个引脚", first.findtext(".//small"))
        self.assertIn("R1.1、R1.2", first.findtext(".//small"))
        self.assertIn("1k→10k", "".join(first.itertext()))
        self.assertEqual(second.findtext(".//code"), "TP2.1")
        self.assertIn("OUT→无名网", "".join(second.itertext()))
        detail = section(page, "unexpected")
        self.assertEqual([el.text for el in detail.findall(".//code")], ["R1.1", "R1.2", "TP2.1"])
        self.assertEqual(len(section(page, "expected").findall(".//tbody/tr")), 3)

    def test_exact_designator_field_and_transition_only(self):
        nl = netlist(("U.1", "A.1"), ("U.1", "B.2"), ("U.1", "3"), ("U.1", "4"), ("U", "1.5"))
        a, b, c, d, other = nl.pins
        items = [change(a), change(a, "part"), change(other), change(c, before="1K"),
                 change(d, after="10K"), change(b), change(b, "part")]
        groups = unexpected_groups(items, nl, nl)
        self.assertEqual(groups, [[items[0], items[5]], [items[1], items[6]],
                                  [items[2]], [items[3]], [items[4]]])

    def test_no_combining_pin_changes_or_duplicate_records(self):
        nl = netlist(("J1", "1"), ("J1", "2"))
        for field in ("net", "role", "presence", "topology", "peers", "unknown"):
            with self.subTest(field=field):
                items = [change(key, field) for key in nl.pins]
                self.assertEqual(unexpected_groups(items, nl, nl), [[item] for item in items])
        row = change("J1.1")
        self.assertEqual(unexpected_groups([row, row], nl, nl), [[row], [row]])

    def test_no_summary_without_a_multi_pin_unexpected_change(self):
        nl = netlist(("R1", "1"), ("R1", "2"))
        items = [change(key) for key in nl.pins]
        for intent in (None, dict(expected=items, missing=[], unexpected=[]),
                       dict(expected=[], missing=items, unexpected=[]),
                       dict(expected=items[:1], missing=[], unexpected=items[1:])):
            page = html_report(nl, nl, [], intent=intent)
            self.assertNotIn("意外改动摘要", page)

    def test_many_pins_have_a_short_preview_and_complete_details(self):
        nl = netlist(*[("U1", str(n)) for n in range(1, 65)])
        target = "C" * 512
        items = [change(key, "part", "", target) for key in nl.pins]
        page = html_report(nl, nl, [], intent=dict(expected=[], missing=[], unexpected=items))
        summary = section(page, "review-groups")
        self.assertIn("64 条记录涉及 1 个复核项", "".join(summary.itertext()))
        preview = summary.findtext(".//small")
        self.assertIn("涉及 64 个引脚", preview)
        self.assertIn("U1.4 等", preview)
        self.assertNotIn("U1.5", preview)
        detail = section(page, "unexpected")
        self.assertEqual([el.text for el in detail.findall(".//code")], list(nl.pins))
        self.assertEqual(detail.findall(".//td")[-1].text, target)

    def test_escape_component_pin_and_values_and_keep_missing_separate(self):
        ref, payload = 'X<test>&"', '<script>bad("&")</script>'
        nl = netlist((ref, "1"), (ref, "<pin>"))
        changes = [change(key, "part", payload, "") for key in nl.pins]
        intent = dict(expected=[], missing=changes, unexpected=changes)
        page = html_report(nl, nl, [], intent=intent)
        self.assertIn("4 条记录 · 3 项待复核", page)
        self.assertEqual(len(section(page, "missing").findall(".//tbody/tr")), 2)
        summary = section(page, "review-groups")
        self.assertEqual(len(summary.findall("ul/li")), 1)
        self.assertEqual(summary.findtext(".//code"), ref)
        text = "".join(summary.itertext())
        for expected in (ref + ".<pin>", payload, "料号", "空值"):
            self.assertIn(expected, text)
        for tag in ("<script>", "<test>", "<pin>"):
            self.assertNotIn(tag, page)
