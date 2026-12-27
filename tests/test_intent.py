"""Exercise the intent CLI with synthetic sheets independent of examples.generate."""

from contextlib import redirect_stderr, redirect_stdout
from html.parser import HTMLParser
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
import unittest

from pinproof.__main__ import main


SCHEMA = "pinproof.intent/v1"


def change(pin, field, old, new):
    return {"pin": pin, "field": field, "from": old, "to": new}


def rename(target="INPUT"):
    return [change(pin, "net", "SIG_A", target) for pin in ("R7.1", "J3.1")]


def sheet(a="SIG_A", b="SIG_B", *, probe=20, part="C101", value="10k",
          role="IN", prefix="", uid="sheet"):
    """R7 and J3 share two parallel wires. TP4 touches the lower one at y=20."""
    records = []

    def emit(kind, eid, **data):
        header = {"type": kind, "id": eid, "ticket": len(records) + 1}
        records.append(json.dumps(header) + "||" + json.dumps(data) + "|")

    def attr(host, key, value):
        emit("ATTR", host + key, parentId=host, key=key, value=value)

    symbols = {"R7": (role, "OUT"), "J3": ("1", "2")}
    if probe is not None:
        symbols["TP4"] = ("TP",)
    for ref, roles in symbols.items():
        emit("DOCHEAD", ref, docType="SYMBOL", uuid=ref)
        emit("META", "META", docType=2)
        emit("PART", "unit")
        for i, name in enumerate(roles):
            pin = str(i + 1)
            emit("PIN", pin, partId="unit", x=0, y=20 * i)
            attr(pin, "Pin Number", pin)
            attr(pin, "Pin Name", name)

    emit("DOCHEAD", uid, docType="SCH_PAGE", uuid=uid)
    for ref in symbols:
        x, y = {"R7": (0, 0), "J3": (100, 0), "TP4": (50, probe)}[ref]
        emit("COMPONENT", ref, partId="unit", x=x, y=y, rotation=0, isMirror=False)
        attr(ref, "Designator", prefix + ref)
        attr(ref, "Symbol", ref)
    attr("R7", "Supplier Part", part)
    attr("R7", "Value", value)
    for wire, name, y in (("a", a, 0), ("b", b, 20)):
        emit("WIRE", wire)
        attr(wire, "NET", name)
        emit("LINE", "line" + wire, lineGroup=wire, startX=0, startY=y, endX=100, endY=y)
    return "\n".join(records)


class IntentCLI(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def compare(self, changes, candidate, *, base=None, invalid=False):
        # Each invocation writes fresh reports even inside a subTest loop.
        folder = Path(mkdtemp(dir=self.root))

        def source(name, data):
            if isinstance(data, Path):
                return data
            path = folder / (name + ".esch2")
            path.write_text(data, encoding="utf-8")
            return path

        old = source("base", sheet() if base is None else base)
        new = source("candidate", candidate)
        plan = folder / "intent.json"
        raw = changes if isinstance(changes, str) else json.dumps({"schema": SCHEMA, "changes": changes})
        plan.write_text(raw, encoding="utf-8")
        data, page = folder / "report.json", folder / "report.html"
        args = ["compare", old, new, "--intent", plan, "--json", data, "--html", page]
        before = {p: p.read_bytes() for p in (plan, old, new)}
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(map(str, args)))
        self.assertEqual(before, {p: p.read_bytes() for p in before})
        if invalid:
            self.assertEqual(code, 2, out.getvalue())
            self.assertTrue(err.getvalue().strip())
            self.assertFalse(data.exists() or page.exists())
            return
        self.assertIn(code, (0, 1), err.getvalue())
        report = json.loads(data.read_text(encoding="utf-8"))
        self.page = page.read_text(encoding="utf-8")
        self.assertNotIn(str(self.root), self.page)
        intent = report["intent"]
        self.assertEqual(intent["schema"], SCHEMA)
        review = bool(intent["missing"] or intent["unexpected"])
        self.assertEqual(code, int(review))
        self.assertEqual(report["status"], "review" if review else "pass")
        self.assertIn("REVIEW" if review else "PASS", out.getvalue())
        self.assertIn("项待复核" if review else "核对通过", self.page)
        return intent

    def groups(self, result, *, expected=(), missing=(), unexpected=()):
        self.assertCountEqual(result["expected"], expected)
        self.assertCountEqual(result["missing"], missing)
        self.assertCountEqual(result["unexpected"], unexpected)

    def test_rename_and_freeze(self):
        self.groups(self.compare([], sheet()))
        self.groups(self.compare(rename(), sheet("INPUT")), expected=rename())
        self.groups(self.compare(rename(), sheet()), missing=rename())
        self.groups(self.compare([], sheet("INPUT")), unexpected=rename())
        self.groups(self.compare(rename()[:1], sheet("INPUT")),
                    expected=rename()[:1], unexpected=rename()[1:])

    def test_wrong_destination_is_missing_and_unexpected(self):
        self.groups(self.compare(rename(), sheet("WRONG")),
                    missing=rename(), unexpected=rename("WRONG"))

    def test_partial_rename_keeps_the_unmodified_pin_missing(self):
        planned = rename() + [change("TP4.1", "net", "SIG_B", "INPUT")]
        self.groups(self.compare(planned, sheet("INPUT")),
                    expected=rename(), missing=planned[-1:])
        self.groups(self.compare(planned, sheet("INPUT", probe=0)), expected=planned)
        self.groups(self.compare(planned, sheet("INPUT", probe=None)),
                    expected=rename(), missing=planned[-1:],
                    unexpected=[change("TP4.1", "presence", "SIG_B", None)])

    def test_intentional_and_accidental_merge(self):
        self.groups(self.compare(rename("SIG_B"), sheet("SIG_B")), expected=rename("SIG_B"))
        extra = [change(pin, "net", "SIG_B", "INPUT") for pin in ("J3.2", "R7.2", "TP4.1")]
        self.groups(self.compare(rename(), sheet("INPUT", "INPUT")),
                    expected=rename(), unexpected=extra)

    def test_rename_does_not_hide_detached_probe_or_wrong_value(self):
        actual = self.compare(rename(), sheet("INPUT", probe=40, value="1k"))
        self.groups(actual, expected=rename(), unexpected=[
            change("TP4.1", "net", "SIG_B", ""),
            change("R7.1", "value", "10k", "1k"),
            change("R7.2", "value", "10k", "1k"),
        ])

    def test_planned_component_changes_cover_only_the_named_pins_and_fields(self):
        items = [change("R7.1", "role", "IN", "")]
        for pin in ("R7.1", "R7.2"):
            items.extend([change(pin, "part", "C101", "C202"),
                          change(pin, "value", "10k", "22k")])
        target = sheet(part="C202", value="22k", role="")
        self.groups(self.compare(items, target), expected=items)
        self.groups(self.compare(items[:-1], target), expected=items[:-1], unexpected=items[-1:])

    def test_absent_pin_differs_from_unnamed_pin(self):
        for height, name in ((20, "SIG_B"), (40, "")):
            with self.subTest(name=name):
                absent, present = sheet(probe=None), sheet(probe=height)
                self.groups(self.compare([], present, base=absent),
                            unexpected=[change("TP4.1", "presence", None, name)])
                self.groups(self.compare([], absent, base=present),
                            unexpected=[change("TP4.1", "presence", name, None)])

    def check_partition(self, result, before, after):
        # A group may have one representative or more. Validate every witness
        # against the actual sets, including the representative itself.
        self.assertTrue(result["unexpected"])
        for item in result["unexpected"]:
            self.assertEqual(item["field"], "topology")
            for key, groups in (("from", before), ("to", after)):
                members = next(group for group in groups if item["pin"] in group)
                self.assertCountEqual(json.loads(item[key]), members)

    def test_unnamed_net_split_during_rename(self):
        result = self.compare(rename(), sheet("INPUT", "", probe=40), base=sheet(b=""))
        self.assertCountEqual(result["expected"], rename())
        self.assertFalse(result["missing"])
        self.check_partition(result, [{"R7.2", "J3.2", "TP4.1"}],
                             [{"R7.2", "J3.2"}, {"TP4.1"}])

    def two_pages(self, name, shared, first, second):
        folder = self.root / name
        pages = folder / "sch" / "Demo"
        pages.mkdir(parents=True)
        manifest = {
            "format": "folder", "name": name,
            "profile": {"schematics": {"s": {"name": "Demo"}}, "sheets": {}},
            "config": {"settings": {"UNIVERSAL": {"data": {"netLabelCrossPageConnection": shared}}}},
        }
        for uid, label, prefix in (("one", first, ""), ("two", second, "X")):
            manifest["profile"]["sheets"][uid] = {"title": uid, "schematic_uuid": "s"}
            contents = sheet(label, prefix + "SIG_B", prefix=prefix, uid=uid)
            (pages / (uid + ".esch2")).write_text(contents, encoding="utf-8")
        path = folder / "demo.eprj3"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        return path

    def test_ambiguous_named_network_in_either_revision_is_invalid(self):
        duplicate_old = self.two_pages("duplicate-old", False, "SIG_A", "SIG_A")
        unique_new = self.two_pages("unique-new", False, "INPUT", "SIG_A")
        self.compare(rename(), unique_new, base=duplicate_old, invalid=True)
        unique_old = self.two_pages("unique-old", False, "SIG_A", "INPUT")
        duplicate_new = self.two_pages("duplicate-new", False, "INPUT", "INPUT")
        self.compare(rename(), duplicate_new, base=unique_old, invalid=True)

    def test_cross_page_merge_with_identical_labels_is_unexpected(self):
        local = self.two_pages("local", False, "SIG_A", "SIG_A")
        shared = self.two_pages("shared", True, "SIG_A", "SIG_A")
        result = self.compare([], shared, base=local)
        self.assertFalse(result["expected"] or result["missing"])
        a, b = {"R7.1", "J3.1"}, {"XR7.1", "XJ3.1"}
        self.check_partition(result, [a, b], [a | b])

    def test_invalid_plans_leave_no_report(self):
        row = rename()[0]
        cases = [
            '{"schema":"pinproof.intent/v1","changes":[],"changes":[]}',
            '{"schema":"pinproof.intent/v1","changes":[{"pin":"R7.1","field":"net",'
            '"from":"SIG_A","to":"WRONG","to":"INPUT"}]}',
            '{"schema":"pinproof.intent/v2","changes":[]}',
            '{"schema":"pinproof.intent/v1","changes":{}}',
            '{"schema":"pinproof.intent/v1","changes":[],"ignored":true}',
            [row | {"extra": "typo"}], [row | {"to": "SIG_A"}],
            [row, row], [row, row | {"to": "OTHER"}],
            [row | {"pin": "R7.*"}], [row | {"pin": "X9.8"}],
            [row | {"from": "STALE"}], [row | {"to": ""}], [row | {"to": " "}],
            [row | {"to": None}], [row | {"to": 12}], [row | {"field": "colour"}],
            [row | {"field": "presence"}], [row | {"field": "topology"}],
        ]
        for bad in cases:
            with self.subTest(plan=bad):
                self.compare(bad, sheet("INPUT"), invalid=True)
        self.compare([change("R7.1", "net", "", "INPUT")], sheet("INPUT"),
                     base=sheet(""), invalid=True)

    def test_html_treats_planned_and_actual_names_as_text(self):
        class Probe(HTMLParser):
            def handle_starttag(self, tag, attrs):
                self.tags.add(tag)

            def handle_data(self, text):
                self.strings.append(text)

        planned = '<pinproof-plan title="甲">&乙</pinproof-plan>'
        actual = '<pinproof-actual title="丙">&丁</pinproof-actual>'
        self.groups(self.compare(rename(planned), sheet(actual)),
                    missing=rename(planned), unexpected=rename(actual))
        parser = Probe()
        parser.tags, parser.strings = set(), []
        parser.feed(self.page)
        parser.close()
        self.assertFalse(parser.tags & {"pinproof-plan", "pinproof-actual", "script"})
        for name in (planned, actual):
            self.assertIn(name, "".join(parser.strings))
